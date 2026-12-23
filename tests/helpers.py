"""Shared helpers for the test suite. Nothing here touches the real server: every path lives in a temp dir.

The tests run without Docker, network, mailbox or Claude:

    python3 -m unittest discover -s tests
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# git must behave the same on a developer machine, on the server and in CI.
os.environ.update(GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1')

sys.path.insert(0, os.path.join(REPO, 'bench'))
import scenarios  # noqa: E402, F401  (the dry-run harness of the agent: fake site, fake mails)

GIT_ID = ('-c', 'user.name=t', '-c', 'user.email=t@example.org')


sh = scenarios.sh


def serve(test, handler):
    """A local HTTP server for the test, stopped and closed at its end (polled often, so that stopping is quick)."""
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server


def load(path):
    """The module of the repository at this path, which is a script and in no package."""
    spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3], f'{REPO}/{path}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, content=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(content)


def load_promote(config_path, tmp, data=None):
    """Import promote/r2promote.py against a test config, with every path under `tmp` (data dir, log, lock).

    Every command it would run on the host or in a container is recorded instead of run (mod.calls); git runs for
    real. A recorded build calls mod.build with the folder it is given for its pages. The online page check is
    recorded too."""
    data = data or f'{tmp}/data'
    env = {'R2_ROOT': REPO, 'R2_DATA': data, 'R2_CONFIG': config_path, 'R2_PROMOTE_STATE': f'{tmp}/state',
           'R2_PROMOTE_CACHE': f'{tmp}/kept'}
    spec = importlib.util.spec_from_file_location(f'r2promote_test_{os.path.basename(tmp)}',
                                                  f'{REPO}/promote/r2promote.py')
    mod = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, env):
        spec.loader.exec_module(mod)
    for d in (mod.QOUT, mod.QDONE, mod.STATE):
        os.makedirs(d, exist_ok=True)
    os.chmod(mod.QDONE, 0o750)                  # as installed, whatever the umask
    write(f'{data}/log/alive')
    mod.calls = {'docker': [], 'removed': [], 'host': [], 'pages': []}
    mod.build_ok = True
    mod.build = lambda out: write(f'{out}/index.html', 'built')
    real_run = mod.run

    def run(cmd, timeout=1800, **kw):
        if cmd[0] == 'git':
            return real_run(cmd, timeout=timeout, **kw)
        if cmd[:3] == ['docker', 'rm', '-f']:
            mod.calls['removed'] += cmd[3:]
            return subprocess.CompletedProcess(cmd, 0, '', '')
        mod.calls['docker' if cmd[0] == 'docker' else 'host'].append((cmd, kw.get('cwd')))
        if cmd[:2] == ['docker', 'run']:
            mod.build(next(o for o in cmd if o.startswith('R2_OUTPUT=')).split('=', 1)[1])
        return subprocess.CompletedProcess(cmd, 0 if mod.build_ok or cmd[0] != 'docker' else 1, 'build output', '')

    mod.real_run, mod.run = real_run, run
    mod.real_page_ok = mod.page_ok
    mod.page_ok = lambda url: mod.calls['pages'].append(url) or True
    mod.print = lambda *a, **k: None
    for path in [mod.QOUT, mod.QDONE, mod.LOG, mod.LOCK, mod.KEPT] + [s['repo'] for s in mod.CONF['sites'].values()]:
        assert os.path.realpath(path).startswith(os.path.realpath(tempfile.gettempdir()) + os.sep), path
    return mod


# Settings of a site that r2-promote and the agent both refuse, each with a word of the error the agent gives.
BAD_SITE_PATHS = [
    ({'host_executed': ['./deploy/']}, 'host_executed'),
    ({'host_executed': ['/etc/cron.d/']}, 'host_executed'),
    ({'host_executed': ['../other/tool.py']}, 'host_executed'),
    ({'host_executed': ['./']}, 'host_executed'),
    ({'host_executed': ['tools/../deploy/']}, 'host_executed'),
    ({'shared_paths': ['/usr/bin/']}, 'shared_paths'),
    ({'build_scratch': ['../cache/']}, 'build_scratch'),
    ({'build_lock': '/run/lock'}, 'build_lock'),
    ({'output_dir': '.'}, 'output_dir'),
    # in an entry of the root that the host runs
    ({'host_executed': ['tools/ping.py'], 'build_scratch': ['tools/cache/']}, 'the host runs'),
    ({'build_scratch': ['.git/cache/']}, 'the host runs'),
    ({'host_executed': ['deploy/'], 'output_dir': 'deploy/public'}, 'the host runs'),
    # one inside another: a build would prepare, in what it keeps, the place of the next mount
    ({'build_scratch': ['a/', 'a/b/']}, 'kept apart'),
    ({'build_scratch': ['public/cache/']}, 'kept apart'),
    ({'build_scratch': ['cache/'], 'build_lock': 'cache/lock'}, 'kept apart'),
    ({'build_lock': 'public/.lock'}, 'kept apart'),
    ({'build_scratch': ['.public-new/cache/']}, 'kept apart'),       # the folder that a build fills
]
