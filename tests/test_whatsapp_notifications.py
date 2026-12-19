import os
import unittest
from unittest import mock

from modules import whatsapp


class WhatsAppNotificationTests(unittest.TestCase):
    def test_formats_crm_event_without_unrelated_fields(self):
        message = whatsapp.format_crm_whatsapp_message("lead_converted", {
            "lead_id": 42,
            "lead": "Acme Ltd",
            "client_id": 11,
            "empty": None,
        })

        self.assertIn("*✅ Lead converted*", message)
        self.assertIn("Lead Id: 42", message)
        self.assertIn("Lead: Acme Ltd", message)
        self.assertNotIn("Empty", message)

    def test_sends_to_configured_admin_via_twilio_whatsapp(self):
        response = mock.Mock(status_code=201)
        with mock.patch.dict(os.environ, {
            "TWILIO_ACCOUNT_SID": "ACtest",
            "TWILIO_AUTH_TOKEN": "test-token",
            "TWILIO_WHATSAPP_NUMBER": "+14155550100",
            "ADMIN_WHATSAPP_NUMBER": "+14155550101",
        }), mock.patch.object(whatsapp.requests, "post", return_value=response) as post:
            sent = whatsapp.send_whatsapp_message("CRM update")

        self.assertTrue(sent)
        self.assertEqual(post.call_args.kwargs["data"], {
            "From": "whatsapp:+14155550100",
            "To": "whatsapp:+14155550101",
            "Body": "CRM update",
        })
        self.assertEqual(post.call_args.kwargs["timeout"], 15)
        response.raise_for_status.assert_called_once_with()

    def test_skips_sending_when_configuration_is_missing(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(whatsapp.requests, "post") as post:
            sent = whatsapp.send_whatsapp_message("CRM update")

        self.assertFalse(sent)
        post.assert_not_called()

    def test_uses_approved_content_template_when_configured(self):
        response = mock.Mock(status_code=201)
        with mock.patch.dict(os.environ, {
            "TWILIO_ACCOUNT_SID": "ACtest",
            "TWILIO_AUTH_TOKEN": "test-token",
            "TWILIO_WHATSAPP_NUMBER": "+14155550100",
            "ADMIN_WHATSAPP_NUMBER": "+14155550101",
            "TWILIO_WHATSAPP_CONTENT_SID": "HXtemplate",
        }), mock.patch.object(whatsapp.requests, "post", return_value=response) as post:
            sent = whatsapp.send_whatsapp_message("CRM update")

        self.assertTrue(sent)
        self.assertEqual(post.call_args.kwargs["data"], {
            "From": "whatsapp:+14155550100",
            "To": "whatsapp:+14155550101",
            "ContentSid": "HXtemplate",
            "ContentVariables": '{"1": "CRM update"}',
        })

    def test_reports_twilio_request_failure(self):
        with mock.patch.dict(os.environ, {
            "TWILIO_ACCOUNT_SID": "ACtest",
            "TWILIO_AUTH_TOKEN": "test-token",
            "TWILIO_WHATSAPP_NUMBER": "+14155550100",
            "ADMIN_WHATSAPP_NUMBER": "+14155550101",
        }), mock.patch.object(
            whatsapp.requests, "post", side_effect=whatsapp.requests.exceptions.Timeout
        ):
            self.assertFalse(whatsapp.send_whatsapp_message("CRM update"))


if __name__ == "__main__":
    unittest.main()
