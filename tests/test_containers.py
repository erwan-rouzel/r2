"""Confinement: what the agent asks Docker to run.

The container is the boundary around Claude, so its command line is a security property. A whole thread is played
(request, preview, "ok", publication) with every `docker` call recorded instead of run; git runs for real. The
assertions are properties (network, read-only mounts, where the token goes), not exact command lines.
"""
import json
import os
import shutil
import subprocess
import time
import unittest
from unittest import mock

from helpers import scenarios

TOKEN = 'TOKEN-SENTINEL-0123456789'
ADMIN = scenarios.ADMIN


def split_mount(value):
    parts = value.split(':')
    return parts[0], parts[1], (parts[2] if len(parts) > 2 else 'rw')


class Call:
    def __init__(self, cmd, env, zone):
        self.cmd, self.env, self.zone = cmd, env or {}, zone         # zone: whose Docker; front is r2's own

    def options(self, image):
        """Docker options of a `docker run`: everything before the image name."""
        return self.cmd[2:self.cmd.index(image)]

    def option(self, name, image):
        opts = self.options(image)
        return [opts[i + 1] for i, o in enumerate(opts) if o == name]


class ContainerCase(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench(live=True)             # nothing replaced: the real functions build the commands
        self.addCleanup(self.b.close)
        a = self.a = self.b.a
        a.STAY = 0
        a.time = a.containers.time = type('NoSleep', (), {'sleep': staticmethod(lambda s: None),
                                                          '__getattr__': lambda _, n: getattr(time, n)})()
        with open(a.CONF['claude']['credential_file'], 'w') as f:
            f.write(TOKEN)
        self.image = a.CONF['claude']['image']
        self.repo = a.CONF['sites']['site1']['repo']
        self.calls, self.decisions = [], []
        self.network_exists, self.relays = True, {}          # {name: state} of the relays already there
        self.printed = ''                                         # output of the session at work
        real_run = a.run

        def run(cmd, timeout=600, **kw):
            zone = next((name for name, z in a.containers.zones().items()
                         if tuple(cmd[:len(z.docker)]) == z.docker), None)
            if not zone:
                return real_run(cmd, timeout=timeout, **kw)
            cmd = ['docker', *cmd[len(a.containers.zones()[zone].docker):]]
            self.calls.append(Call(cmd, kw.get('env'), zone))
            return subprocess.CompletedProcess(cmd, *self.answer(cmd, kw))

        a.run = a.containers.run = run

    def answer(self, cmd, kw):
        if scenarios.on_volume(cmd):
            return scenarios.in_volume(self.b.tmp, cmd, **kw)
        if cmd[1:3] == ['volume', 'rm']:
            shutil.rmtree(f'{self.b.tmp}/volumes/{cmd[-1]}', ignore_errors=True)
        if cmd[1:3] == ['network', 'inspect']:
            return (0 if self.network_exists else 1), '', ''
        if cmd[1] == 'inspect':
            return 0, 'running 0' if 'r2-site-' in cmd[-1] else self.relays.get(cmd[-1], ''), ''
        if cmd[1] == 'logs':
            return 0, self.printed, ''
        if cmd[1] == 'run' and '/relay.py' in cmd:                    # the relay now runs, with its label
            mark = next(x for x in cmd if x.startswith('r2.relay=')).split('=')[1]
            self.relays[cmd[cmd.index('--name') + 1]] = f'true {mark} bridge r2int'
        if 'tools/build.sh' in cmd or 'make' in cmd:                  # what a build leaves
            os.makedirs(f'{self.b.tmp}/volumes/r2-build-site1/tree/public/new', exist_ok=True)
        if cmd[1] == 'run' and 'claude' in cmd and '--tools' in cmd:
            return 0, json.dumps({'type': 'result', 'result': '{"consent": true}'}), ''
        if cmd[1] == 'exec' and '"close"' not in kw['input']:
            decision = self.decisions.pop(0)
            if decision['action'] == 'propose':
                self.b.edit()
            events = [{'type': 'read', 'uuid': json.loads(line)['uuid']} for line in kw['input'].splitlines()]
            events.append({'type': 'result', 'session_id': 's1', 'num_turns': 1, 'result': json.dumps(decision)})
            self.printed = '\n'.join(map(json.dumps, events))
        return 0, '', ''

    def never_ends(self, word):
        """A container that has this word in its command does not end in time."""
        answer = self.answer

        def endless(cmd, kw):
            if cmd[1] == 'run' and word in cmd:
                raise subprocess.TimeoutExpired(cmd, kw.get('timeout'))
            return answer(cmd, kw)
        self.answer = endless

    def play_thread(self):
        """Request, preview, "ok", publication request."""
        self.decisions = [{'action': 'propose', 'lang': 'fr', 'message': 'Voici.', 'summary': 'x', 'show': ['/page']},
                          {'action': 'publish', 'lang': 'fr', 'message': ''}]
        self.b.mail(ADMIN, 'Peux-tu modifier la page ?')
        self.b.tick()
        preview = self.b.out(ADMIN)[-1]
        self.b.mail(ADMIN, 'ok', reply_to=preview)
        self.b.tick()
        self.assertEqual(len(self.b.queued()), 1, 'the thread must reach the publication request')
        self.assertEqual(self.decisions, [])

    def runs(self, what):
        runs = [c for c in self.calls if c.cmd[1] == 'run' and not scenarios.on_volume(c.cmd)]
        return {
            'all': runs,
            'agent': [c for c in runs if 'claude' in c.cmd and '--tools' not in c.cmd],
            'judge': [c for c in runs if 'claude' in c.cmd and '--tools' in c.cmd],
            'build': [c for c in runs if 'tools/build.sh' in c.cmd],
            'build_any': [c for c in runs if c.option('--network', self.image) == ['none']
                          and '/session.py' not in c.cmd],
            'relay': [c for c in runs if '/relay.py' in c.cmd],
            'work': [c for c in runs if '/relay.py' not in c.cmd],
            'files': [c for c in self.calls if scenarios.on_volume(c.cmd)],
        }[what]

    # ---- every container

    def test_thread_runs_the_expected_containers(self):
        self.play_thread()
        self.assertEqual([len(self.runs(k)) for k in ('agent', 'judge', 'build', 'relay')], [2, 2, 1, 2])

    def test_every_call_to_claude_names_the_model_of_the_config(self):
        self.a.CONF['claude']['model'] = 'some-model'
        self.play_thread()
        for run in self.runs('agent') + self.runs('judge'):
            self.assertEqual(run.cmd[run.cmd.index('--model') + 1], 'some-model')
        self.assertEqual(self.a.containers.model('its-own'), ['--model', 'its-own'])
        del self.a.CONF['claude']['model']
        self.assertEqual(self.a.containers.model(), [], 'left to Claude Code')

    def test_no_container_gets_host_privileges(self):
        self.play_thread()
        for c in self.runs('all'):
            opts = c.options(self.image)
            for forbidden in ('--privileged', '-p', '--publish', '--pid', '--cap-add', '--device', '--network=host'):
                self.assertNotIn(forbidden, opts, c.cmd)
            self.assertNotIn('host', c.option('--network', self.image))
            self.assertFalse([o for o in opts if 'docker.sock' in o], c.cmd)

    def test_every_container_is_hardened(self):
        self.a.CONF['limits']['container_memory'] = '4g'
        self.a.CONF['sites']['site1']['generated_paths'] = ['site/data/videos.json']
        self.play_thread()
        self.a.copy_generated('site1')
        self.assertGreaterEqual(len(self.runs('all')), 6)
        for c in self.runs('all'):
            self.assertEqual(c.option('--cap-drop', self.image), ['ALL'], c.cmd)
            self.assertEqual(c.option('--security-opt', self.image), ['no-new-privileges'], c.cmd)
            self.assertTrue(c.option('--pids-limit', self.image), c.cmd)
            self.assertTrue(c.option('--memory', self.image), c.cmd)
        for c in self.runs('work'):
            name = c.option('--name', self.image)
            removed = ['docker', 'rm', '-f', *name] in [x.cmd for x in self.calls[self.calls.index(c):]]
            self.assertTrue('--rm' in c.options(self.image) or name and removed, 'work containers are ephemeral')
            self.assertEqual(c.option('--memory', self.image), ['4g'])

    # ---- the credential stays in the relay

    def test_credential_is_never_on_a_command_line(self):
        self.play_thread()
        self.assertTrue(self.calls)
        for c in self.calls:
            self.assertFalse([x for x in c.cmd if TOKEN in x], c.cmd)

    def test_credential_is_given_to_the_relay_only(self):
        self.play_thread()
        for relay in self.runs('relay'):
            self.assertEqual((relay.env.get('R2_RELAY_CREDENTIAL'), relay.zone), (TOKEN, 'front'))
            self.assertIn('R2_RELAY_CREDENTIAL', relay.option('-e', self.image))
            self.assertIn('R2_RELAY_SERVER_TOOLS=', relay.option('-e', self.image), 'no server tool')
        for c in self.calls:
            if c not in self.runs('relay'):
                self.assertNotIn(TOKEN, c.env.values(), c.cmd)
        for c in self.runs('work'):
            self.assertFalse([e for e in c.option('-e', self.image) if 'R2_RELAY' in e], c.cmd)

    def test_site_sessions_are_not_given_the_web_tools(self):
        self.play_thread()
        self.assertTrue(self.runs('agent'))
        for c in self.runs('agent'):
            cmd = c.cmd
            i = cmd.index('--disallowedTools')
            self.assertEqual(cmd[i + 1:i + 6], ['WebSearch', 'WebFetch', 'ScheduleWakeup', 'CronCreate', 'Monitor'],
                             'no web (the relay refuses it anyway), no waiting')
            self.assertTrue(cmd[i + 6].startswith('--'), 'the list ends before the next option')
            self.assertIn('CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1', c.option('-e', self.image))

    def test_claude_containers_get_a_placeholder_and_the_relay_address(self):
        self.play_thread()
        for c in self.runs('agent') + self.runs('judge'):
            env = c.option('-e', self.image)
            relay = 'r2-relay' if c.zone == 'front' else '127.0.0.1'
            self.assertIn(f'ANTHROPIC_BASE_URL=http://{relay}:8080', env)
            self.assertIn('CLAUDE_CODE_OAUTH_TOKEN=held-by-the-relay', env)
            self.assertFalse([e for e in env if 'PROXY' in e.upper()], 'no general-purpose proxy')
        for c in self.runs('build'):
            self.assertFalse([e for e in c.option('-e', self.image) if 'ANTHROPIC' in e or 'CLAUDE' in e])

    def test_api_key_mode_changes_the_placeholder_and_the_relay_mode(self):
        self.a.CONF['claude']['auth'] = 'api_key'
        self.play_thread()
        for c in self.runs('agent') + self.runs('judge'):
            env = c.option('-e', self.image)
            self.assertIn('ANTHROPIC_API_KEY=held-by-the-relay', env)
            self.assertFalse([e for e in env if e.startswith('CLAUDE_CODE_OAUTH_TOKEN')])
        for relay in self.runs('relay'):
            self.assertIn('R2_RELAY_AUTH=api_key', relay.option('-e', self.image))

    def test_unknown_auth_mode_starts_nothing(self):
        self.a.CONF['claude']['auth'] = 'other'
        with self.assertRaises(RuntimeError):
            self.a.containers.ensure_relay()
        self.assertEqual(self.runs('all'), [])

    # ---- relay container

    def test_relay_is_locked_down(self):
        self.a.containers.ensure_relay()
        relay, = self.runs('relay')
        opts = relay.options(self.image)
        self.assertIn('--read-only', opts)
        self.assertEqual(relay.option('--user', self.image), ['65534:65534'])
        self.assertEqual(relay.option('-v', self.image), [f'{self.a.ROOT}/agent/relay.py:/relay.py:ro'],
                         'the relay sees one file of the host: its own code, read-only')

    def test_relay_is_kept_while_nothing_changes_and_replaced_when_the_credential_does(self):
        self.a.containers.ensure_relay()
        self.a.containers.ensure_relay()
        self.assertEqual(len(self.runs('relay')), 1, 'same credential: the running relay is kept')
        with open(self.a.CONF['claude']['credential_file'], 'w') as f:
            f.write('RENEWED-' + TOKEN)
        self.a.containers.ensure_relay()
        self.assertEqual(len(self.runs('relay')), 2, 'renewed credential: the relay is replaced')
        self.assertEqual(self.runs('relay')[1].env['R2_RELAY_CREDENTIAL'], 'RENEWED-' + TOKEN)
        self.assertIn(['docker', 'rm', '-f', 'r2-relay'], [c.cmd for c in self.calls])

    def test_a_relay_that_is_not_on_its_network_is_made_again(self):
        self.a.containers.ensure_relay()
        name, before = self.a.containers.RELAY, len(self.calls)
        self.relays[name] = self.relays[name].replace(' r2int', '')
        self.a.containers.ensure_relay()
        self.assertTrue([c for c in self.calls[before:] if c.cmd[1:3] == ['network', 'connect']])
        real, self.relays[name] = self.a.containers.docker, ''

        def docker(*x, **k):
            return subprocess.CompletedProcess(x, 1, '', 'x') if x[:2] == ('network', 'connect') else real(*x, **k)
        with mock.patch.object(self.a.containers, 'docker', docker), self.assertRaises(self.a.Transient):
            self.a.containers.ensure_relay()

    def test_relay_label_does_not_reveal_the_credential(self):
        self.a.containers.ensure_relay()
        label = self.runs('relay')[0].option('--label', self.image)[0]
        self.assertRegex(label, r'^r2\.relay=[0-9a-f]{16}$')

    # ---- network

    def test_claude_containers_only_reach_a_relay(self):
        """The judge on the internal network of r2's Docker; a session through one socket, without any network."""
        self.play_thread()
        for c in self.runs('judge'):
            self.assertEqual(c.option('--network', self.image), ['r2int'])
        for c in self.runs('agent'):
            self.assertEqual(c.option('--network', self.image), ['none'])
            self.assertIn(f'{self.b.data}/bridge-offline/sockets:/bridge:ro', c.option('-v', self.image))
            self.assertIn('8080=/bridge/relay.sock', c.cmd)
            self.assertFalse([x for x in c.cmd if 'gateway' in x], 'the door of the web is in another zone')

    def test_no_session_nor_build_runs_under_the_user_that_holds_the_approvals(self):
        self.play_thread()
        for c in self.runs('agent') + self.runs('build') + self.runs('files'):
            self.assertEqual(c.zone, 'offline', c.cmd)
            self.assertEqual(c.cmd[c.cmd.index('--runtime') + 1], 'runsc', c.cmd)
        self.assertEqual({c.zone for c in self.runs('judge')}, {'front'})
        for c in self.runs('judge'):
            self.assertEqual(c.cmd[c.cmd.index('--tools') + 1], '')

    def test_no_folder_of_r2_is_mounted_in_the_zone(self):
        self.play_thread()
        for c in self.calls:
            if c.zone == 'offline':
                mounts = [x for x in c.cmd if x.startswith(self.b.data) and ':/' in x]
                self.assertEqual([m for m in mounts if not m.startswith(f'{self.b.data}/bridge-offline/')], [], c.cmd)

    def test_nothing_is_left_of_the_copies(self):
        self.play_thread()
        self.assertEqual(os.listdir(f'{self.b.tmp}/volumes'), [])

    def test_build_has_no_network(self):
        self.play_thread()
        for c in self.runs('build'):
            self.assertEqual(c.option('--network', self.image), ['none'])

    def test_no_zone_has_the_three_properties(self):
        for name, zone in self.a.containers.zones().items():
            self.assertLess(sum((zone.untrusted, zone.private, zone.way_out)), 3, name)
            self.assertEqual(zone.way_out, 'gateway.sock' in zone.sockets, name)
            self.assertEqual(zone.user, None if name == 'front' else f'r2-{name}')
        self.assertEqual([p.zone for p in self.a.POWERS.values()], ['offline', 'online'])

    def test_nothing_of_the_session_runs_when_the_code_acts_on_its_answer(self):
        self.play_thread()
        steps = ['ended' if c.cmd[1:2] == ['kill'] else 'built' for c in self.calls
                 if c.cmd[1] == 'kill' or 'tools/build.sh' in c.cmd]
        self.assertEqual(steps[:2], ['ended', 'built'])

    def test_no_session_or_build_sees_the_folder_behind_the_preview_address(self):
        self.play_thread()
        served = f'{self.b.data}/work'
        self.assertFalse([c for c in self.calls if any(x.startswith(served) for x in c.cmd)])
        self.assertTrue(os.path.isdir(f'{served}/site1/public/new'), 'r2 writes there what the build has left')

    def test_a_build_that_does_not_end_is_stopped_and_its_volume_removed(self):
        self.b.edit()
        self.never_ends('tools/build.sh')
        ok, why = self.a.build_preview('site1')
        self.assertFalse(ok)
        self.assertIn('did not end in time', why)
        cmds = [c.cmd for c in self.calls]
        build = next(i for i, c in enumerate(cmds) if 'tools/build.sh' in c)
        self.assertEqual(cmds[build][cmds[build].index('--name') + 1], 'r2-build-site1')
        self.assertEqual(cmds[build + 1], ['docker', 'rm', '-f', 'r2-build-site1'])
        self.assertEqual(cmds[-1], ['docker', 'volume', 'rm', '-f', 'r2-build-site1'])

    def assertStopped(self, word):
        """The container that has this word in its command was removed by its name, under the same Docker."""
        n, c = next((n, c) for n, c in enumerate(self.calls) if word in c.cmd)
        after = self.calls[n + 1]
        self.assertEqual((after.cmd, after.zone), (['docker', 'rm', '-f', *c.option('--name', self.image)], c.zone))

    def test_a_judge_that_does_not_answer_in_time_is_stopped_and_asked_again(self):
        self.never_ends('claude')
        with self.assertRaises(self.a.Transient):
            self.a.containers.short_call('context', '{}')
        self.assertStopped('claude')

    def test_files_of_a_volume_that_take_too_long_are_given_up_with_their_container(self):
        self.never_ends('true')
        with self.assertRaises(self.a.Transient):
            self.a.containers.in_volume(self.a.containers.zones()['offline'], self.image, 'r2-x', 'true')
        self.assertStopped('true')

    def test_a_copy_of_the_regenerated_files_that_does_not_end_is_told(self):
        self.a.CONF['sites']['site1']['generated_paths'] = ['site/data/videos.json']
        self.never_ends('site/data/videos.json')
        self.a.copy_generated('site1')
        self.assertStopped('site/data/videos.json')
        self.assertIn('regenerated files failed', self.b.out(ADMIN)[-1]['Subject'])

    def test_no_build_starts_in_a_volume_still_in_use(self):
        answer = self.answer
        self.answer = lambda cmd, kw: (1, '', 'in use') if cmd[1:3] == ['volume', 'rm'] else answer(cmd, kw)
        with self.assertRaises(self.a.Transient):
            self.a.build_preview('site1')
        self.assertEqual(self.runs('build'), [])

    def test_internal_network_is_created_without_internet_access(self):
        self.network_exists = False
        self.a.containers.ensure_relay()
        created = [c.cmd for c in self.calls if c.cmd[1:3] == ['network', 'create']]
        self.assertEqual(created, [['docker', 'network', 'create', '--internal', 'r2int']])
        self.assertIn(['docker', 'network', 'connect', 'r2int', 'r2-relay'], [c.cmd for c in self.calls])

    # ---- mounts

    def volumes(self, c):
        """{where: (volume, folder, read-only)} of the --mount options."""
        out = {}
        for m in c.option('--mount', self.image):
            f = dict(x.partition('=')[::2] for x in m.split(','))
            out[f['dst']] = (f['src'], f['volume-subpath'], 'readonly' in f)
        return out

    def test_a_session_works_on_a_copy_and_keeps_its_own_session(self):
        self.play_thread()
        work = f'r2-{self.b.thread()["id"]}-work'
        for c in self.runs('agent'):
            self.assertEqual(self.volumes(c), {
                self.repo: (work, 'tree', False), f'{self.repo}/.git': (work, 'git', True),
                f'/claude/projects/{self.repo.replace("/", "-")}/memory': (work, 'memory', False),
                '/attachments': (work, 'attachments', True), '/r2': (work, 'view', True)})
            mounts = [split_mount(m) for m in c.option('-v', self.image)]
            self.assertEqual([(src, dst) for src, dst, mode in mounts if mode != 'ro'],
                             [(work.removesuffix('-work'), '/claude')])
            self.assertEqual({src for src, _, mode in mounts if mode == 'ro'}, {
                f'{self.repo}/bin', f'{self.b.data}/bridge-offline/sockets', f'{self.a.ROOT}/agent/bridge.py',
                f'{self.a.ROOT}/agent/session.py'})

    def test_a_build_sees_the_site_and_nothing_of_a_thread(self):
        self.play_thread()
        for c in self.runs('build'):
            self.assertEqual(self.volumes(c), {self.repo: ('r2-build-site1', 'tree', False),
                                               f'{self.repo}/.git': ('r2-build-site1', 'git', True)})
            self.assertEqual(c.option('-v', self.image), [f'{self.repo}/bin:{self.repo}/bin:ro'])

    def test_preview_build_command_and_tools_come_from_the_config(self):
        site = self.a.CONF['sites']['site1']
        site.update(build=['make', 'site'], preview_build_args=['BASE={preview}/x'], shared_paths=['vendor/tools/'])
        self.play_thread()
        build = self.runs('build_any')[0]
        self.assertEqual(build.cmd[build.cmd.index(self.image) + 1:],
                         ['make', 'site', 'BASE=https://preview.example.org/x'])
        for c in [build] + self.runs('agent'):
            mounts = c.option('-v', self.image)
            self.assertIn(f'{self.repo}/vendor/tools:{self.repo}/vendor/tools:ro', mounts)
            self.assertFalse([m for m in mounts if '/bin:' in m], 'no tool directory is assumed')
        self.assertIn('make site BASE=https://preview.example.org/x', ' '.join(self.runs('agent')[0].cmd),
                      'Claude is told the real build command')

    def test_judge_has_no_file_no_tool_no_session(self):
        self.play_thread()
        front, judge = self.runs('judge')
        self.assertIn('Who you are', ' '.join(front.cmd))
        self.assertNotIn('Who you are', ' '.join(judge.cmd), 'the judge is not the one who converses')
        for call in (front, judge):
            self.assertEqual(call.option('-v', self.image), [])
            after_image = call.cmd[call.cmd.index(self.image):]
            self.assertEqual(after_image[after_image.index('--tools') + 1], '')
            self.assertIn('--no-session-persistence', after_image)
            self.assertNotIn('--resume', after_image)

    def test_extra_repositories_are_mounted_read_only(self):
        self.a.CONF['sites']['site1']['read_only_mounts'] = ['/somewhere/other-site']
        self.play_thread()
        for c in self.runs('agent') + self.runs('build'):
            self.assertIn('/somewhere/other-site:/somewhere/other-site:ro', c.option('-v', self.image))

    def test_regenerated_files_are_copied_from_a_read_only_production_without_network(self):
        self.a.CONF['sites']['site1']['generated_paths'] = ['site/data/videos.json']
        self.a.copy_generated('site1')
        copy, = self.runs('work')
        self.assertEqual(copy.option('--network', self.image), ['none'])
        self.assertEqual(copy.option('-v', self.image), [f'{self.repo}:/src:ro', f'{self.b.data}/clones/site1:/dst'])


if __name__ == '__main__':
    unittest.main()
