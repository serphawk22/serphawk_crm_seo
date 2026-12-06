import unittest
from unittest import mock

from modules.record_duplicates import (
    DuplicateLockTimeout,
    lock_company,
)


class DuplicateLockTests(unittest.TestCase):
    def setUp(self):
        self.session = mock.Mock()
        self.session.info = {}
        self.connection = self.session.connection.return_value
        self.connection.dialect.name = "postgresql"

    def test_retries_nonblocking_lock_until_acquired(self):
        self.connection.execute.side_effect = [
            mock.Mock(scalar_one=mock.Mock(return_value=False)),
            mock.Mock(scalar_one=mock.Mock(return_value=True)),
        ]

        with mock.patch("modules.record_duplicates.time.sleep"):
            lock_company(self.session, 123)

        self.assertEqual(self.connection.execute.call_count, 2)

    def test_raises_retryable_error_when_lock_stays_busy(self):
        self.connection.execute.return_value.scalar_one.return_value = False

        with mock.patch("modules.record_duplicates.DUPLICATE_LOCK_WAIT_SECONDS", 0):
            with self.assertRaises(DuplicateLockTimeout) as raised:
                lock_company(self.session, 123)

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(self.connection.execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
