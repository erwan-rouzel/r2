#!/usr/bin/python3 -I
"""r2-promote: publishes the changes approved by e-mail (design: ARCHITECTURE.md).

Runs as r1 (the owner of the sites), started by a systemd timer. Reads the requests that r2 drops in
/srv/r2/queue/out (a git bundle + a JSON file) and answers in /srv/r2/queue/done.
Security principle: nothing that r2 wrote is ever run on the host. No git command is run inside r2's repository
(the bundle is a plain file); the build runs in a container without network, where the repository is read-only; only
the files listed in host_executed run on the host, and neither r2 nor a build can change them. The folder that holds
the queue belongs to r2: what is found there is taken for what it is, not for its name (docs/adr/0031).
"""
import contextlib
import datetime
import fcntl
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request

import yaml

ROOT = os.environ.get('R2_ROOT', '/opt/r2')
DATA = os.environ.get('R2_DATA', '/srv/r2')
STATE = os.environ.get('R2_PROMOTE_STATE', os.path.expanduser('~/.local/state'))     # log and lock of the site owner
QOUT = f'{DATA}/queue/out'
QDONE = f'{DATA}/queue/done'
LOG = f'{STATE}/r2-promote.log'
LOCK = f'{STATE}/r2-promote.lock'
LOCK_WAIT = 900                                 # seconds, for the lock of a site (build_lock)
SILENCE = 3600                                  # seconds without a sign of life of the agent before the admin is told
MAX_REQUEST, MAX_BUNDLE = 1 << 20, 1 << 30      # bytes
# Read by git, or by an AI coding session of the owner, in whatever folder they are: code, even among the content (the
# same list is in r2agent.py; docs/adr/0033).
CODE_NAMES = {'claude.md', 'claude.local.md', 'agents.md', '.claude', '.mcp.json',
              '.gitattributes', '.gitignore', '.gitmodules'}
KEPT = os.environ.get('R2_PROMOTE_CACHE', os.path.expanduser('~/.cache/r2-promote'))   # build_scratch, by site


def top(path):
    """First name of a path of the repository, as the config gives it (deploy/, tools/indexnow.py)."""
    return os.path.normpath(path).split(os.sep)[0]


def output_paths(s):
    """The folder that the web server serves, and next to it the one a build fills and the one it replaces."""
    folder, name = os.path.split(s.get('output_dir', 'public').rstrip('/'))
    return [os.path.join(folder, n) for n in (name, f'.{name}-new', f'.{name}-old')]


def path_errors(name, s):
    """What is wrong with the paths of a site (the same rules are in r2agent.py, which the owner does not run). A
    path is given in its plain form, as the checks on a commit compare it (deploy/, not ./deploy/), and inside the
    repository. What a build writes is in no entry of the repository's root that the host runs, and no such path is
    inside another: a build would otherwise prepare, in what it keeps, the place of the next mount."""
    plain = lambda p: p.rstrip('/') == os.path.normpath(p) and top(p) not in ('', '.', '..')        # noqa: E731
    within = lambda p, q: (p.rstrip('/') + '/').startswith(q.rstrip('/') + '/')                     # noqa: E731
    host = [(k, p) for k in ('host_executed', 'shared_paths') for p in s.get(k, [])]
    writes = [*(('output_dir', p) for p in output_paths(s)),
              *(('build_scratch', p) for p in s.get('build_scratch', [])),
              *([('build_lock', s['build_lock'])] if s.get('build_lock') else [])]
    errors = [f'sites.{name}.{k}: {p}: a path inside the repository, in its plain form (deploy/, not ./deploy/)'
              for k, p in host + writes if not plain(p)]
    if errors:
        return errors
    tops = {'.git', *(top(p) for _, p in host)}
    return [f'sites.{name}.{k}: {p}: a build writes it, in an entry of the root that the host runs'
            for k, p in writes if top(p) in tops] \
        + [f'sites.{name}.{k}: {p}: inside {q}, or the reverse: what a build writes is kept apart'
           for n, (k, p) in enumerate(writes) for _, q in writes[n + 1:] if within(p, q) or within(q, p)]


