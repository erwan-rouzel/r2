"""When what r2 relies on does not answer: Docker, its relay, the mailbox, the mail server.

A session is neither given up, nor started twice, nor answered twice for it; what lasts is told to the admin.
"""
import os
import subprocess
import unittest
from unittest import mock

from helpers import scenarios

ADMIN = scenarios.ADMIN
REPLY = {'action': 'reply', 'message': 'Voilà.'}


def fails(error, *args):
    """A new error at each call: one kept by a mock would keep the lock of the run it ended."""
    def call(*_, **kw):
        raise error(*args)
    return call


class Outage(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.a = self.b.a

    def test_docker_that_does_not_answer_says_nothing_of_the_session(self):
        for op in ('inspect', 'logs', 'exec', 'wait', 'kill', 'rm'):
            self.setUp()
            with self.subTest(op):
                self.b.script = [scenarios.WORKING]
                self.b.mail(ADMIN, 'Une question.')
                self.b.tick()
                self.b.answer(REPLY)
                with self.b.silent(op):
                    self.b.tick()
                self.assertIn(op, self.b.asked)
                if self.b.thread()['work']:
                    scenarios.later(self.b)
                self.b.tick()
                self.assertIsNone(self.b.thread()['work'])
                self.assertEqual(len(self.b.prompts), 1, 'never started again')
                self.assertEqual([self.b.body(m).startswith('Voilà.') for m in self.b.out(ADMIN)], [True], 'one answer')

    def test_an_output_that_docker_does_not_give_is_asked_again(self):
        self.b.script = [REPLY]
        docker, refused = self.a.containers.docker, subprocess.CompletedProcess('docker', 1, '', 'daemon error')

        def no_logs(*cmd, **kw):
            return refused if cmd[0] == 'logs' else docker(*cmd, **kw)
        with mock.patch.object(self.a.containers, 'docker', no_logs):
            self.b.mail(ADMIN, 'Une question.')
            self.b.tick()
            self.assertEqual(self.b.out(ADMIN), [])
        self.b.tick()
        self.assertEqual((len(self.b.prompts), len(self.b.out(ADMIN))), (1, 1))

    def test_a_build_is_not_lost_for_what_it_leaves(self):
        with mock.patch.object(self.a.containers, 'run', fails(subprocess.TimeoutExpired, 'docker', 1)):
            self.a.containers.discard(['docker'], 'volume', 'rm', '-f', 'r2-build-site1')

    def test_a_session_that_docker_does_not_start_in_time_is_started_later(self):
        launch, self.a.launch = self.a.launch, fails(self.a.TimedOut, 'docker run')
        self.b.script = [REPLY]
        self.b.mail(ADMIN, 'Une question.')
        self.b.tick()
        self.assertEqual(self.b.out(ADMIN), [])
        self.a.launch = launch
        scenarios.later(self.b)
        self.b.tick()
        self.assertEqual(len(self.b.out(ADMIN)), 1)

    def test_every_call_to_docker_has_the_same_failure(self):
        late = subprocess.TimeoutExpired('docker', 1)
        with mock.patch.object(self.a.containers, 'run', side_effect=late), self.assertRaises(self.a.TimedOut):
            self.b.real_docker('inspect', 'x')

    def backdate(self, hours):
        path = f'{self.a.THREADS}/troubles.json'
        self.a.save_json(path, {what: at - hours * 3600 for what, at in self.a.load_json(path, {}).items()})

    def test_only_what_lasts_is_told_and_once(self):
        with mock.patch.object(self.a.containers, 'ensure_relay', fails(self.a.Transient, 'relay: no space')):
            self.b.tick()
            self.b.tick()
            self.assertEqual(self.b.out(ADMIN), [])
            self.backdate(2)
            self.b.tick()
            self.b.tick()
            told, = self.b.out(ADMIN)
            self.assertIn('r2 cannot work', told['Subject'])
            self.assertIn('no space', self.b.body(told))
        self.b.tick()
        self.assertEqual(self.a.load_json(f'{self.a.THREADS}/troubles.json', None), {}, 'it works again')

    def test_the_agent_gives_a_sign_of_life_even_when_it_cannot_work(self):
        with mock.patch.object(self.a, 'one_run', side_effect=OSError('no relay')):
            self.a.main()
        self.assertLess(self.a.time.time() - os.path.getmtime(self.a.ALIVE), 60)

    def test_a_mailbox_that_cannot_be_read_is_told(self):
        with mock.patch.object(self.a, 'DRY', False), mock.patch.object(self.a, 'tell_admin') as tell, \
                mock.patch.object(self.a.mail_in, 'fetch_mail', side_effect=OSError('refused')):
            self.a.fetch()
            self.backdate(2)
            tell.assert_not_called()
            self.a.fetch()
            self.assertIn('mailbox', tell.call_args.args[0])

    def test_an_alert_that_could_not_leave_is_sent_later(self):
        clock = self.a.time.time()
        with mock.patch.object(self.a, 'tell_admin', side_effect=OSError('down')) as tell, \
                mock.patch.object(self.a.time, 'time', lambda: clock):
            self.a.alert_admin('publication failed', 'Thread 1.')                 # a one-off alert, without a key
            self.a.alert_admin('x', 'y', key='k')
            self.a.alert_admin('x', 'y', key='k')
            self.assertEqual(tell.call_count, 2, 'a keyed alert is not raised again at each run')
            self.a.send_unsent()
            self.assertEqual(tell.call_count, 3, 'a server still down costs one attempt')
            clock += 1000
            tell.side_effect = None
            self.a.send_unsent()
            self.a.send_unsent()
            self.a.alert_admin('x', 'y', key='k')
        sent = [c.args for c in tell.call_args_list[3:]]
        self.assertEqual([s for s, _ in sent], ['2 alerts, sent late'], 'one mail for those kept, then nothing again')
        self.assertLess(sent[0][1].index('publication failed'), sent[0][1].index('x (raised at'), 'oldest first')
        self.assertIn('Thread 1.', sent[0][1])

    def test_kept_alerts_are_bounded(self):
        clock = self.a.time.time()
        with mock.patch.object(self.a, 'tell_admin', side_effect=OSError('down')), \
                mock.patch.object(self.a.time, 'time', lambda: clock):
            self.a.alert_admin('old', 'y')
            clock += 8 * 86400
            for n in range(60):
                self.a.alert_admin(f'new {n}', 'y')
        kept = self.a.load_json(self.a.UNSENT, [])
        self.assertEqual([a['subject'] for a in kept], [f'new {n}' for n in range(10, 60)])

    def test_a_refused_alert_is_not_kept(self):
        with mock.patch.object(self.a, 'tell_admin', side_effect=RuntimeError('outgoing mail blocked')):
            self.a.alert_admin('x', 'y')
        self.assertEqual(self.a.load_json(self.a.UNSENT, []), [])

    def test_a_kept_alert_that_the_server_refuses_does_not_hold_back_the_next_ones(self):
        smtp = self.a.smtplib
        for error, kept in ((smtp.SMTPDataError(554, b'spam'), 0), (smtp.SMTPDataError(451, b'later'), 1),
                            (smtp.SMTPRecipientsRefused({ADMIN: (550, b'no')}), 0),
                            (smtp.SMTPServerDisconnected('down'), 1)):
            self.a.save_json(self.a.UNSENT, [{'time': self.a.time.time(), 'subject': 'x', 'body': 'y'}])
            with mock.patch.object(self.a, 'tell_admin', side_effect=error):
                self.a.send_unsent()
            self.assertEqual(len(self.a.load_json(self.a.UNSENT, [])), kept, error)

    def test_a_mail_that_only_the_copy_received_is_told_and_not_sent_again(self):
        server = mock.Mock()
        server.send_message.return_value = {'sam@example.org': (550, b'no such user')}
        server.quit.side_effect = self.a.smtplib.SMTPServerDisconnected('gone')   # changes nothing
        with mock.patch.object(self.a, 'DRY', False), mock.patch.object(self.a, 'mail_server', lambda: server), \
                mock.patch.object(self.a, 'alert_admin') as alert:
            self.assertTrue(self.a.send('sam@example.org', 'x', 'y'))
        self.assertIn('sam@example.org', alert.call_args.args[1])


if __name__ == '__main__':
    unittest.main()
