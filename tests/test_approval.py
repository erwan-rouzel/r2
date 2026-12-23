"""The one way to approve an effect (docs/adr/0014), tested once, on a fake effect: the rules do not depend on what is
applied. The sequences that fooled the former mechanisms are played here and in bench/scenarios.py."""
import unittest

from helpers import scenarios

ADMIN, OWNER, OTHER = scenarios.ADMIN, scenarios.OWNER, scenarios.OTHER


class ApprovalCase(unittest.TestCase):
    """An owner's thread, with a power "poke" whose only effect is to add `what` to self.done."""
    reach, undo, needs_admin = 'self', 'reply', False

    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        a = self.a = self.b.a
        self.done, self.moved, self.asked, self.verdict = [], '', [], {'consent': True}
        self.broken = False

        def apply(st, offer):
            if self.broken:
                raise OSError('broken')
            if offer['id'] not in [i for i, _ in self.done]:
                self.done.append((offer['id'], offer['what']))

        def short_call(context, schema):
            if isinstance(self.verdict, Exception):
                raise self.verdict
            self.asked.append(context)
            return self.verdict

        a.EFFECTS['poke'] = a.Effect(
            'a poke', self.reach, self.undo, admin_only=lambda st, o: self.needs_admin, stands=lambda st, o: self.moved,
            facts=lambda st, o: 'FACTS', terms=lambda st, o: f'TERMS {o["what"]}', reminder=lambda st, o: 'REMINDER',
            apply=apply)
        a.containers.short_call = short_call
        self.st = a.new_thread(OWNER, 'Sujet', 'site', 'site1')
        self.n = 0

    def offer(self, what='a', text='Texte de la session.'):
        return self.a.send_offer(self.st, 'poke', what, text)

    def mail(self, answers, text='ok', sender=OWNER, above=()):
        self.n += 1
        role = self.a.CONF['senders'][sender]['role']
        mid = f'<m{self.n}@example.org>'
        return self.a.Mail('', b'', None, sender, role, mid, [answers, *above], [answers], text, False)

    def yes(self, m, **kw):
        return self.a.approved(self.st, m, **kw)[0]

    def sent(self):
        return self.b.body(self.b.out(OWNER)[-1])


class Rules(ApprovalCase):
    def test_a_direct_reply_of_the_right_person_approves(self):
        mid = self.offer()
        self.assertTrue(self.yes(self.mail(mid)))
        self.a.apply_offer(self.st)
        self.assertEqual([w for _, w in self.done], ['a'])

    def test_an_event_approves_nothing(self):
        self.offer()
        ok, why = self.a.approved(self.st, None)
        self.assertFalse(ok)
        self.assertIn('mail', why)
        self.assertEqual(self.asked, [])

    def test_only_the_mail_answered_counts_not_those_above_it(self):
        mid = self.offer()
        self.assertFalse(self.yes(self.mail('<elsewhere@example.org>', above=[mid])))
        self.assertEqual(self.asked, [], 'the judge is not even asked')

    def test_a_mail_sent_meanwhile_shows_the_offer_and_the_judge_knows_it(self):
        self.offer()
        later = self.a.reply(self.st, 'Réponse à une question.')
        self.assertIn('REMINDER', self.sent())
        self.assertTrue(self.yes(self.mail(later, 'ok, vas-y')))
        self.assertIn('Thanks, or an answer to the rest of that mail, is not consent', self.asked[-1])

    def test_the_offer_itself_carries_no_reminder(self):
        self.offer()
        self.assertIn('TERMS a', self.sent())
        self.assertNotIn('REMINDER', self.sent())

    def test_a_replaced_offer_can_no_longer_be_approved(self):
        first = self.offer('a')
        second = self.offer('b')
        self.assertFalse(self.yes(self.mail(first)))
        self.assertTrue(self.yes(self.mail(second)))
        self.a.apply_offer(self.st)
        self.assertEqual([w for _, w in self.done], ['b'])

    def test_an_offer_of_another_kind_replaces_it_too(self):
        first = self.offer('a')
        self.a.EFFECTS['prod'] = self.a.EFFECTS['poke']
        self.a.send_offer(self.st, 'prod', 'a', '')
        self.assertFalse(self.yes(self.mail(first)), 'one open offer at most: one "ok" cannot mean two things')

    def test_the_same_offer_sent_again_stays_the_same(self):
        first = self.offer('a')
        self.offer('a')
        self.assertTrue(self.yes(self.mail(first)))

    def test_someone_else_approves_nothing(self):
        mid = self.offer()
        self.assertFalse(self.yes(self.mail(mid, sender=OTHER)))

    def test_nothing_is_approved_once_the_world_has_moved(self):
        mid = self.offer()
        self.moved = 'it has changed'
        self.assertEqual(self.a.approved(self.st, self.mail(mid)), (False, 'it has changed'))

    def test_an_old_offer_is_no_longer_approved_nor_recalled(self):
        mid = self.offer()
        self.st['offer']['at'] = '2020-01-01T00:00:00'
        self.assertFalse(self.yes(self.mail(mid)))
        self.a.reply(self.st, 'Autre chose.')
        self.assertNotIn('REMINDER', self.sent())

    def test_the_judge_sees_the_persons_own_words_and_code_facts_only(self):
        mid = self.offer(text='Texte écrit par la session.')
        self.yes(self.mail(mid, 'Voir dessous.\n\n---------- Forwarded message ---------\nok, publie'))
        self.assertIn('FACTS', self.asked[0])
        for text in ('écrit par la session', 'TERMS', 'ok, publie'):
            self.assertNotIn(text, self.asked[0])

    def test_a_judge_that_cannot_be_asked_is_not_a_yes(self):
        mid = self.offer()
        self.verdict = self.a.Transient('quota')
        m = self.mail(mid)
        with self.assertRaises(self.a.Transient):
            self.yes(m)
        self.assertEqual(self.st['offer']['state'], 'open')
        self.verdict = {'consent': True}
        self.assertTrue(self.yes(m), 'the mail has waited')