with open(os.environ.get('R2_CONFIG', f'{ROOT}/config/r2.yaml')) as f:
    CONF = yaml.safe_load(f)
IMAGE = CONF['claude']['image']
_missing = [f'sites.{n}.{k}' for n, s in CONF['sites'].items() for k in ('repo', 'production', 'build') if not s.get(k)]
if _missing:
    sys.exit('r2-promote: invalid config, missing: ' + ', '.join(_missing))
_paths = [e for n, s in CONF['sites'].items() for e in path_errors(n, s)]
if _paths:
    sys.exit('r2-promote: invalid config: ' + ', '.join(_paths))


def log(*a):
    line = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S ') + ' '.join(str(x) for x in a)
    print(line, flush=True)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, 'a') as f:
        f.write(line + '\n')


def run(cmd, timeout=1800, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def git(repo, *args):
    r = run(['git', '-C', repo, *args], timeout=600)
    if r.returncode:
        raise RuntimeError(f'git {" ".join(args)}: {r.stderr.strip()[-500:]}')
    return r.stdout


def paths_z(out):
    """File names of a git output made with -z: exact names, never quoted (git quotes non-ASCII names otherwise,
    and a quoted name would slip past every check made on its prefix)."""
    return [p for p in out.split('\0') if p]


def status_paths(out):
    """Paths of `git status --porcelain -z`, both names of a rename included."""
    fields, paths = out.split('\0'), []
    while fields:
        entry = fields.pop(0)
        if len(entry) > 3:
            paths.append(entry[3:])
            if entry[0] in 'RC' and fields:
                paths.append(fields.pop(0))
    return paths


def symlinks(out):
    """Paths that are a symbolic link on either side, from `git diff --raw -z --no-renames`."""
    fields = out.split('\0')
    return [path for meta, path in zip(fields[::2], fields[1::2]) if '120000' in meta.lstrip(':').split()[:2]]


def write_json(path, data, dir_fd=None):
    """Whole or not at all, even if the server stops. The file is a new one: a link left there is not followed."""
    tmp = path + '.tmp'
    with contextlib.suppress(FileNotFoundError):
        os.unlink(tmp, dir_fd=dir_fd)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd), 'w') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)


