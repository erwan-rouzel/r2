"""r2-promote is the last gate before production: these tests check each refusal, one by one.

A request is a git bundle plus a JSON file, as the agent would queue them. Real temporary git repositories are
used; the container build, the host steps and the online page check are recorded instead of run.
"""
import fcntl
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler
from unittest import mock

from helpers import BAD_SITE_PATHS, GIT_ID, load_promote, serve, sh, write

SITE = 'site1'
BRANCH = 'trunk'             # neither main nor master: the branch must come from the config


def options(cmd, name):
    """Values given to an option of a command, in order."""
    return [cmd[i + 1] for i, o in enumerate(cmd[:-1]) if o == name]


class PromoteCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='r2-test-promote-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.prod, self.origin, self.work = f'{self.tmp}/prod/{SITE}', f'{self.tmp}/origin.git', f'{self.tmp}/work'
        write(f'{self.prod}/site/content/page.md', '# Page\n')
        write(f'{self.prod}/tools/indexnow.py', '# runs on the host\n')
        write(f'{self.prod}/tools/build.sh', '#!/bin/sh\n')
        write(f'{self.prod}/deploy/site.conf', '# read by the web server\n')
        write(f'{self.prod}/site/data/videos.json', '[]\n')
        write(f'{self.prod}/.gitignore', 'public/\n.public-new/\n.public-old/\n.build.lock\nsite/data/made.json\n')
        self.live, self.new = f'{self.prod}/public', f'{self.prod}/.public-new'     # served, and filled by a build
        write(f'{self.live}/index.html', 'live')
        sh('git', 'init', '-q', '-b', BRANCH, cwd=self.prod)
        sh('git', 'add', '-A', cwd=self.prod)
        sh('git', *GIT_ID, 'commit', '-q', '-m', 'start', cwd=self.prod)
        sh('git', 'init', '-q', '--bare', '-b', BRANCH, self.origin)
        sh('git', 'remote', 'add', 'origin', self.origin, cwd=self.prod)
        sh('git', 'push', '-q', 'origin', BRANCH, cwd=self.prod)
        sh('git', 'clone', '-q', self.prod, self.work)           # stands for r2's preprod clone
        self.base = self.head_of(self.prod)
        conf = {'claude': {'image': 'test-image'}, 'content_paths': ['site/content/', 'site/data/'],
                'limits': {'container_memory': '4g'},
                'sites': {SITE: {'repo': self.prod, 'production': 'https://www.example.org', 'branch': BRANCH,
                                 'build': ['tools/build.sh', '--production'], 'build_env': {'INDEXNOW': '0'},
                                 'read_only_mounts': ['/somewhere/texts'],
                                 'post_publish': [['python3', '-I', 'tools/indexnow.py', 'public']],
                                 'host_executed': ['deploy/', 'tools/indexnow.py'],
                                 'generated_paths': ['site/data/videos.json']}}}
        write(f'{self.tmp}/r2.yaml', json.dumps(conf))
        self.p = load_promote(f'{self.tmp}/r2.yaml', self.tmp)

    def head_of(self, repo):
        return sh('git', 'rev-parse', 'HEAD', cwd=repo).strip()

    def change(self, path='site/content/page.md', content='# Page\n\nChanged.\n', symlink_to=None):
        """What r2 does in its clone: one commit on top of production."""
        full = f'{self.work}/{path}'
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if symlink_to:
            os.symlink(symlink_to, full)
        else:
            write(full, content)
        sh('git', 'add', '-A', cwd=self.work)
        sh('git', *GIT_ID, 'commit', '-q', '-m', 'change', cwd=self.work)
        return self.head_of(self.work)

    def request(self, name='20261213-120000-abcdef__thread1', **over):
        sh('git', 'bundle', 'create', '-q', f'{self.p.QOUT}/{name}.bundle', f'origin/{BRANCH}..HEAD', cwd=self.work)
        req = {'site': SITE, 'base': self.base, 'head': self.head_of(self.work), 'pages': ['/page'],
               'approved_by': 'owner', **over}
        return name, req

    def promote(self, **over):
        return self.p.promote(*self.request(**over))

    def commit_in_production(self, message):
        """What the owner does by hand in production, and r2 takes up before its own change."""
        sh('git', 'add', '-A', cwd=self.prod)
        sh('git', *GIT_ID, 'commit', '-q', '-m', message, cwd=self.prod)
        sh('git', 'push', '-q', 'origin', BRANCH, cwd=self.prod)
        sh('git', 'pull', '-q', cwd=self.work)
        self.base = self.head_of(self.prod)

    def times_out(self, when):
        """The commands that answer to `when` do not end; the others run as before."""
        recorded = self.p.run

        def run(cmd, **kw):
            if when(cmd):
                raise subprocess.TimeoutExpired(cmd, 300)
            return recorded(cmd, **kw)
        self.p.run = run

    def assertRefused(self, res, fragment):
        self.assertIsInstance(res, dict)
        self.assertFalse(res['ok'], res)
        self.assertIn(fragment, res['error'])
        self.assertEqual(self.head_of(self.prod), self.base, 'production must not move')
        self.assertEqual(self.head_of(self.origin), self.base, 'nothing may be pushed')
        self.assertEqual(self.p.calls['host'], [], 'nothing may run on the host')
        self.assertEqual(self.p.calls['docker'], [], 'nothing may be built')

    # ---- accepted

    def test_content_change_is_published_and_pushed(self):
        head = self.change()
        res = self.promote()
        self.assertTrue(res['ok'], res)
        self.assertEqual(res['commit'], head)
        self.assertEqual(self.head_of(self.prod), head)
        self.assertEqual(self.head_of(self.origin), head)
        self.assertTrue(res['pushed'])
        self.assertEqual(res['code_files'], [])
        self.assertEqual(self.p.calls['pages'], ['https://www.example.org/page'])
        self.assertEqual(len(self.p.calls['docker']), 1)
        self.assertEqual(self.p.calls['host'], [(['python3', '-I', 'tools/indexnow.py', 'public'], self.prod)])

    def test_a_place_in_a_page_is_checked_as_the_page(self):
        asked = []

        class Site(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                asked.append(self.path)
                self.send_response(200)
                self.end_headers()
        port = serve(self, Site).server_address[1]
        self.assertTrue(self.p.real_page_ok(f'http://127.0.0.1:{port}/list/#zoé'))
        self.assertEqual(asked, ['/list/'])

    def test_code_change_approved_by_admin_is_published(self):
        self.change('hugo.toml', 'title = "x"\n')
        res = self.promote(approved_by='admin')
        self.assertTrue(res['ok'], res)
        self.assertEqual(res['code_files'], ['hugo.toml'])

    # ---- refused

    def test_unknown_site_or_malformed_commit_is_refused(self):
        self.change()
        for over in ({'site': 'other'}, {'base': 'master'}, {'head': '../x'}, {'head': ''}):
            with self.subTest(over):
                self.assertRefused(self.promote(**over), 'invalid request')

    def test_uncommitted_work_in_production_makes_it_wait(self):
        self.change()
        write(f'{self.prod}/site/content/draft.md', 'someone is working here\n')
        res = self.promote()
        self.assertIn('wait', res)
        self.assertEqual(self.head_of(self.prod), self.base)

    def test_regenerated_files_left_uncommitted_do_not_block(self):
        self.change()
        write(f'{self.prod}/site/data/videos.json', '[1]\n')       # rewritten every night, never committed
        self.assertTrue(self.promote()['ok'])

    def test_production_changed_since_the_preview_is_refused(self):
        self.change()
        name, req = self.request()
        write(f'{self.prod}/site/content/other.md', 'direct change\n')
        sh('git', 'add', '-A', cwd=self.prod)
        sh('git', *GIT_ID, 'commit', '-q', '-m', 'direct', cwd=self.prod)
        moved = self.head_of(self.prod)
        res = self.p.promote(name, req)
        self.assertFalse(res['ok'])
        self.assertIn('production has changed', res['error'])
        self.assertEqual(self.head_of(self.prod), moved)

    def test_bundle_that_does_not_hold_the_announced_commit_is_refused(self):
        self.change()
        self.assertRefused(self.promote(head='a' * 40), 'does not contain the announced commit')

    def test_symlink_is_refused(self):
        self.change('site/content/passwd', symlink_to='/etc/passwd')
        self.assertRefused(self.promote(approved_by='admin'), 'symbolic links')

    def test_host_executed_file_is_refused_even_with_admin_approval(self):
        self.change('tools/indexnow.py', 'import os\n')
        self.assertRefused(self.promote(approved_by='admin'), 'reserved files')

    def test_new_file_under_a_host_executed_directory_is_refused(self):
        self.change('deploy/hook.sh', 'echo x\n')
        self.assertRefused(self.promote(approved_by='admin'), 'reserved files')

    def test_host_executed_file_with_a_space_in_its_name_is_refused(self):
        self.change('deploy/my hook.sh', 'echo x\n')
        self.assertRefused(self.promote(approved_by='admin'), 'reserved files')

    def test_host_executed_file_with_a_non_ascii_name_is_refused(self):
        self.change('deploy/é.sh', 'echo x\n')
        self.assertRefused(self.promote(approved_by='admin'), 'reserved files')

    def test_moving_a_host_executed_file_away_is_refused(self):
        """A rename must count under both names: git would otherwise report the new name only."""
        sh('git', 'mv', 'tools/indexnow.py', 'site/content/indexnow.py', cwd=self.work)
        sh('git', *GIT_ID, 'commit', '-q', '-m', 'move', cwd=self.work)
        self.assertRefused(self.promote(approved_by='admin'), 'reserved files')

    def test_symlink_with_a_non_ascii_name_is_refused(self):
        self.change('site/content/é', symlink_to='/etc/passwd')
        self.assertRefused(self.promote(approved_by='admin'), 'symbolic links')

    def test_file_replaced_by_a_symlink_is_refused(self):
        os.remove(f'{self.work}/site/content/page.md')
        self.change('site/content/page.md', symlink_to='/etc/passwd')
        self.assertRefused(self.promote(approved_by='admin'), 'symbolic links')

    def test_symlink_replaced_by_a_file_is_refused(self):
        """A link on the old side counts too (none can be there: they are refused on the way in)."""
        os.symlink('page.md', f'{self.prod}/site/content/link')
        self.commit_in_production('link')
        os.remove(f'{self.work}/site/content/link')
        self.change('site/content/link', 'now a file\n')
        self.assertRefused(self.promote(approved_by='admin'), 'symbolic links')

    def test_uncommitted_file_with_a_non_ascii_name_in_production_makes_it_wait(self):
        self.change()
        write(f'{self.prod}/site/content/été.md', 'draft\n')
        self.assertIn('wait', self.promote())

    def test_code_change_without_admin_approval_is_refused(self):
        self.change('hugo.toml', 'title = "x"\n')
        for who in ('owner', None, 'Admin'):
            with self.subTest(who):
                self.assertRefused(self.promote(approved_by=who), "without the admin's approval")

    def test_content_and_code_together_need_the_admin(self):
        write(f'{self.work}/layouts.py', 'x\n')
        self.change()
        self.assertRefused(self.promote(), "without the admin's approval")

    def test_regenerated_file_changed_by_r2_is_refused(self):
        self.change('site/data/videos.json', '[2]\n')
        self.assertRefused(self.promote(approved_by='admin'), 'regenerated')

    def test_failed_build_rolls_production_back(self):
        self.change()
        self.p.build_ok = False
        res = self.promote()
        self.assertFalse(res['ok'])
        self.assertIn('production build failed', res['error'])
        self.assertEqual(self.head_of(self.prod), self.base)
        self.assertEqual(self.head_of(self.origin), self.base)
        self.assertEqual(sh('git', 'status', '--porcelain', cwd=self.prod), '')

    # ---- what runs, and where

    def test_a_build_whose_output_is_not_utf8_is_judged_by_its_result(self):
        real = subprocess.run
        with mock.patch.object(self.p, 'run', self.p.real_run), mock.patch.object(
                self.p.subprocess, 'run', lambda cmd, **kw: real(['printf', r'caf\351'], **kw)):
            self.assertEqual(self.p.docker_build('site1', [], {}), (True, 'caf\ufffd'))
            self.assertIsNone(self.p.attempt('x', ['y']))

    def test_production_build_runs_in_a_hardened_container_without_network(self):
        self.change()
        self.promote()
        (cmd, _), = self.p.calls['docker']
        image = cmd.index('test-image')
        opts, command = cmd[2:image], cmd[image + 1:]
        self.assertEqual(command, ['tools/build.sh', '--production'], 'the build command comes from the config')
        option = lambda name: options(opts, name)      # noqa: E731
        self.assertEqual(option('--network'), ['none'])
        self.assertEqual(option('--cap-drop'), ['ALL'])
        self.assertEqual(option('--security-opt'), ['no-new-privileges'])
        self.assertEqual(option('--memory'), ['4g'])
        self.assertTrue(option('--pids-limit'))
        self.assertEqual(option('-v'), [f'{self.prod}:{self.prod}:ro', f'{self.new}:{self.new}',
                                        '/somewhere/texts:/somewhere/texts:ro'],
                         'the repository is read-only, what the host runs and git\'s folder included')
        self.assertEqual(option('-e'), ['INDEXNOW=0', f'R2_OUTPUT={self.new}'])
        self.assertEqual(option('--name'), [f'r2-promote-{SITE}'], 'so that it can be stopped')
        self.assertIn('--rm', opts)

    # ---- a build cannot write the repository (docs/adr/0026, 0027)

    def refused(self, leave, named):
        """A build that writes a page and does what `leave` does is refused for what is `named`, the site unchanged."""
        def build(new):
            write(f'{new}/sub/index.html', 'built')
            leave(new)
        self.p.build = build
        ok, out, _ = self.p.build_site(SITE)
        self.assertFalse(ok)
        self.assertIn(f'{named}: refused (live site unchanged)', out)
        self.assertEqual(open(f'{self.live}/index.html').read(), 'live')
        self.assertFalse(os.path.lexists(self.new), 'what was refused is removed')
        self.assertEqual(self.p.calls['host'], [])

    def test_what_a_build_keeps_is_held_outside_the_repository(self):
        write(f'{self.prod}/site/data/made.json', 'as the last build by hand left it')
        self.p.CONF['sites'][SITE]['build_scratch'] = ['site/resources/', 'site/data/made.json']
        self.assertTrue(self.p.build_site(SITE)[0])
        (cmd, _), = self.p.calls['docker']
        kept = f'{os.path.realpath(self.p.KEPT)}/{SITE}/site'
        self.assertEqual(options(cmd, '-v'), [f'{self.prod}:{self.prod}:ro', f'{self.new}:{self.new}',
                                              f'{kept}/resources:{self.prod}/site/resources',
                                              f'{kept}/data/made.json:{self.prod}/site/data/made.json',
                                              '/somewhere/texts:/somewhere/texts:ro'])
        self.assertFalse(kept.startswith(os.path.realpath(self.prod) + os.sep),
                         'what a build keeps is held outside the repository')
        self.assertTrue(os.path.isdir(f'{kept}/resources'))
        self.assertTrue(os.path.isdir(f'{self.prod}/site/resources'), 'the place of the mount')
        self.assertEqual(open(f'{kept}/data/made.json').read(), 'as the last build by hand left it')
        self.assertEqual(sh('git', 'status', '--porcelain', cwd=self.prod), '')

    def test_what_a_build_keeps_is_where_and_what_the_config_says(self):
        """Or the build is not run: a mount would go elsewhere, or a file of the repository would show as changed."""
        site = self.p.CONF['sites'][SITE]
        kept = f'{os.path.realpath(self.p.KEPT)}/{SITE}'

        def link_instead_of_the_folder():          # what a build could leave for the next one, were it given a/
            os.makedirs(kept, exist_ok=True)
            os.symlink(self.tmp, f'{kept}/cache')
        cases = {'a file that git does not ignore': (['site/data/videos.json'], lambda: None),
                 'a file that is missing': (['site/data/made.json'], lambda: None),
                 'a folder named as a file': (['site/content'], lambda: None),
                 'a file named as a folder': (['site/data/videos.json/'], lambda: None),
                 'kept elsewhere': (['cache/'], link_instead_of_the_folder)}
        for case, (paths, before) in cases.items():
            with self.subTest(case):
                site['build_scratch'] = paths
                before()
                ok, out, _ = self.p.build_site(SITE)
                self.assertFalse(ok)
                self.assertIn('build_scratch', out)
                self.assertEqual(self.p.calls['docker'], [], 'nothing is built')

    def test_build_is_served_once_it_has_succeeded(self):
        write(f'{self.live}/old.html', 'a page that the new build no longer makes')

        def build(new):
            self.assertEqual(os.listdir(new), [], 'the build starts from an empty folder')
            write(f'{new}/sub/index.html', 'built')
            os.chmod(f'{new}/sub/index.html', 0o4777)
            os.chmod(f'{new}/sub', 0o777)
            self.assertEqual(open(f'{self.live}/index.html').read(), 'live', 'nothing is served before the build ends')
        self.p.build = build
        ok, _, warnings = self.p.build_site(SITE)
        self.assertTrue(ok)
        self.assertEqual(warnings, [])
        self.assertEqual(os.listdir(self.live), ['sub'])
        self.assertEqual(open(f'{self.live}/sub/index.html').read(), 'built')
        mode = lambda path: stat.S_IMODE(os.stat(path).st_mode)         # noqa: E731
        self.assertEqual((mode(f'{self.live}/sub'), mode(f'{self.live}/sub/index.html')), (0o755, 0o644),
                         'the rights of plain pages, whatever the build gave')
        self.assertEqual(sorted(n for n in os.listdir(self.prod) if n.startswith('.public')), [])
        self.assertEqual(len(self.p.calls['host']), 1, 'the host step runs on the pages now served')

    def test_build_that_leaves_more_than_plain_files_is_not_served(self):
        """A symbolic link would make the web server serve a file of the host: nothing of such a build goes online.
        Hiding it does not help: a closed folder is opened, and a tree too deep for a path is walked all the same."""
        def closed(new, mode):
            os.symlink('/etc/hostname', f'{new}/sub/leak')
            os.chmod(f'{new}/sub', mode)

        def deep(new):
            here = os.getcwd()
            os.chdir(new)
            try:
                for _ in range(30):                     # 30 names of 200 characters: longer than any path
                    os.mkdir('d' * 200)
                    os.chdir('d' * 200)
                os.symlink('/etc/hostname', 'leak')
            finally:
                os.chdir(here)
        self.refused(lambda new: os.symlink('/etc/hostname', f'{new}/sub/leak'), 'sub/leak')
        self.refused(lambda new: os.symlink('/etc', f'{new}/sub/etc'), 'sub/etc')
        self.refused(lambda new: os.mkfifo(f'{new}/sub/pipe'), 'sub/pipe')
        self.refused(lambda new: closed(new, 0), 'sub/leak')
        self.refused(lambda new: closed(new, 0o400), 'sub/leak')
        self.refused(deep, '/leak')

    def test_build_that_fails_or_writes_nothing_leaves_the_site_as_it_was(self):
        written, self.p.build = self.p.build, lambda new: None
        ok, out, _ = self.p.build_site(SITE)
        self.assertFalse(ok, 'a build that ignores R2_OUTPUT')
        self.assertIn('wrote nothing', out)
        self.p.build, self.p.build_ok = written, False
        self.assertFalse(self.p.build_site(SITE)[0])
        self.assertEqual(open(f'{self.live}/index.html').read(), 'live')
        self.assertFalse(os.path.lexists(self.new))

    def test_refused_build_rolls_production_back(self):
        self.change()
        self.p.build = lambda new: os.symlink('/etc/hostname', f'{new}/leak')
        res = self.promote()
        self.assertFalse(res['ok'])
        self.assertIn('not a plain file: leak: refused', res['error'])
        self.assertEqual(self.head_of(self.prod), self.base)
        self.assertEqual(open(f'{self.live}/index.html').read(), 'live')

    def test_build_that_raises_rolls_production_back(self):
        """Whatever a build does to the owner's script, production does not stay ahead of its pages."""
        self.change()

        def build(new):
            raise OSError('no space left on device')
        self.p.build = build
        res = self.promote()
        self.assertFalse(res['ok'])
        self.assertIn('no space left on device', res['error'])
        self.assertEqual(self.head_of(self.prod), self.base)

    def test_build_holds_the_lock_of_the_site(self):
        """A build run by hand takes the same lock: it does not replace the pages while r2-promote does."""
        self.p.CONF['sites'][SITE]['build_lock'] = '.build.lock'
        held = []

        def build(new):
            write(f'{new}/index.html', 'built')
            with open(f'{self.prod}/.build.lock') as other:
                try:
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    held.append(True)
        self.p.build = build
        self.assertTrue(self.p.build_site(SITE)[0])
        self.assertEqual(held, [True])
        with open(f'{self.prod}/.build.lock') as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)             # released once the pages are in place

    def test_build_does_not_wait_for_ever_for_a_build_by_hand(self):
        """Every publication is behind this one: a build by hand that hangs must not stop them all."""
        self.p.CONF['sites'][SITE]['build_lock'] = '.build.lock'
        self.p.LOCK_WAIT = 0
        with open(f'{self.prod}/.build.lock', 'w') as by_hand:
            fcntl.flock(by_hand, fcntl.LOCK_EX)
            ok, out, _ = self.p.build_site(SITE)
        self.assertFalse(ok)
        self.assertIn('holds its lock', out)
        self.assertEqual(self.p.calls['docker'], [])

    def test_lock_of_a_site_that_git_does_not_ignore_is_refused(self):
        """It would show as uncommitted work, and every publication would wait."""
        self.p.CONF['sites'][SITE]['build_lock'] = '.lock'
        ok, out, _ = self.p.build_site(SITE)
        self.assertFalse(ok)
        self.assertIn('must be ignored by git', out)
        self.assertFalse(os.path.exists(f'{self.prod}/.lock'))

    def test_build_that_does_not_end_is_stopped(self):
        """Stopping the client leaves the container at work: it is removed, so that nothing writes afterwards."""
        def build(new):
            raise subprocess.TimeoutExpired('docker', 1800)
        self.p.build = build
        ok, out, _ = self.p.build_site(SITE)
        self.assertFalse(ok)
        self.assertIn('did not end in time', out)
        self.assertEqual(self.p.calls['removed'], [f'r2-promote-{SITE}'] * 2, 'before the build, and once it is late')

    def test_host_step_through_a_link_is_judged_on_the_file_it_leads_to(self):
        """A link in a protected folder must not lead to the pages that a build wrote, nor out of the repository."""
        write(f'{self.live}/ping.py')
        write(f'{self.tmp}/ping.py')
        os.symlink('../public/ping.py', f'{self.prod}/deploy/built.py')
        os.symlink(f'{self.tmp}/ping.py', f'{self.prod}/deploy/outside.py')
        os.symlink('../tools/indexnow.py', f'{self.prod}/deploy/protected.py')
        self.p.CONF['sites'][SITE]['post_publish'] = [['python3', '-I', f'deploy/{name}.py']
                                                      for name in ('built', 'outside', 'protected')]
        warnings = self.p.host_steps(SITE)
        self.assertEqual([cmd for cmd, _ in self.p.calls['host']], [['python3', '-I', 'deploy/protected.py']])
        self.assertEqual(len(warnings), 2, 'the owner is told of what was not run')
        self.assertIn('deploy/built.py', warnings[0])

    def test_what_goes_wrong_once_the_pages_are_online_is_a_warning(self):
        """Taking the commit back would leave production behind its pages, and say that the site is unchanged."""
        self.p.CONF['sites'][SITE]['rebuild_after'] = ['gone']          # raises: not a site
        self.times_out(lambda cmd: cmd[0] == 'python3')
        head = self.change()
        res = self.promote()
        self.assertTrue(res['ok'], res)
        self.assertEqual(self.head_of(self.prod), head)
        self.assertEqual(open(f'{self.live}/index.html').read(), 'built')
        self.assertEqual(len(res['warnings']), 2, res['warnings'])

    def test_nothing_after_the_pages_are_online_makes_the_publication_fail(self):
        self.p.CONF['sites'][SITE]['post_publish'] = [['python3', '-I', 'tools/indexnow.py', 3]]       # not a text
        self.times_out(lambda cmd: 'push' in cmd)
        head = self.change()
        res = self.promote()
        self.assertTrue(res['ok'], res)
        self.assertFalse(res['pushed'])
        self.assertEqual(self.head_of(self.prod), head)
        self.assertEqual(len(res['warnings']), 2, res['warnings'])

    def test_a_host_step_that_fails_is_a_warning_and_the_next_ones_run(self):
        step = ['python3', '-I', 'tools/indexnow.py']
        self.p.CONF['sites'][SITE]['post_publish'] = [[*step, 'bad'], [*step, 3], [*step, 'good']]
        recorded = self.p.run

        def run(cmd, **kw):
            r = recorded(cmd, **kw)
            return subprocess.CompletedProcess(cmd, 1, '', 'the engine said no') if cmd[-1] == 'bad' else r
        self.p.run = run
        self.change()
        res = self.promote()
        self.assertTrue(res['ok'], res)
        self.assertEqual([cmd[-1] for cmd, _ in self.p.calls['host']], ['bad', 'good'])
        self.assertEqual(len(res['warnings']), 2, res['warnings'])
        self.assertIn('the engine said no', res['warnings'][0])

    def test_content_is_told_from_code_by_whole_names(self):
        self.p.CONF['content_paths'] = ['site/content']
        self.change('site/content.config.js', 'run at build time')
        self.assertIn("without the admin's approval", self.promote()['error'])

    def test_work_folders_that_git_does_not_ignore_are_refused(self):
        """Left by a build that was killed, one would show as uncommitted work, and every publication would wait."""
        write(f'{self.prod}/.gitignore', 'public/\n.public-new/\n')
        ok, out, _ = self.p.build_site(SITE)
        self.assertFalse(ok)
        self.assertIn('.public-old/ must be ignored by git', out)
        self.assertEqual(self.p.calls['docker'], [])

    def test_config_with_a_path_outside_the_repository_or_that_a_build_should_not_write_is_refused(self):
        for settings, _ in BAD_SITE_PATHS:
            with self.subTest(settings):
                conf = json.loads(open(f'{self.tmp}/r2.yaml').read())
                conf['sites'][SITE].update(settings)
                write(f'{self.tmp}/bad.yaml', json.dumps(conf))
                with self.assertRaises(SystemExit):
                    load_promote(f'{self.tmp}/bad.yaml', self.tmp)

    def test_failed_build_runs_no_host_step(self):
        self.change()
        self.p.build_ok = False
        self.promote()
        self.assertEqual(self.p.calls['host'], [])

    def test_host_step_naming_an_unprotected_file_is_not_run(self):
        """r2 can change any file that is not listed in host_executed: such a file never runs on the host."""
        site = self.p.CONF['sites'][SITE]
        for cmd in (['python3', 'tools/build.sh'], ['sh', './tools/../tools/build.sh'],
                    [f'{self.prod}/tools/indexnow.py'],
                    ['python3', '../outside.py']):
            with self.subTest(cmd):
                site['post_publish'] = [cmd]
                self.p.calls['host'].clear()
                self.p.host_steps(SITE)
                self.assertEqual(self.p.calls['host'], [])

    def test_host_step_that_could_load_an_unprotected_module_is_not_run(self):
        """tools/indexnow.py is protected, tools/json.py is not: r2 could add it, and python3 would load it."""
        site = self.p.CONF['sites'][SITE]
        write(f'{self.prod}/deploy/ping.py')
        for cmd, runs in ((['python3', 'tools/indexnow.py'], False), (['python3', 'tools/indexnow.py', '-I'], False),
                          (['node', '-I', 'tools/indexnow.py'], False), (['tools/indexnow.py'], False),
                          (['python3', '-I', 'tools/indexnow.py'], True), (['python3', 'deploy/ping.py'], True)):
            with self.subTest(cmd):
                site['post_publish'] = [cmd]
                self.p.calls['host'].clear()
                self.assertEqual(bool(self.p.host_steps(SITE)), not runs)
                self.assertEqual(bool(self.p.calls['host']), runs)

    def test_host_step_may_be_given_data_files_of_the_repository(self):
        write(f'{self.prod}/.cache/state.json', '{}')
        cmd = ['python3', '-I', 'tools/indexnow.py', 'public', '--state', '.cache/state.json']
        self.p.CONF['sites'][SITE]['post_publish'] = [cmd]
        self.p.host_steps(SITE)
        self.assertEqual(self.p.calls['host'], [(cmd, self.prod)])

    def test_host_step_without_a_program_of_the_repository_is_not_run(self):
        self.p.CONF['sites'][SITE]['post_publish'] = [['curl', 'https://example.org/ping']]
        self.p.host_steps(SITE)
        self.assertEqual(self.p.calls['host'], [])

    # ---- the queue, in a folder that r2 can write (docs/adr/0031)

    def queue(self, **over):
        name, req = self.request(**over)
        write(f'{self.p.QOUT}/{name}.json', json.dumps(req))
        return name

    def result(self, name):
        with open(f'{self.p.QDONE}/{name}.json') as f:
            return json.load(f)

    def test_result_never_follows_a_link(self):
        victim = f'{self.tmp}/victim'
        write(victim, 'mine')
        self.change()
        name = self.queue()
        os.symlink(victim, f'{self.p.QDONE}/{name}.json.tmp')
        self.p.main()
        self.assertTrue(self.result(name)['ok'])
        with open(victim) as f:
            self.assertEqual(f.read(), 'mine')

    def test_results_folder_put_there_by_someone_else_is_refused(self):
        self.change()
        name = self.queue()
        real = f'{self.tmp}/elsewhere'
        os.rename(self.p.QDONE, real)

        def refused(why):
            self.assertEqual(self.p.main(), 1, why)
            self.assertEqual(self.head_of(self.prod), self.base, why)
            self.assertEqual(os.listdir(self.p.QDONE), [], why)
        os.symlink(real, self.p.QDONE)
        refused('a link')
        os.unlink(self.p.QDONE)
        os.rename(real, self.p.QDONE)
        os.chmod(self.p.QDONE, 0o777)
        refused('others can write it')
        os.chmod(self.p.QDONE, 0o750)
        with mock.patch.object(self.p.os, 'getuid', lambda: os.stat(self.p.QDONE).st_uid + 1):
            refused('of another user')
        self.assertEqual(self.p.main(), 0)
        self.assertTrue(self.result(name)['ok'])

    def test_request_that_is_not_a_plain_file_is_refused(self):
        for ext in ('json', 'bundle'):
            for kind in ('link', 'pipe', 'large'):
                with self.subTest(ext=ext, kind=kind):
                    name = f'20261213-120000-abcdef__{ext}-{kind}'
                    if ext == 'bundle':
                        req = {'site': SITE, 'base': self.base, 'head': self.base}
                        write(f'{self.p.QOUT}/{name}.json', json.dumps(req))
                    path = f'{self.p.QOUT}/{name}.{ext}'
                    if kind == 'link':
                        os.symlink(f'{self.tmp}/r2.yaml', path)
                    elif kind == 'pipe':
                        os.mkfifo(path)
                    else:
                        write(path)
                        os.truncate(path, self.p.MAX_BUNDLE + 1)
                    self.p.main()
                    self.assertRefused(self.result(name), '' if kind == 'link' else 'not a plain file')

    # ---- interrupted (docs/adr/0032)

    def interrupted(self, at):
        """A publication stopped as by a reboot: nothing after `at` runs, not even what handles an error."""
        class Stopped(BaseException):
            pass

        def stop(*a, **kw):
            raise Stopped
        head, name = self.change(), self.queue()
        with mock.patch.object(self.p, at, stop), self.assertRaises(Stopped):
            self.p.main()
        self.assertEqual(self.head_of(self.prod), head)
        self.assertEqual(os.listdir(self.p.QDONE), [])
        return name, head

    def test_interrupted_publication_is_resumed(self):
        for at in ('docker_build', 'host_steps', 'page_ok', 'write_result'):
            with self.subTest(at=at):
                self.setUp()
                name, head = self.interrupted(at)
                self.p.main()
                res = self.result(name)
                self.assertTrue(res['ok'], res)
                self.assertEqual((res['commit'], res['files']), (head, ['site/content/page.md']))
                self.assertEqual(self.head_of(self.origin), head)
                self.assertIn(f'r2-promote-{SITE}', self.p.calls['removed'])
                self.assertEqual(self.p.pending(SITE), {}, 'nothing left to resume')

    def test_interrupted_publication_whose_build_then_fails(self):
        for at, online in (('docker_build', False), ('page_ok', True)):
            with self.subTest(at=at):
                self.setUp()
                name, head = self.interrupted(at)
                self.p.build_ok = False
                self.p.main()
                res = self.result(name)
                self.assertEqual(res['ok'], online, 'pages that are served are not taken back')
                self.assertEqual(self.head_of(self.prod), head if online else self.base)

    def test_only_what_was_begun_here_is_resumed(self):
        """r2 cannot have a commit taken back by asking again for one that is already in production."""
        head, name = self.change(), self.queue()
        self.p.main()
        self.assertTrue(self.result(name)['ok'])
        self.p.build_ok = False
        again = '20261213-120001-abcdef__thread1'
        os.rename(f'{self.p.QOUT}/{name}.bundle', f'{self.p.QOUT}/{again}.bundle')
        os.rename(f'{self.p.QOUT}/{name}.json', f'{self.p.QOUT}/{again}.json')
        self.p.main()
        self.assertIn('production has changed', self.result(again)['error'])
        self.assertEqual(self.head_of(self.prod), head)

    def test_pages_left_aside_by_an_interruption_are_put_back(self):
        os.rename(self.live, f'{self.prod}/.public-old')
        self.p.build_ok = False
        self.p.build_site(SITE)
        with open(f'{self.live}/index.html') as f:
            self.assertEqual(f.read(), 'live')

    # ---- the agent is silent (docs/adr/0034)

    def test_a_silent_agent_is_told_once_a_day(self):
        alive, notices = f'{self.p.DATA}/log/alive', lambda: [c for c, _ in self.p.calls['host'] if 'sudo' in c]
        with mock.patch.object(self.p.time, 'monotonic', lambda: 1e6):
            self.p.main()
            self.assertEqual(notices(), [])
            os.utime(alive, (0, 0))
            self.p.main()
            self.p.main()
            self.assertEqual(len(notices()), 1)
            self.assertIn('silent', notices()[0][-1])
        os.unlink(f'{self.p.STATE}/r2-promote.told-silent.json')
        with mock.patch.object(self.p.time, 'monotonic', lambda: 60.0):
            self.p.main()
        self.assertEqual(len(notices()), 1, 'the server has just started: the agent could not speak before')

    def test_a_notice_that_did_not_leave_is_tried_again_after_an_hour(self):
        with mock.patch.object(self.p, 'attempt', return_value='failed') as attempt:
            clock = self.p.time.time()
            for later, count in ((0, 1), (1800, 1), (3700, 2)):
                with mock.patch.object(self.p.time, 'time', lambda t=clock + later: t):
                    self.p.tell_admin('k', 's', 't')
                self.assertEqual(attempt.call_count, count)

    def test_dependent_site_is_rebuilt_with_its_own_settings(self):
        other = f'{self.tmp}/prod/site2'
        write(f'{other}/tools/build.sh', '#!/bin/sh\n')
        write(f'{other}/.gitignore', '.public-*/\n')
        sh('git', 'init', '-q', cwd=other)
        self.p.CONF['sites']['site2'] = {'repo': other, 'build': ['make', 'site'], 'build_env': {'X': '1'},
                                         'read_only_mounts': [self.prod]}
        self.p.CONF['sites'][SITE]['rebuild_after'] = ['site2']
        self.change()
        self.assertTrue(self.promote()['ok'])
        (first, _), (second, _) = self.p.calls['docker']
        self.assertEqual(second[second.index('test-image') + 1:], ['make', 'site'])
        self.assertIn(f'{other}:{other}:ro', second)
        self.assertIn(f'{self.prod}:{self.prod}:ro', second, 'the first site is only read by the second build')
        self.assertIn('X=1', second)

    def test_nightly_build_uses_the_same_container_build(self):
        self.assertEqual(self.p.nightly(SITE), 0)
        self.assertEqual(len(self.p.calls['docker']), 1)
        self.assertEqual(len(self.p.calls['host']), 1)


if __name__ == '__main__':
    unittest.main()
