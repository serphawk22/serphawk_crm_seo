"""
Mail transport for Facilitator emails (templates and the ICS writer arrive in phase 2).

  FAC_EMAIL_MODE=dev   (default) SMTP to FAC_SMTP_HOST:FAC_SMTP_PORT - Mailpit locally, never a real inbox
  FAC_EMAIL_MODE=fake  in-memory FakeMailer (tests); nothing leaves the process
  FAC_EMAIL_MODE=live  the CRM's own mailer (modules.company_mailer: the tenant's configured mailbox)

Request handlers never send mail directly: notification jobs call ``get_mailer().send(...)``.
"""
import smtplib
import threading
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from typing import Dict, List, Optional

from .. import config


@dataclass
class IcsPart:
    method: str          # REQUEST | CANCEL | PUBLISH
    content: str
    filename: str = "invite.ics"


@dataclass
class MailMessage:
    to: str
    subject: str
    html: str
    text: str
    from_name: Optional[str] = None
    reply_to: Optional[str] = None
    ics: Optional[IcsPart] = None
    headers: Dict[str, str] = field(default_factory=dict)
    tenant_id: Optional[int] = None       # used by the live mailer to pick the company mailbox
    user_id: Optional[int] = None
    is_internal: bool = False
    allow_server_fallback: Optional[bool] = None


@dataclass
class SendResult:
    message_id: str


class Mailer:
    def send(self, message: MailMessage) -> SendResult:  # pragma: no cover - interface
        raise NotImplementedError


def build_mime(message: MailMessage, sender: str) -> EmailMessage:
    msg = EmailMessage()
    name, address = parseaddr(sender)
    msg["From"] = formataddr((message.from_name or name or None, address)) if address else sender
    msg["To"] = message.to
    msg["Subject"] = message.subject
    msg["Message-ID"] = make_msgid(domain=(address.split("@")[-1] if "@" in address else "facilitator.local"))
    if message.reply_to:
        msg["Reply-To"] = message.reply_to
    for key, value in (message.headers or {}).items():
        msg[key] = value
    msg.set_content(message.text or "")
    msg.add_alternative(message.html or "", subtype="html")
    if message.ics:
        # text/calendar alternative (Accept/Decline buttons) + attachment for clients that need a file
        msg.add_alternative(message.ics.content, subtype="calendar", params={"method": message.ics.method})
        msg.add_attachment(message.ics.content.encode("utf-8"), maintype="application", subtype="ics",
                           filename=message.ics.filename)
    return msg


class SmtpMailer(Mailer):
    """Plain SMTP without auth (Mailpit)."""

    def __init__(self, host: Optional[str] = None, port: Optional[int] = None, sender: Optional[str] = None):
        self.host = host or config.smtp_host()
        self.port = int(port or config.smtp_port())
        self.sender = sender or config.mail_from()

    def send(self, message: MailMessage) -> SendResult:
        msg = build_mime(message, self.sender)
        with smtplib.SMTP(self.host, self.port, timeout=20) as smtp:
            smtp.send_message(msg)
        return SendResult(message_id=msg["Message-ID"])


class FakeMailer(Mailer):
    """Collects messages in memory (tests)."""

    def __init__(self):
        self.sent: List[MailMessage] = []
        self._lock = threading.Lock()

    def send(self, message: MailMessage) -> SendResult:
        with self._lock:
            self.sent.append(message)
        return SendResult(message_id=f"<fake-{uuid.uuid4().hex}@facilitator.test>")

    def to(self, address: str) -> List[MailMessage]:
        return [m for m in self.sent if m.to.lower() == address.lower()]

    def clear(self) -> None:
        with self._lock:
            self.sent.clear()


class FacMailAccountError(RuntimeError):
    """Raised when no authorized mail account exists to send this message."""
    pass


class CrmLiveMailer(Mailer):
    """Real delivery through the CRM's company mailbox. Only used with FAC_EMAIL_MODE=live."""

    def send(self, message: MailMessage) -> SendResult:
        import database
        from sqlmodel import Session
        from modules import company_mailer

        allow_fallback = message.allow_server_fallback
        if allow_fallback is None:
            if message.is_internal:
                allow_fallback = True
            else:
                allow_fallback = config.allow_server_fallback_for_external()

        try:
            with Session(database.engine) as session:
                account = company_mailer.resolve_account(session, message.user_id, message.tenant_id,
                                                         allow_server_fallback=allow_fallback)
                session.rollback()
        except company_mailer.MailAccountError as exc:
            if not allow_fallback:
                raise FacMailAccountError(
                    "External meeting emails require an authorized company mailbox under Settings -> SMTP "
                    "(or Email Agent -> Settings)."
                ) from exc
            raise

        if not account:
            if not allow_fallback:
                raise FacMailAccountError(
                    "External meeting emails require an authorized company mailbox under Settings -> SMTP "
                    "(or Email Agent -> Settings)."
                )
            raise FacMailAccountError("No email account resolved.")

        if message.from_name:
            account.from_name = message.from_name
        msg = build_mime(message, formataddr((account.from_name, account.email)))
        message_id = msg["Message-ID"]
        headers = {"Message-ID": message_id, **(message.headers or {})}
        if message.reply_to:
            headers["Reply-To"] = message.reply_to

        attachments = None
        if message.ics:
            attachments = [(
                message.ics.filename,
                message.ics.content.encode("utf-8"),
                f"text/calendar; method={message.ics.method}; charset=utf-8"
            )]

        company_mailer.send_via(account, to=message.to, subject=message.subject, body=message.html,
                                message_id=message_id, extra_headers=headers, attachments=attachments)
        return SendResult(message_id=message_id)


_fake = FakeMailer()
_override: Optional[Mailer] = None


def get_mailer() -> Mailer:
    if _override is not None:
        return _override
    mode = config.email_mode()
    if mode == "fake":
        return _fake
    if mode == "live":
        return CrmLiveMailer()
    return SmtpMailer()


def fake_mailer() -> FakeMailer:
    return _fake


def set_mailer(mailer: Optional[Mailer]) -> None:
    """Tests: force a mailer (None restores the FAC_EMAIL_MODE choice)."""
    global _override
    _override = mailer