def open_results():
    """The folder of the results, held open for the whole run. r2 owns the folder above and can put another one, or a
    link, under this name: only a folder of this user, that nobody else can write, is used (docs/adr/0031)."""
    fd = os.open(QDONE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    st = os.fstat(fd)
    if st.st_uid != os.getuid() or st.st_mode & 0o022:
        os.close(fd)
        raise PermissionError(f'{QDONE} is not a folder that only {os.getuid()} can write')
    return fd


def write_result(done, name, data, suffix=''):
    write_json(f'{name}{suffix}.json', data, dir_fd=done)


@contextlib.contextmanager
def from_r2(path, most):
    """A file that r2 dropped, opened for reading: a plain file (not a link, nor a pipe that would never end), of a
    bounded size."""
    with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > most:
            raise ValueError(f'{os.path.basename(path)}: not a plain file of at most {most} bytes')
        yield f


def fetch_bundle(repo, name):
    """Brings the commits of a request into the production repository, through a copy that r2 cannot change between two
    readings. Returns the commit it holds."""
    copy = f'{STATE}/r2-promote.bundle'
    try:
        with from_r2(f'{QOUT}/{name}.bundle', MAX_BUNDLE) as src, open(copy, 'wb') as dst:
            left = MAX_BUNDLE
            while left and (block := src.read(min(left, 1 << 20))):
                dst.write(block)
                left -= len(block)
        git(repo, 'bundle', 'verify', '-q', copy)
        git(repo, 'fetch', '-q', copy, 'HEAD')
        return git(repo, 'rev-parse', 'FETCH_HEAD').strip()
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(copy)


def pending_path(site):
    return f'{STATE}/r2-promote.pending-{site}.json'


def pending(site):
    """The publication of this site that was begun and has no result yet, or {} (docs/adr/0032)."""
    try:
        with open(pending_path(site)) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def pages_online(site):
    """Notes that the pages of a publication in progress are served: from there on, it is not taken back."""
    begun = pending(site)
    if begun and not begun['online']:
        write_json(pending_path(site), {**begun, 'online': True})


def close_pending(site, name):
    if pending(site).get('name') == name:
        os.unlink(pending_path(site))


def few(names):
    return ', '.join(names[:10]) + (f' and {len(names) - 10} more' if len(names) > 10 else '')


def stop_build(site):
    """Removes the container of a build of this site, if there is one. Returns a warning, or None once it is gone."""
    return attempt(f'stop of the build of {site}', ['docker', 'rm', '-f', f'r2-promote-{site}'], timeout=120)


def docker_build(site, mounts, env):
    """Build command of the site (config: build), in a container without network (r1's rootless Docker), which sees
    of the host what `mounts` gives it. A build that does not end is stopped: nothing writes after this returns."""
    s = CONF['sites'][site]
    repo, name = s['repo'], f'r2-promote-{site}'
    args = ['docker', 'run', '--rm', '--name', name, '--network', 'none', '--cap-drop', 'ALL',
            '--security-opt', 'no-new-privileges', '--pids-limit', '2048', '-w', repo]
    memory = CONF.get('limits', {}).get('container_memory')
    if memory:
        args += ['--memory', str(memory)]
    for m in mounts + [f'{m}:{m}:ro' for m in s.get('read_only_mounts', [])]:
        args += ['-v', m]
    for k, v in {**s.get('build_env', {}), **env}.items():
        args += ['-e', f'{k}={v}']
    try:
        r = run(args + [IMAGE, *s['build']], timeout=1800, errors='replace')     # its output is not always UTF-8
    except subprocess.TimeoutExpired:           # the client was stopped, not the container
        if stop_build(site):
            raise RuntimeError(f'the build of {site} did not end in time and its container {name} could not be stopped')
        return False, 'the build did not end in time: stopped'
    return r.returncode == 0, (r.stdout + r.stderr)[-3000:]


class Refused(Exception):
    """A build that is not run, or whose pages are not put online. The site is as it was."""


def settle(folder):
    """Gives a folder that a build filled the rights of plain pages (folders and files that their owner writes and
    all read, nothing more), whatever the build gave them. Returns what it holds that is neither a file nor a folder
    (a link, a pipe…) or that cannot be reached. Goes down by open folders, not by names: a tree deeper than a path
    can be long is walked too."""
    odd = []
    os.chmod(folder, 0o755)
    for root, dirs, files, here in os.fwalk(folder, onerror=lambda e: odd.append(e.filename)):
        for name in dirs + files:
            try:
                kind = stat.S_IFMT(os.stat(name, dir_fd=here, follow_symlinks=False).st_mode)
                if kind in (stat.S_IFDIR, stat.S_IFREG):            # not a link: chmod would follow it
                    os.chmod(name, 0o755 if kind == stat.S_IFDIR else 0o644, dir_fd=here)
                    continue
            except OSError:
                pass
            odd.append(os.path.join(root, name))
    return sorted(os.path.relpath(p, folder) for p in odd)


def clear(folder):
    """Removes a folder that a build filled, whatever the rights it gave to the folders in it."""
    if os.path.lexists(folder):
        settle(folder)
        shutil.rmtree(folder)


def ignored(repo, path):
    return run(['git', '-C', repo, 'check-ignore', '-q', path]).returncode == 0


def kept_mounts(site):
    """Mounts of what a build keeps from one run to the next (config: build_scratch): each path is held outside the
    repository, and mounted writable at its place in it. A folder (cache/) is made if it is missing. A file
    (data/made.json) must be in the repository, ignored by git: the build finds there the copy that is kept, which
    starts as the one of the repository."""
    repo, mounts = CONF['sites'][site]['repo'], []
    home = os.path.realpath(f'{KEPT}/{site}')
    for path in CONF['sites'][site].get('build_scratch', []):
        folder, rel = path.endswith('/'), path.rstrip('/')
        kept, point = f'{home}/{rel}', f'{repo}/{rel}'
        if os.path.lexists(point) and (os.path.islink(point) or os.path.isdir(point) != folder):
            raise Refused(f'build_scratch: {path} is not a {"folder" if folder else "file"} of the repository '
                          '(a folder is named with a final "/")')
        os.makedirs(kept if folder else os.path.dirname(kept), exist_ok=True)
        if folder:
            os.makedirs(point, exist_ok=True)                   # git does not see an empty folder
        elif not os.path.isfile(point) or not ignored(repo, rel):
            raise Refused(f'build_scratch: {path} must be a file of the repository that git ignores')
        elif not os.path.lexists(kept):
            shutil.copyfile(point, kept)
        if os.path.realpath(kept) != kept or os.path.isdir(kept) != folder:
            raise Refused(f'build_scratch: what is kept for {path} is not where or what it should be: {kept}')
        mounts.append(f'{kept}:{point}')
    return mounts


@contextlib.contextmanager
def site_lock(site):
    """Holds the lock that a build of the site run by hand takes (config: build_lock), if the site has one. Waits for
    such a build as long as it waits itself, not for ever: every publication is behind this one."""
    s = CONF['sites'][site]
    if not s.get('build_lock'):
        yield
        return
    if not ignored(s['repo'], s['build_lock']):
        raise Refused(f"build_lock: {s['build_lock']} must be ignored by git")
    with open(f"{s['repo']}/{s['build_lock']}", 'a') as lock:
        until = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > until:
                    raise Refused('another build of the site holds its lock') from None
                time.sleep(1)
        yield


def sealed_build(site):
    """A build that cannot write the repository (docs/adr/0026, 0027). It writes its pages in an empty folder, named by
    R2_OUTPUT, and what it keeps between builds outside the repository (kept_mounts). The pages are served only once
    the build has succeeded and they are plain files: a symbolic link would make the web server serve a file of the
    host. Returns whether it succeeded, and its output."""
    repo, paths = CONF['sites'][site]['repo'], output_paths(CONF['sites'][site])
    live, new, old = (f'{repo}/{p}' for p in paths)
    try:
        for path in paths[1:]:                  # left by a build that was killed, it would show as uncommitted work
            if not ignored(repo, path + '/'):
                raise Refused(f'output_dir: {path}/ must be ignored by git')
        with site_lock(site):
            mounts = [f'{repo}:{repo}:ro', f'{new}:{new}', *kept_mounts(site)]
            stop_build(site)                    # left by a run that was killed: it would still write there
            if os.path.lexists(old) and not os.path.lexists(live):     # stopped between the two renamings below
                os.rename(old, live)
            clear(new)
            os.mkdir(new)
            try:
                ok, out = docker_build(site, mounts, {'R2_OUTPUT': new})
                if not ok:
                    return False, out
                odd = settle(new)
                if odd:
                    raise Refused(f'{out}\nthe build left what is not a plain file: {few(odd)}')
                if not os.listdir(new):
                    raise Refused(f'{out}\nthe build wrote nothing in the folder named by R2_OUTPUT')
                clear(old)
                if os.path.lexists(live):
                    os.rename(live, old)
                try:
                    os.rename(new, live)
                except OSError:                 # the former pages go back online
                    if os.path.lexists(old):
                        os.rename(old, live)
                    raise
                pages_online(site)
                try:
                    clear(old)
                except OSError as e:            # the new pages are online: not a failed build
                    log('former pages not removed', site, e)
                return True, out
            finally:
                clear(new)
    except Refused as e:
        return False, f'{e}: refused (live site unchanged)'


def covered(path, prefixes):
    return any(path == p or path.startswith(p.rstrip('/') + '/') for p in prefixes)


def is_code(path):
    """Outside the content, or a name that a tool obeys wherever it finds it (CODE_NAMES)."""
    return not covered(path, CONF['content_paths']) or any(n.casefold() in CODE_NAMES for n in path.split('/'))


def loads_only_what_is_protected(cmd, named, program, protected):
    """An interpreter also loads the modules it finds beside a program, which r2 could add (docs/adr/0029): the whole
    folder of the program is protected, or Python is told not to look there (-I)."""
    folder = os.path.dirname(program)
    return bool(folder) and covered(folder + '/', protected) \
        or os.path.basename(cmd[0]).startswith('python') and '-I' in cmd[1:cmd.index(named)]


def attempt(what, cmd, **kw):
    """Runs a command that must stop nothing: whatever goes wrong is told. Returns a warning, or
    None if it succeeded."""
    try:
        r = run(cmd, errors='replace', **kw)
    except Exception as e:
        log(what, cmd[:3], type(e).__name__, e)
        return f'{what} could not be run to its end: {type(e).__name__}: {e}'
    said = (r.stdout + r.stderr).strip()[-300:]
    log(what, cmd[:3], r.returncode, said)
    return f'{what} failed (code {r.returncode}): {said}' if r.returncode else None


def host_step(site, cmd):
    """Runs a step on the host, inside the repository, for what needs the network. The program that is run, i.e. the
    first file of the repository that the command names, must be protected (host_executed), and so must what it loads:
    r2 cannot change it, nor can a build, since path_errors keeps what it writes apart.
    This is asked of the file that is run once links are followed. Otherwise the command is not run. The arguments
    that follow are data for that program (built folder, state file). Returns a warning, or None."""
    s = CONF['sites'][site]
    repo = os.path.realpath(s['repo'])
    inside = [a for a in cmd if os.path.isabs(a) and os.path.realpath(a).startswith(repo + os.sep)]
    named = next((a for a in cmd if os.path.isfile(os.path.join(repo, a))), None)
    program = named and os.path.relpath(os.path.realpath(os.path.join(repo, named)), repo)
    protected = s.get('host_executed', [])
    if inside or not program or not covered(program, protected) \
            or not loads_only_what_is_protected(cmd, named, program, protected):
        log('post_publish refused', site, cmd, ': the program run must be a file of the repository, named by a '
            'relative path and protected by host_executed, with its whole folder unless it is run by python3 -I')
        return f'post_publish of {site} refused, not run (see host_executed): {" ".join(cmd)}'
    return attempt(f'post_publish of {site}', cmd, timeout=300, cwd=repo)


def host_steps(site):
    """The steps after a successful build (config: post_publish). The pages are online by now: a step that is refused,
    or fails, makes neither the build fail nor the next steps be skipped. Returns the warnings."""
    notes = []
    for cmd in CONF['sites'][site].get('post_publish') or []:
        try:
            notes.append(host_step(site, cmd))
        except Exception as e:                  # a command that is not one: a number, a name that is not a text
            log('post_publish', site, cmd, type(e).__name__, e)
            notes.append(f'post_publish of {site}: {cmd} is not a command: {type(e).__name__}: {e}')
    return [n for n in notes if n]


def build_one(site):
    """One production build: the build command in a container without network, then the host steps (post_publish).
    Returns whether it succeeded, its output, and the warnings."""
    ok, out = sealed_build(site)
    return ok, out, host_steps(site) if ok else []


def build_site(site):
    """Production build of a site, then of the sites that depend on it. Used for publication and for the nightly
    builds (cron). Once the pages of the site are online, what goes wrong is a warning, not a failure."""
    ok, out, warnings = build_one(site)
    if not ok:
        return False, out, []
    for other in CONF['sites'][site].get('rebuild_after', []):      # sites (names from the config) built from this one
        try:
            ok2, out2, notes = build_one(other)
        except Exception as e:
            ok2, out2, notes = False, f'{type(e).__name__}: {e}', []
        warnings += notes
        if not ok2:
            warnings.append(f'rebuild of {other} failed:\n{out2}')
    return True, out, warnings


def dirty(site):
    """Uncommitted changes in the production repository, apart from the files regenerated by the nightly scripts."""
    s = CONF['sites'][site]
    gen = s.get('generated_paths', [])
    paths = status_paths(git(s['repo'], 'status', '--porcelain', '-z', '--untracked-files=all'))
    return [p for p in paths if not covered(p, gen)]


def page_ok(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'r2-promote'}), timeout=30) as r:
            return r.status == 200
    except Exception:
        return False