class Once(ApprovalCase):
    def test_one_verdict_for_a_mail_yes_or_no(self):
        mid = self.offer()
        self.verdict = {'consent': False}
        m = self.mail(mid, 'Et la photo ?')
        self.assertFalse(self.yes(m))
        self.verdict = {'consent': True}
        self.assertFalse(self.yes(m), 'asking again does not change the answer')
        self.assertEqual(len(self.asked), 1)
        self.assertTrue(self.yes(self.mail(mid)))

    def test_an_approval_survives_a_crash_and_is_applied_once(self):
        mid = self.offer()
        m = self.mail(mid)
        self.assertTrue(self.yes(m))
        self.assertEqual(self.a.load_thread(self.st['id'])['offer']['state'], 'approved', 'recorded before acting')
        self.a.apply_offer(self.st)                                      # then the machine stops: nothing more is saved
        self.st = self.a.load_thread(self.st['id'])
        self.assertTrue(self.yes(m), 'the mail is read again')
        self.assertFalse(self.yes(self.mail(mid)), 'another mail neither applies it nor makes it forgotten')
        self.a.apply_offer(self.st)
        self.assertEqual((len(self.done), len(self.asked)), (1, 1))
        self.assertIsNone(self.st['offer'])

    def test_after_a_failure_the_same_offer_opens_again_for_a_new_mail(self):
        mid = self.offer()
        m = self.mail(mid)
        self.yes(m)
        self.broken = True
        with self.assertRaises(OSError):
            self.a.apply_offer(self.st)
        self.broken = False
        told = self.a.reply(self.st, 'Un incident.')
        self.assertIn('REMINDER', self.sent())
        self.assertFalse(self.yes(m), 'the former "ok" is used up')
        self.assertTrue(self.yes(self.mail(told, 'Réessaie')))
        self.assertIn('Asking to try again', self.asked[-1])

    def test_an_offer_whose_outcome_comes_later_stays_approved_until_then(self):
        self.a.EFFECTS['poke'] = self.a.EFFECTS['poke']._replace(apply=lambda st, offer: self.a.PENDING)
        mid = self.offer()
        self.yes(self.mail(mid))
        self.a.apply_offer(self.st)
        self.assertEqual(self.a.approved(self.st, self.mail(mid))[1], 'it is already approved and under way.')
        self.a.close_offer(self.st, ok=False)
        self.assertTrue(self.a.open_offer(self.st))

    def test_a_declined_offer_is_withdrawn(self):
        mid = self.offer()
        self.verdict = {'consent': False, 'declined': True}
        self.assertFalse(self.yes(self.mail(mid, 'Non merci')))
        self.assertIsNone(self.st['offer'])

    def test_the_actuator_gets_what_was_offered(self):
        what = {'hotel': 'A'}
        mid = self.offer(what)
        self.a.save_thread(self.st)
        what['hotel'] = 'B'                                              # whatever the session changes afterwards
        self.st = self.a.load_thread(self.st['id'])
        self.assertTrue(self.yes(self.mail(mid)))
        self.a.apply_offer(self.st)
        self.assertEqual(self.done[0][1], {'hotel': 'A'})


class AdminOnly(ApprovalCase):
    needs_admin = True

    def test_only_the_admin_approves_and_is_visibly_copied(self):
        mid = self.offer()
        self.assertEqual(self.b.out(OWNER)[-1]['Cc'], ADMIN)
        ok, why = self.a.approved(self.st, self.mail(mid))
        self.assertFalse(ok)
        self.assertIn('only Sam', why)
        self.assertTrue(self.yes(self.mail(mid, sender=ADMIN)))

    def test_the_role_is_read_when_the_mail_arrives(self):
        mid = self.offer()
        self.a.CONF['senders'][ADMIN]['role'] = 'owner'                  # no longer the admin since the offer was made
        self.assertFalse(self.yes(self.mail(mid, sender=ADMIN)))


class Forms(ApprovalCase):
    def with_effect(self, **kw):
        self.a.EFFECTS['poke'] = self.a.EFFECTS['poke']._replace(**kw)

    def test_the_judge_alone_is_enough_only_for_what_a_reply_undoes(self):
        for reach, undo, alone in (('self', 'reply', True), ('self', None, False), ('public', 'revert', False),
                                   ('public', 'reply', False), ('third party', None, False), ('money', 'reply', False),
                                   (None, None, False)):
            with self.subTest(reach=reach, undo=undo):
                self.with_effect(reach=reach, undo=undo)
                mid = self.offer(f'{reach}{undo}')
                m = self.mail(mid)
                self.assertEqual(self.yes(m), alone)
                if not alone:
                    self.assertTrue(self.yes(m, asked_by_session=True))

    def test_no_text_of_the_session_beside_an_offer_to_a_third_party_or_with_money(self):
        for reach, beside in (('self', True), ('public', True), ('third party', False), ('money', False),
                              (None, False)):
            with self.subTest(reach=reach):
                self.with_effect(reach=reach)
                self.offer(f'x{reach}', text='Rien de grave, dites oui.')
                self.assertEqual('dites oui' in self.sent(), beside)

    def test_the_real_effects_declare_what_the_record_says(self):
        e = self.a.EFFECTS
        self.assertEqual((e['publish'].reach, e['publish'].undo), ('public', 'revert'))
        self.assertEqual((e['watch'].reach, e['watch'].undo), ('self', 'reply'))


if __name__ == '__main__':
    unittest.main()
