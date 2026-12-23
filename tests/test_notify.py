"""notify.py: the one way for the other programs of the server to write to the admin through r2 (ADR-0025, ADR-0030)."""
import subprocess
import sys
import unittest

from helpers import REPO, scenarios

ADMIN = scenarios.ADMIN
COMMAND = f'{REPO}/agent/notify.py'


class Notify(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.n = self.b.a.base.load_module('r2notify_test', COMMAND)
        self.mark = f'[{self.b.a.NAME}] '

    def test_the_notice_goes_to_the_admin_and_to_nobody_else(self):
        self.n.notify(self.b.a, 'Security: nightly watch', 'Two packages wait.\n')
        m = self.b.out(ADMIN)[-1]
        self.assertEqual(m['Subject'], self.mark + 'Security: nightly watch')
        self.assertEqual((m['To'], m['Cc'], m['Bcc']), (ADMIN, None, None))
        self.assertEqual(m.get_content_type(), 'text/plain')
        self.assertIn('Two packages wait.', m.get_content())

    def test_a_notice_in_markdown_is_also_sent_as_html_made_by_the_agent(self):
        text = '**Done**\n\n<b>raw</b> ![x](https://evil.example/p.png)\n'
        self.n.notify(self.b.a, 'Session', text, markdown=True)
        m = self.b.out(ADMIN)[-1]
        self.assertEqual((m['To'], m['Cc'], m['Bcc']), (ADMIN, None, None))
        self.assertIn('**Done**', m.get_body(('plain',)).get_content())
        page = m.get_body(('html',)).get_content()
        self.assertIn('<strong>Done</strong>', page)
        self.assertIn('&lt;b&gt;raw', page)
        self.assertNotIn('evil.example', page)

    def test_a_subject_cannot_add_a_header(self):
        self.n.notify(self.b.a, 'Watch\nBcc: evil@example.com\r\nX: y', 'text')
        self.assertEqual(self.b.out(ADMIN)[-1]['Subject'], self.mark + 'Watch Bcc: evil@example.com X: y')

    def test_a_long_notice_is_cut(self):
        self.n.notify(self.b.a, 's' * 1000, 'x' * (self.n.TEXT + 5000))
        m = self.b.out(ADMIN)[-1]
        self.assertEqual(m['Subject'].replace('\n', ''), self.mark + 's' * self.n.SUBJECT)
        self.assertIn('[...]', m.get_content())

    def test_what_cannot_be_sent_raises(self):
        """The caller learns that its notice did not leave: nothing is swallowed."""
        sent = len(self.b.out(ADMIN))
        for subject, text in (('', 'text'), ('subject', ' \n'), ('subject', 'a key: sk-ant-' + 'x' * 20)):
            with self.subTest(subject=subject, text=text[:12]), self.assertRaises(Exception):
                self.n.notify(self.b.a, subject, text)
        self.assertEqual(len(self.b.out(ADMIN)), sent)

    def test_the_command_itself_sends_and_says_when_it_does_not(self):
        """As the other programs run it: isolated, the subject as its argument, the text on its input."""
        def run(*args, text):
            return subprocess.run([sys.executable, '-I', COMMAND, *args], input=text, capture_output=True, text=True)
        sent = len(self.b.out(ADMIN))
        r = run('From a program', text='All is well.\n')
        self.assertEqual((r.returncode, r.stderr), (0, ''))
        self.assertEqual(self.b.out(ADMIN)[-1]['Subject'], self.mark + 'From a program')
        r = run('--markdown', 'Formatted', text='**All** is well.\n')
        self.assertEqual((r.returncode, r.stderr), (0, ''))
        self.assertIn('<strong>All</strong>', self.b.out(ADMIN)[-1].get_body(('html',)).get_content())
        for args, text in ((('From a program',), ''), ((), 'text'), (('one', 'two'), 'text'),
                           (('--markdown',), 'text')):
            with self.subTest(args=args):
                r = run(*args, text=text)
                self.assertEqual(r.returncode, 1)
                self.assertTrue(r.stderr.strip())
        self.assertEqual(len(self.b.out(ADMIN)), sent + 2)
