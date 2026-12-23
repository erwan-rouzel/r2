"""What comes back from a session that has worked on a copy of a site (docs/adr/0018).

The session does what it likes in its copy. r2's clone, where git runs and from where a site is published, must only
ever receive plain files, all of them or none.
"""
import io
import os
import tarfile
import unittest
from unittest import mock

from helpers import scenarios

ADMIN = scenarios.ADMIN
PAGE = 'site/content/page.md'
PROPOSE = {'action': 'propose', 'message': 'Voici.', 'summary': 'x', 'show': ['/page']}
REPLY = {'action': 'reply', 'message': 'Voilà.'}


class Return(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.clone = f'{self.b.data}/clones/site1'

    def play(self, work, *decisions):
        """work(copy): what the session does in its copy, before its first decision."""
        def first(st, prompt):
            work(self.b.copy())
            return decisions[0]
        self.b.script = [first, *decisions[1:]]
        self.b.mail(ADMIN, 'Modifie la page.')
        self.b.tick()

    def changed(self):
        return self.b.a.changed_files('site1')

    def test_changes_additions_and_deletions_come_back(self):
        def work(copy):
            self.b.edit()
            self.b.edit('site/content/new/été.md', 'x')
            os.remove(f'{copy}/hugo.toml')
        self.play(work, REPLY)
        self.assertEqual(sorted(self.changed()), ['hugo.toml', 'site/content/new/', PAGE])
        self.assertTrue(self.b.thread()['holding'], 'a change not proposed yet keeps the preprod')

    def test_links_devices_and_git_directories_stay_there(self):
        def work(copy):
            os.symlink('/etc/passwd', f'{copy}/site/content/passwd.md')
            os.symlink('/etc', f'{copy}/etc')
            os.mkfifo(f'{copy}/pipe')
            for d in ('sub/.git', 'sub2/.GIT'):
                os.makedirs(f'{copy}/{d}')
                open(f'{copy}/{d}/config', 'w').write('[core]\nfsmonitor = touch /tmp/x\n')
            open(f'{copy}/.git/hook', 'w').write('x')
            self.b.edit()
        self.play(work, PROPOSE, REPLY)
        self.assertIn('only plain files and folders are taken', self.b.prompts[-1])
        for name in ('site/content/passwd.md', 'etc', 'pipe', 'sub/.git', 'sub2/.GIT', '.git'):
            self.assertFalse(os.path.lexists(f'{self.clone}/{name}'), name)
        self.assertIsNone(self.b.thread()['offer'], 'proposed only once Claude knows')
        self.assertEqual(self.changed(), [PAGE], 'the rest came back')

    def test_a_file_of_the_site_replaced_by_a_link_is_put_back_not_deleted(self):
        def work(copy):
            os.remove(f'{copy}/{PAGE}')
            os.symlink('/etc/passwd', f'{copy}/{PAGE}')
            os.rename(f'{copy}/tools', f'{copy}/elsewhere')
            os.symlink('elsewhere', f'{copy}/tools')
        self.play(work, REPLY)
        self.assertEqual(self.changed(), ['elsewhere/'])
        self.assertIn('Texte de départ', open(f'{self.clone}/{PAGE}').read())
        self.assertIn('only plain files', ' '.join(self.b.thread()['events']))

    def test_rights_are_ordinary(self):
        def work(copy):
            os.chmod(f'{copy}/{PAGE}', 0o4777)
        self.play(work, REPLY)
        self.assertEqual(os.stat(f'{self.clone}/{PAGE}').st_mode & 0o7777, 0o755)
        self.assertEqual(os.stat(f'{self.clone}/hugo.toml').st_mode & 0o7777, 0o644)

    def cut(self, at):
        """The stream of the way back stops there."""
        real = self.b.a.take

        def take(name, to, *args):
            real(name, to, *args)
            to.truncate(at)
        return mock.patch.object(self.b.a, 'take', take)

    def test_a_stream_cut_short_changes_nothing_and_is_read_again(self):
        for at in (0, 512, 5120):
            self.setUp()
            with self.subTest(at):
                with self.cut(at):
                    self.play(lambda copy: self.b.edit(), PROPOSE)
                st = self.b.thread()
                self.assertTrue(self.b.a.waits(st['work']) and st['work']['lent'])
                self.assertEqual(self.changed(), [])
                self.assertIn('Texte de départ', open(f'{self.clone}/{PAGE}').read())
                scenarios.later(self.b)
                self.b.tick()
                self.assertEqual(self.b.thread()['status'], 'validation', 'the same answer, with its files')

    def test_more_than_the_limits_is_refused_whole(self):
        for limit in ('MAX_TREE_FILES', 'MAX_TREE_MB'):
            with self.subTest(limit), mock.patch.object(self.b.a, limit, 0):
                self.play(lambda copy: self.b.edit(), PROPOSE, REPLY)
                self.assertIn('nothing of this turn was taken', self.b.prompts[-1])
                self.assertEqual(self.changed(), [])

    def test_the_work_of_a_session_that_failed_is_kept(self):
        self.play(lambda copy: self.b.edit(), scenarios.Broken(1, 'boom'))
        self.assertEqual(self.changed(), [PAGE])
        self.assertTrue(self.b.thread()['holding'])

    def test_taken_once_even_if_stopped_and_started_again(self):
        self.play(lambda copy: self.b.edit(), REPLY)
        st = self.b.thread()
        self.b.a.reset_clone('site1')
        st['work'] = {'lent': None}
        self.b.a.site_back(st)
        self.assertEqual(self.changed(), [], 'an old copy does not come back')

    def test_a_folder_left_by_a_run_stopped_on_its_way_is_no_obstacle(self):
        for x in ('old', 'new'):
            os.makedirs(f'{self.b.data}/clones/.site1.{x}/left')
        self.play(lambda copy: self.b.edit(), REPLY)
        self.assertEqual(self.changed(), [PAGE])

    def test_work_that_cannot_be_taken_back_is_not_thrown_away(self):
        self.play(lambda copy: self.b.edit(), scenarios.WORKING)
        copy = self.b.copy()
        with self.cut(0):
            self.b.a.give_up(self.b.thread(), 'an incident')
        self.assertIn('modifié', open(f'{copy}/{PAGE}').read())
        self.assertTrue([m for m in self.b.out(ADMIN) if 'could not be taken back' in self.b.body(m)])

    def test_a_zone_that_does_not_answer_in_time_is_asked_again(self):
        a = self.b.a
        with mock.patch.object(a.containers, 'docker', side_effect=a.TimedOut('docker')), \
                self.assertRaises(a.Transient):
            a.site_files('r2-x', 'true')

    def test_nothing_is_built_when_nothing_has_changed(self):
        self.b.a.build_preview = mock.Mock(side_effect=AssertionError('built'))
        self.play(lambda copy: None, PROPOSE, REPLY)
        self.assertIn('Nothing to propose', self.b.prompts[-1])

    def test_stopped_between_the_two_steps_of_the_exchange(self):
        os.rename(self.clone, f'{self.b.data}/clones/.site1.old')
        self.b.a.mend_clones()
        self.assertEqual(self.changed(), [])

    def test_a_clone_that_moved_meanwhile_is_not_overwritten(self):
        def work(copy):
            self.b.prod_change()
            self.b.a.reset_clone('site1')
        self.play(work, REPLY)
        self.assertTrue(os.path.exists(f'{self.clone}/site/content/other.md'))
        self.assertIsNone(self.b.thread()['work'])

    def test_notes_about_the_site_come_back_as_small_markdown_files(self):
        def work(copy):
            notes = f'{os.path.dirname(copy)}/memory'
            for name, text in (('MEMORY.md', 'Titres sans point.'), ('big.md', 'x' * 300000), ('run.sh', 'x')):
                open(f'{notes}/{name}', 'w').write(text)
            os.symlink('/etc/passwd', f'{notes}/p.md')
            os.makedirs(f'{notes}/folder.md')
        self.play(work, REPLY)
        self.assertEqual(os.listdir(f'{self.b.data}/memory/site1'), ['MEMORY.md'])
        self.play(lambda copy: self.assertEqual(os.listdir(f'{os.path.dirname(copy)}/memory'), ['MEMORY.md']), REPLY)

    def test_the_work_of_a_session_given_up_on_the_way_is_kept(self):
        self.play(lambda copy: self.b.edit(), scenarios.WORKING)
        self.b.a.give_up(self.b.thread(), 'an incident')
        self.assertEqual(self.changed(), [PAGE])

    def test_attachments_of_a_mail_that_arrives_during_the_work_reach_the_copy(self):
        b = self.b
        self.play(lambda copy: None, scenarios.WORKING)
        m = b.mail(ADMIN, 'Avec cette photo.', reply_to={'Message-ID': b.thread()['last_in']['mid']})
        m.add_attachment(b'x', maintype='image', subtype='jpeg', filename='photo.jpg')
        with open(f'{b.a.INBOX}/{b.inbox()[-1]}', 'wb') as f:
            f.write(bytes(m))
        b.tick()
        self.assertIn('Avec cette photo.', b.told()[-1]['message']['content'])
        self.assertEqual(len(os.listdir(f'{os.path.dirname(b.copy())}/attachments')), 1)


class Unpack(unittest.TestCase):
    """The stream is read as if its author were hostile: names that a tar of a real folder never holds."""

    def test_names_that_lead_elsewhere(self):
        b = scenarios.Bench()
        self.addCleanup(b.close)
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w') as tar:
            for name in ('tree/../../out', '/tree/x', 'tree/./x', 'tree/a/../b', 'other/x', 'tree/ok'):
                info = tarfile.TarInfo(name)
                info.size = 1
                tar.addfile(info, io.BytesIO(b'x'))
        b.a.containers.unpack(data, f'{b.tmp}/into', 'tree')
        self.assertEqual([f for _, _, files in os.walk(f'{b.tmp}/into') for f in files], ['ok'])
        self.assertFalse(os.path.exists(f'{b.tmp}/out'))


if __name__ == '__main__':
    unittest.main()
