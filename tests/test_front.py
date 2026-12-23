"""r2's front: what it knows of itself and of the person, and what can come of its answer (docs/adr/0036)."""
import unittest
from unittest import mock

from helpers import scenarios

ADMIN, OWNER = scenarios.ADMIN, scenarios.OWNER


class FrontCase(scenarios.ResearchHost, unittest.TestCase):
    def setUp(self):
        self.attach(scenarios.Bench(), watches={'min_minutes': 30})
        self.addCleanup(self.b.close)
        self.b.second_site()
        self.read, self.says = [], {}
        judge = self.a.containers.short_call
        self.a.containers.short_call = lambda context, schema: judge(context, schema) if 'consent' in schema else (
            self.read.append(context) or dict(self.says))

    def test_who_it_is_and_its_powers_are_the_same_for_everyone(self):
        for sender in (ADMIN, OWNER):
            for power in (None, 'site', 'research'):
                said = self.a.portrait(sender, power)
                self.assertTrue(said.startswith(self.a.prompt('identity')))
                self.assertIn(self.a.powers_text(), said)
        for title in ('changing websites', 'web research'):
            self.assertIn(f'## {title}\n', self.a.powers_text())

    def test_every_power_says_what_it_does(self):
        for name, power in self.a.powers():
            with self.subTest(name):
                self.assertGreater(len(power.about()), 200)
        self.assertIn('keep watch', self.a.POWERS['research'].about())
        del self.a.CONF['research']['watches']
        self.assertNotIn('keep watch', self.a.POWERS['research'].about(), 'only what the configuration turns on')
        del self.a.CONF['research']
        self.assertNotIn('web research', self.a.portrait(ADMIN))

    def test_what_is_open_depends_on_the_person(self):
        mine, theirs = self.a.portrait(ADMIN), self.a.portrait(OWNER)
        self.assertIn('Open to them: changing websites, web research.', mine)
        self.assertNotIn('Not open to them', mine)
        self.assertIn('Not open to them: web research.', theirs)
        self.assertIn('site2.example', mine)
        self.assertNotIn('site2', theirs, "someone else's sites are not named")

    def test_a_session_with_a_way_out_is_not_told_the_sites(self):
        self.assertIn('www.example.org', self.a.portrait(ADMIN, 'site'))
        self.assertNotIn('.example', self.a.portrait(ADMIN, 'research'))

    def test_the_sessions_know_who_they_are(self):
        self.says = {'to': ['research']}
        self.ask()
        self.assertIn('# Who you are', self.given(self.research_runs()[0], '--append-system-prompt'))
        commands = []
        self.a.zdocker = lambda st, *cmd, **_: commands.append(cmd) or mock.Mock(returncode=0)
        self.a.POWERS['site'] = self.a.POWERS['site']._replace(
            session=lambda st: self.a.containers.Session('image', [], [], 60, 'Its work.'))
        st = self.a.new_thread(OWNER, 'x', 'site', 'site1')
        st['work'] = {'messages': []}
        self.b.real_launch(st)
        said = next(c[c.index('--append-system-prompt') + 1] for c in commands if c[0] == 'run')
        self.assertLess(said.index('# Who you are'), said.index('Its work.'), 'whatever the power')
        self.assertIn('Not open to them: web research', said)

    def test_it_answers_by_itself_then_hands_over_what_the_person_wrote(self):
        b = self.b
        self.says = {'to': [], 'message': 'Je suis r2.', 'lang': 'fr'}
        b.mail(OWNER, 'Qui êtes-vous ?', files={'photo.png': b'x'})
        b.tick()
        answer, = b.out(OWNER)
        self.assertTrue(b.body(answer).startswith('Je suis r2.'))
        self.assertIn('photo.png', self.read[0])
        self.assertEqual((b.thread()['power'], b.prompts), (None, []))
        self.says = {'to': ['site1'], 'message': 'Je préviens tout le monde.'}
        b.script = [{'action': 'reply', 'message': 'Fait.'}]
        b.mail(OWNER, 'Alors changez le titre.', reply_to=answer)
        b.tick()
        self.assertIn('You answered:\n---\nJe suis r2.\n---', self.read[1])
        self.assertEqual(len(b.threads()), 1)
        prompt, = b.prompts
        self.assertIn('Qui êtes-vous ?', prompt)
        self.assertIn('Alors changez le titre.', prompt)
        self.assertNotIn('Je suis r2.', prompt, "what the front says is not a request")
        self.assertNotIn('Je préviens', prompt + ''.join(map(b.body, b.out())))

    def test_its_answer_starts_nothing_and_goes_to_the_sender_only(self):
        b = self.b
        self.says = {'to': ['site2', 'research'], 'message': 'Voilà.', 'action': 'publish', 'follows': 1}
        b.mail(OWNER, 'Cherche un train et publie.')
        b.tick()
        self.assertEqual((b.prompts, self.research_runs(), b.queued()), ([], [], []))
        mail, = b.out()
        self.assertEqual(mail['To'], OWNER)

    def test_without_a_usable_answer_the_person_is_asked_or_the_only_choice_is_taken(self):
        for said in ({}, {'to': 'site1'}, {'to': [['x']], 'message': ' '}, {'message': 3}):
            with self.subTest(said):
                self.says = said
                self.assertEqual(self.a.route(ADMIN, 'x', 'y'), ([], None, None))
                self.assertEqual(self.a.route(OWNER, 'x', 'y')[0], [('site', 'site1')])

    def test_it_can_tell_the_admin_and_keep_a_note(self):
        b = self.b
        self.says = {'to': [], 'message': 'Sam est prévenu.', 'alert_admin': 'Owner wants a call.',
                     'remember': 'Prefers the phone.'}
        b.mail(OWNER, 'Je veux parler à Sam.')
        b.tick()
        self.assertTrue([m for m in b.out(ADMIN) if 'Owner wants a call.' in b.body(m)])
        b.mail(OWNER, 'Bonjour')
        b.tick()
        self.assertIn('Prefers the phone.', self.read[-1])
        b.mail(ADMIN, 'Bonjour')
        b.tick()
        self.assertNotIn('Prefers the phone.', self.read[-1])

    def test_it_knows_where_the_requests_of_the_person_stand(self):
        self.says = {'to': ['research']}
        self.ask('Un train pour Paris')
        self.b.mail(ADMIN, 'Où en est-on ?')
        self.says = {'to': [], 'message': 'En cours.'}
        self.b.tick()
        self.assertRegex(self.read[-1], r'1\. 20\S+, web research, in progress\..*Un train pour Paris')
        st = self.thread()
        self.a.send_offer(st, 'watch', scenarios.a_watch(), 'Voici.')
        self.a.save_thread(st)
        self.assertIn('a watch that you proposed awaits their agreement', self.a.situation(ADMIN, [self.thread()]))
        self.b.mail(OWNER, 'Où en est-on ?')
        self.b.tick()
        self.assertNotIn('Un train pour Paris', self.read[-1])


if __name__ == '__main__':
    unittest.main()
