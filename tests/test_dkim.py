"""Sender authentication: a mail is accepted only with a valid DKIM signature, aligned on the From domain, that covers
what r2 reads of it (docs/adr/0028).

Mails are signed here with throwaway keys; the DNS lookup of the public key is replaced by a local table. The
dry-run mode of the agent skips DKIM, so these tests switch it off around each call.
"""
import base64
import email
import email.policy
import shutil
import subprocess
import tempfile
import unittest

import dkim

from helpers import scenarios

SELECTOR = b'test'


def make_key():
    private = subprocess.run(['openssl', 'genrsa', '2048'], capture_output=True, check=True).stdout
    public = subprocess.run(['openssl', 'rsa', '-pubout', '-outform', 'DER'], input=private, capture_output=True,
                            check=True).stdout
    return private, b'v=DKIM1; k=rsa; p=' + base64.b64encode(public)


def mail(sender, body='Please change the page.\r\n'):
    return (f'From: {sender}\r\nTo: r2@example.org\r\nSubject: Request\r\n'
            f'Message-ID: <1@example.org>\r\n\r\n{body}').encode()


class DkimCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='r2-test-dkim-')
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        _, data = scenarios.make_site(cls.tmp)
        cls.agent = scenarios.load_agent(cls.tmp, data)
        cls.key, cls.record = make_key()
        cls.other_key, cls.other_record = make_key()

    def setUp(self):
        self.dns = {}                       # 'selector._domainkey.domain.' -> TXT record
        self.lookups = []
        real_verify = dkim.DKIM.verify

        def lookup(name, timeout=5):
            name = name.decode() if isinstance(name, bytes) else name
            self.lookups.append(name)
            return self.dns.get(name)

        dkim.DKIM.verify = lambda d, idx=0, dnsfunc=None: real_verify(d, idx=idx, dnsfunc=lookup)
        self.addCleanup(setattr, dkim.DKIM, 'verify', real_verify)
        self.agent.mail_in.DRY = False
        self.addCleanup(setattr, self.agent.mail_in, 'DRY', True)

    def publish(self, domain, record=None):
        self.dns[f'{SELECTOR.decode()}._domainkey.{domain}.'] = record or self.record

    def signed(self, raw, domain, key=None, **options):
        return dkim.sign(raw, SELECTOR, domain.encode(), key or self.key, **options) + raw

    def sender(self, raw):
        return self.agent.mail_in.authenticated_sender(raw, email.message_from_bytes(raw, policy=email.policy.default))

    def assertRejected(self, raw):
        addr, reason = self.sender(raw)
        self.assertIsNone(addr)
        self.assertTrue(reason)

    def test_valid_aligned_signature_is_accepted(self):
        self.publish('example.org')
        self.assertEqual(self.sender(self.signed(mail('Admin <Admin@Example.org>'), 'example.org')),
                         ('admin@example.org', None))
        self.assertEqual(self.lookups, ['test._domainkey.example.org.'], 'the key must come from the lookup')

    def test_valid_signature_of_another_domain_is_rejected(self):
        """The classic spoof: the attacker signs with their own domain and writes the victim's address in From."""
        self.publish('attacker.example')
        self.assertRejected(self.signed(mail('admin@example.org'), 'attacker.example'))

    def test_lookalike_domain_is_rejected(self):
        self.publish('ample.org')
        self.assertRejected(self.signed(mail('admin@example.org'), 'ample.org'))

    def test_from_on_a_subdomain_of_the_signing_domain_is_accepted(self):
        """Relaxed alignment, as DMARC does by default."""
        self.publish('example.org')
        self.assertEqual(self.sender(self.signed(mail('admin@mail.example.org'), 'example.org'))[0],
                         'admin@mail.example.org')

    def test_signing_domain_below_the_from_domain_is_rejected(self):
        self.publish('mail.example.org')
        self.assertRejected(self.signed(mail('admin@example.org'), 'mail.example.org'))

    def test_wrong_public_key_is_rejected(self):
        self.publish('example.org', self.other_record)
        self.assertRejected(self.signed(mail('admin@example.org'), 'example.org'))

    def test_missing_public_key_is_rejected(self):
        self.assertRejected(self.signed(mail('admin@example.org'), 'example.org'))

    def test_body_altered_after_signing_is_rejected(self):
        self.publish('example.org')
        raw = self.signed(mail('admin@example.org'), 'example.org')
        self.assertRejected(raw.replace(b'change the page', b'delete the page'))

    def test_from_altered_after_signing_is_rejected(self):
        self.publish('example.org')
        raw = self.signed(mail('someone@example.org'), 'example.org')
        self.assertRejected(raw.replace(b'From: someone@', b'From: admin@'))

    def test_unsigned_mail_is_rejected(self):
        self.assertRejected(mail('admin@example.org'))

    def test_second_from_header_is_rejected(self):
        self.publish('attacker.example')
        raw = self.signed(mail('x@attacker.example'), 'attacker.example')
        self.assertRejected(b'From: admin@example.org\r\n' + raw)

    def test_a_header_added_to_a_signed_mail_is_rejected(self):
        """Whoever holds a genuine "ok" of the admin cannot make it answer another mail, nor pass for a new one."""
        self.publish('example.org')
        raw = self.signed(mail('admin@example.org', 'Ok, go ahead.\r\n'), 'example.org')
        self.assertEqual(self.sender(raw)[0], 'admin@example.org')
        for added in (b'In-Reply-To: <offer@example.org>', b'References: <offer@example.org>', b'Message-ID: <2@x>',
                      b'Subject: Other', b'To: x@example.org', b'Cc: x@example.org',
                      b'Content-Type: multipart/mixed; boundary=B'):
            for forged in (added + b'\r\n' + raw, raw.replace(b'\r\n\r\n', b'\r\n' + added + b'\r\n\r\n', 1)):
                with self.subTest(forged[:60]):
                    self.assertRejected(forged)

    def test_a_signature_that_leaves_out_what_r2_reads_is_rejected(self):
        self.publish('example.org')
        raw = b'In-Reply-To: <offer@example.org>\r\n' + mail('admin@example.org')
        names = [b'from', b'to', b'subject', b'message-id', b'in-reply-to']
        self.assertEqual(self.sender(self.signed(raw, 'example.org', include_headers=names))[0], 'admin@example.org')
        for left_out in names[1:]:
            with self.subTest(left_out):
                others = [n for n in names if n != left_out]
                addr, why = self.sender(self.signed(raw, 'example.org', include_headers=others))
                self.assertIsNone(addr)
                self.assertIn(left_out.decode(), why, 'the log must say what is missing')
        self.assertRejected(self.signed(raw, 'example.org', include_headers=names, length=True) + b'Added.\r\n')
        self.assertRejected(self.signed(raw, 'example.org', include_headers=names, signature_algorithm=b'rsa-sha1'))

    def test_a_mail_written_to_someone_else_is_rejected(self):
        self.publish('example.org')
        elsewhere = mail('admin@example.org').replace(b'To: r2@example.org', b'To: friend@example.org')
        self.assertRejected(self.signed(elsewhere, 'example.org'))
        copied = elsewhere.replace(b'Subject:', b'Cc: "Assistant" <R2@example.org>\r\nSubject:')
        self.assertEqual(self.sender(self.signed(copied, 'example.org'))[0], 'admin@example.org')

    def test_a_mail_without_message_id_is_rejected(self):
        self.publish('example.org')
        for without in (b'', b'Message-ID: \r\n'):
            raw = mail('admin@example.org').replace(b'Message-ID: <1@example.org>\r\n', without)
            self.assertRejected(self.signed(raw, 'example.org'))

    def test_a_header_that_nobody_vouches_for_is_not_there_to_be_read(self):
        self.publish('example.org')
        raw = b'Content-Disposition: attachment\r\nReply-To: x@attacker.example\r\n' \
            + self.signed(mail('admin@example.org'), 'example.org')
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        self.assertEqual(self.agent.mail_in.authenticated_sender(raw, msg)[0], 'admin@example.org')
        self.assertIsNone(msg['Reply-To'])
        self.assertIn('change the page', self.agent.mail_in.new_text(msg), 'the text cannot be hidden either')

    def test_the_dry_run_reads_no_more_than_production(self):
        self.agent.mail_in.DRY = True
        raw = b'Reply-To: x@attacker.example\r\n' + mail('admin@example.org')
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        self.assertEqual(self.agent.mail_in.authenticated_sender(raw, msg)[0], 'admin@example.org')
        self.assertIsNone(msg['Reply-To'])
        self.assertTrue(msg['Subject'])

    def test_headers_hidden_behind_lone_carriage_returns_are_rejected(self):
        """For dkimpy, one more unsigned header; for Python, a whole mail in front of the signed one."""
        self.publish('example.org')
        signed = self.signed(mail('someone@example.org'), 'example.org')
        hidden = (b'X-A: b\rDKIM-Signature: v=1; a=rsa-sha256; d=x; s=x; h=from; bh=AAAA; b=AAAA\r'
                  b'From: admin@example.org\rMessage-ID: <2@example.org>\r')
        for raw in (hidden + b'\r\n' + signed, hidden + b'\rok, publish it\r\n' + signed,
                    hidden + b'\n' + signed, signed.replace(b'\r\n\r\n', b'\r\r\n\r\n', 1)):
            with self.subTest(raw[:200]):
                self.assertRejected(raw)
        self.assertEqual(self.lookups, [], 'refused before any signature is looked at')

    def test_a_lone_carriage_return_in_the_text_is_accepted(self):
        self.publish('example.org')
        raw = self.signed(mail('admin@example.org', 'one\rtwo\r\n'), 'example.org')
        self.assertEqual(self.sender(raw)[0], 'admin@example.org')
        self.assertEqual(self.sender(raw.replace(b'\r\n', b'\n'))[0], 'admin@example.org', 'lines ended by LF only')

    def test_two_addresses_in_from_are_rejected(self):
        self.publish('example.org')
        self.assertRejected(self.signed(mail('admin@example.org, x@attacker.example'), 'example.org'))

    def test_second_valid_signature_is_enough(self):
        """A mail often carries several signatures (mailing provider, then the domain): one aligned suffices."""
        self.publish('example.org')
        self.publish('relay.example', self.other_record)
        raw = self.signed(mail('admin@example.org'), 'example.org')
        raw = dkim.sign(raw, SELECTOR, b'relay.example', self.other_key) + raw
        self.assertEqual(self.sender(raw)[0], 'admin@example.org')


if __name__ == '__main__':
    unittest.main()