def promote(name, req):
    site = req.get('site')
    if site not in CONF['sites'] or not re.fullmatch(r'[0-9a-f]{40}', req.get('base', '')) \
            or not re.fullmatch(r'[0-9a-f]{40}', req.get('head', '')):
        return {'ok': False, 'error': 'invalid request'}
    s = CONF['sites'][site]
    repo, base, head = s['repo'], req['base'], req['head']

    if dirty(site):
        return {'wait': 'uncommitted work in the production repository (interactive session in progress?)'}
    current = git(repo, 'rev-parse', 'HEAD').strip()
    ours = {'name': name, 'base': base, 'head': head}
    resumed = current == head and ours.items() <= pending(site).items()
    if resumed:                                 # stopped after the merge, before its result (docs/adr/0032)
        log('resumed', name)
    elif current != base:
        ancestor = run(['git', '-C', repo, 'merge-base', '--is-ancestor', base, current]).returncode == 0
        return {'ok': False, 'error': f'production has changed since the request was prepared ({base[:8]} → '
                f'{current[:8]})' + ('' if ancestor else ' and does not descend from the base')
                + ': it must be redone from production.'}

    fetched = fetch_bundle(repo, name)
    if fetched != head:
        return {'ok': False, 'error': f'the bundle does not contain the announced commit ({fetched[:8]} ≠ {head[:8]})'}
    # --no-renames: a renamed file counts under both names (moving a reserved file away is a change to it).
    files = paths_z(git(repo, 'diff', '--name-only', '-z', '--no-renames', base, head))
    links = symlinks(git(repo, 'diff', '--raw', '-z', '--no-renames', base, head))
    if links:   # a symbolic link in the published folder would make the web server serve a file from the host
        return {'ok': False, 'error': 'symbolic links refused: ' + ', '.join(links)}
    reserved = [f for f in files if covered(f, s.get('host_executed', []))]
    if reserved:
        return {'ok': False, 'error': 'reserved files changed, refused: ' + ', '.join(reserved)}
    code = [f for f in files if is_code(f)]
    if code:
        log('code touched', name, 'approved by', req.get('approved_by'), ':', ', '.join(code))
        if req.get('approved_by') != 'admin':
            return {'ok': False, 'error': "code changed without the admin's approval, refused: " + ', '.join(code)}
    regen = [f for f in files if covered(f, s.get('generated_paths', []))]
    if regen:
        return {'ok': False, 'error': 'files regenerated every night changed, refused: ' + ', '.join(regen)}

    if not resumed:
        write_json(pending_path(site), {**ours, 'online': False})
        git(repo, 'merge', '-q', '--ff-only', head)
    try:
        ok, out, warnings = build_site(site)
    except Exception as e:                      # whatever a build did: production does not stay ahead of its pages
        ok, out = False, f'{type(e).__name__}: {e}'
        log('build raised', name, out)
    if not ok and pending(site)['online']:      # by this run or by one that was interrupted: the commit stays
        warnings = [f'the pages are online, but the build then failed:\n{out}']
    elif not ok:
        git(repo, 'reset', '-q', '--keep', base)
        return {'ok': False, 'error': f'production build failed, back to {base[:8]} (live site '
                                      f'unchanged):\n{out}'}
    bad = [p for p in (req.get('pages') or ['/'])
           if not page_ok(s['production'] + (p if p.startswith('/') else '/' + p))]
    if bad:
        warnings.append('pages that do not return 200: ' + ', '.join(bad))
    failure = attempt('git push', ['git', '-C', repo, 'push', '-q', 'origin', s.get('branch', 'main')], timeout=300)
    if failure:
        warnings.append(failure)
    return {'ok': True, 'commit': head, 'files': files, 'code_files': code, 'pushed': not failure,
            'warnings': warnings}


