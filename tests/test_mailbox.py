"""Which mails are taken from the mailbox: each one once, whatever someone else does with the "read" marks."""
import os
import ssl
import unittest
from unittest import mock

from helpers import scenarios


class FakeMailbox:
    """The part of IMAP that r2 uses. mails: {uid: [raw, read]}."""
    def __init__(self, numbering='1'):
        self.mails, self.numbering, self.fail_at = {}, numbering, None

    def IMAP4_SSL(self, host, ssl_context=None, timeout=None):
        self.tls, self.timeout = ssl_context, timeout
        return self

    def add(self, uid, read=False):
        self.mails[uid] = [b'Message-ID: <%d@x>\r\n\r\nx' % uid, read]

    def login(self, *a):
        pass

    select = logout = login

    def response(self, code):
        return code, [{'UIDVALIDITY': self.numbering, 'UIDNEXT': str(max(self.mails, default=0) + 1)}[code].encode()]

    def uid(self, op, *args):
        if op == 'search':
            if args[1] == 'UNSEEN':
                found = [u for u, (_, read) in self.mails.items() if not read]
            else:
                first, last = map(int, args[2].split(':'))
                found = [u for u in self.mails if first <= u <= last]
            return 'OK', [b' '.join(b'%d' % u for u in found) or None]
        uid = int(args[0])
        if op == 'fetch':
            if uid == self.fail_at:
                raise OSError('connection lost')
            return 'OK', [(b'', self.mails[uid][0])] if uid in self.mails else [None]
        self.mails[uid][1] = True
        return 'OK', [b'']


class Mailbox(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.a, self.box = self.b.a, FakeMailbox()
        self.a.mail_in.secret = self.a.secret = lambda path: 'x'
        os.makedirs(self.a.INBOX, exist_ok=True)
        patcher = mock.patch.object(self.a.mail_in, 'imaplib', self.box)
        patcher.start()
        self.addCleanup(patcher.stop)

    def taken(self):
        """Fetches, and returns the numbers of the mails that arrived."""
        for name in os.listdir(self.a.INBOX):
            os.remove(f'{self.a.INBOX}/{name}')
        self.a.mail_in.fetch_mail()
        return sorted(int(n[:-4].split('-')[1]) for n in os.listdir(self.a.INBOX))

    def assertVerified(self, context):
        self.assertIsInstance(context, ssl.SSLContext, 'without one, the library checks nothing')
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_a_mail_server_that_goes_silent_does_not_hold_r2(self):
        self.taken()
        self.assertTrue(self.box.timeout and self.box.timeout <= 120, self.box.timeout)

    def test_the_certificate_of_the_mail_servers_is_checked(self):
        self.taken()
        self.assertVerified(self.box.tls)
        with mock.patch.object(self.a, 'DRY', False), mock.patch.object(self.a.smtplib, 'SMTP_SSL') as smtp:
            self.a.send(scenarios.ADMIN, 'Subject', 'Text')
        smtp.return_value.send_message.assert_called_once()
        self.assertVerified(smtp.call_args.kwargs.get('context'))

    def test_a_short_failure_of_the_mail_server_does_not_lose_the_mail(self):
        server = mock.MagicMock()
        refused = self.a.smtplib.SMTPAuthenticationError(535, b'no')
        with mock.patch.object(self.a, 'DRY', False), mock.patch.object(self.a.time, 'sleep') as sleep, \
                mock.patch.object(self.a.smtplib, 'SMTP_SSL') as smtp:
            smtp.side_effect = [OSError('refused'), server]
            self.a.send(scenarios.ADMIN, 'Subject', 'Text')
            server.send_message.assert_called_once()
            for failure, calls in (([OSError('down')] * 3, 3), ([refused], 1), ([ssl.SSLCertVerificationError()], 1)):
                smtp.reset_mock()
                smtp.side_effect = failure
                with self.assertRaises(OSError):
                    self.a.send(scenarios.ADMIN, 'Subject', 'Text')
                self.assertEqual(smtp.call_count, calls)
            smtp.reset_mock()
            smtp.side_effect, server.send_message.side_effect = [server], OSError('cut')
            with self.assertRaises(OSError):
                self.a.send(scenarios.ADMIN, 'Subject', 'Text')
            self.assertEqual(smtp.call_count, 1, 'it may have been sent')
        self.assertTrue(sleep.called)

    def test_a_mail_tried_again_for_hours_is_told_to_the_admin(self):
        path = f'{self.a.INBOX}/1.eml'
        with open(path, 'wb') as f:
            f.write(b'x')
        with mock.patch.object(self.a, 'handle', side_effect=self.a.TimedOut('late')), \
                mock.patch.object(self.a, 'alert_admin') as alert:
            self.a.read_inbox()
            alert.assert_not_called()
            os.utime(path, (0, 0))
            self.a.read_inbox()
            alert.assert_called_once()
        self.assertTrue(os.path.exists(path), 'it is kept')

    def test_a_mail_opened_by_someone_else_is_taken_all_the_same(self):
        self.box.add(1)
        self.assertEqual(self.taken(), [1])
        self.box.add(2, read=True)
        self.assertEqual(self.taken(), [2])
        self.assertIn('marked as read, but not by r2', open(self.a.base.LOG).read())
        self.assertEqual(self.taken(), [], 'once')

    def test_a_mail_marked_as_unread_again_is_not_taken_twice(self):
        self.box.add(1)
        self.taken()
        self.box.mails[1][1] = False
        self.assertEqual(self.taken(), [])

    def test_a_mailbox_never_seen_before_gives_its_unread_mails_only(self):
        for uid, read in ((1, True), (2, False), (3, True)):
            self.box.add(uid, read)
        self.assertEqual(self.taken(), [2])
        self.assertEqual(self.taken(), [])
        self.box.add(4, read=True)
        self.assertEqual(self.taken(), [4], 'from then on, every mail counts')

    def test_a_mailbox_without_unread_mail_starts_from_its_last_one(self):
        self.box.add(7, read=True)
        self.assertEqual(self.taken(), [])
        self.box.add(8, read=True)
        self.assertEqual(self.taken(), [8])

    def test_a_mailbox_numbered_anew_is_not_taken_again_from_the_start(self):
        self.box.add(50)
        self.taken()
        self.box.numbering = '2'
        self.box.mails = {}
        self.box.add(1, read=True)
        self.box.add(2)
        self.assertEqual(self.taken(), [2])

    def test_an_interruption_loses_nothing(self):
        for uid in (1, 2, 3):
            self.box.add(uid)
        self.box.fail_at = 2
        with self.assertRaises(OSError):
            self.taken()
        self.box.fail_at = None
        self.assertEqual(self.taken(), [2, 3])

    def test_a_mail_deleted_meanwhile_does_not_stop_the_others(self):
        self.box.add(1)
        self.taken()
        self.box.add(2)
        self.box.add(3)
        real = self.box.uid
        self.box.uid = lambda op, *args: ('OK', [None]) if op == 'fetch' and args[0] == '2' else real(op, *args)
        self.assertEqual(self.taken(), [3])


if __name__ == '__main__':
    unittest.main()