def nightly(site):
    """Nightly build (cron): the same as for a publication, never on the host."""
    if site not in CONF['sites']:
        sys.exit(f'unknown site: {site}')
    os.makedirs(STATE, exist_ok=True)
    lock = open(LOCK, 'w')
    fcntl.flock(lock, fcntl.LOCK_EX)          # waits for a publication in progress
    ok, out, warnings = build_site(site)
    log('nightly build', site, 'OK' if ok else 'FAILED', *warnings)
    print(out)
    return 0 if ok and not warnings else 1


def tell_admin(key, subject, text):
    """A mail to the admin through r2's mailbox (docs/adr/0025): once a day for a key, tried again after an hour if it
    did not leave."""
    path = f'{STATE}/r2-promote.told-{key}.json'
    with contextlib.suppress(FileNotFoundError, ValueError), open(path) as f:
        if time.time() < json.load(f):
            return
    failure = attempt(f'notice {key}', ['sudo', '-n', '-u', 'r2', 'python3', '-I', f'{ROOT}/agent/notify.py', subject],
                      input=text, timeout=180)
    write_json(path, time.time() + (3600 if failure else 86400))


def watch_agent():
    """The agent tells the admin of what fails, but not that it hangs: this other process does (docs/adr/0034). The time
    since the server started bounds the silence: the agent cannot have spoken while it was off."""
    try:
        since = time.time() - os.lstat(f'{DATA}/log/alive').st_mtime
        what = f'The agent gave its last sign of life {int(since // 60)} minutes ago.'
    except FileNotFoundError:
        since, what = float('inf'), 'The agent has never given a sign of life.'
    if min(since, time.monotonic()) > SILENCE:
        tell_admin('silent', 'the agent is silent', f'{what} No mail is handled in the meantime.\n\n'
                   'As r2: systemctl --user status r2-agent.service r2-agent.timer; log: /srv/r2/log/r2.log')


def main():
    if sys.argv[1:2] == ['build'] and len(sys.argv) == 3:
        return nightly(sys.argv[2])
    os.makedirs(STATE, exist_ok=True)
    lock = open(LOCK, 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    watch_agent()
    try:
        done = open_results()
    except OSError as e:
        log('results folder refused', type(e).__name__, e)
        tell_admin('queue', 'nothing can be published', f'The folder of the results is not what it should be: {e}')
        return 1
    try:
        take_requests(done)
    finally:
        os.close(done)
    return 0


def take_requests(done):
    answered = set(os.listdir(done))
    for fn in sorted(os.listdir(QOUT)):
        m = re.fullmatch(r'([0-9]{8}-[0-9]{6}-[0-9a-f]{6}(?:-[0-9]+)?__[A-Za-z0-9._-]+)\.json', fn)
        if not m or fn in answered:
            continue
        name = m.group(1)
        try:
            with from_r2(f'{QOUT}/{fn}', MAX_REQUEST) as f:
                req = json.load(f)
            log('request', name, req.get('summary'))
            res = promote(name, req)
        except Exception as e:
            res = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
        if 'wait' in res:
            log('waiting', name, res['wait'])
            write_result(done, name, {'reason': res['wait'], 'at': datetime.datetime.now().isoformat()}, '.wait')
            continue
        res['at'] = datetime.datetime.now().isoformat(timespec='seconds')
        log('result', name, 'OK' if res['ok'] else 'FAILED', res.get('error', ''), res.get('warnings', ''))
        write_result(done, name, res)
        for site in CONF['sites']:
            close_pending(site, name)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f'{name}.wait.json', dir_fd=done)


if __name__ == '__main__':
    sys.exit(main())
