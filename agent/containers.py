"""Containers: the zones, what confines what runs there, the services at their doors, files in and out.

It starts a container and gives back what came out: it knows neither the threads nor the powers.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import time
from collections import namedtuple

from base import (
    CONF, DATA, ROOT, AuthError, TimedOut, Transient, fingerprint, log, parse_json_block, run, secret)


def docker_env():
    env = dict(os.environ)
    env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    env['DOCKER_HOST'] = f'unix://{env["XDG_RUNTIME_DIR"]}/docker.sock'
    return env


def docker(*args, timeout=120, env=None, command=('docker',), **kw):
    """command: the Docker of another zone (Zone.docker); r2's own by default. No answer in time: TimedOut."""
    try:
        return run([*command, *args], timeout=timeout, env=env or docker_env(), **kw)
    except subprocess.TimeoutExpired as e:
        raise TimedOut(f'docker {args[0]}: no answer in time') from e


def run_container(*args, name=None, command=('docker',), **kw):
    """A short container, waited for and removed. Past its time, docker's client alone would be stopped: the container
    would go on, and keep the volume it holds. It is stopped by its name."""
    name = name or f'r2-run-{secrets.token_hex(8)}'
    try:
        return docker('run', '--rm', '--name', name, *args, command=command, **kw)
    except TimedOut:
        try:
            docker('rm', '-f', name, command=command)
        except TimedOut:
            log('container not stopped', name)
        raise


# Hardening of every container started by r2: no Linux capabilities, no privilege escalation, bounded number
# of processes. Memory is bounded if the config asks for it (limits.container_memory).
HARDENED = ['--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '2048']
# The small services and the watch runs: the same, plus read-only, little memory, nobody's user, and at most 30 MB of
# output each kept by Docker, which has no limit of its own.
SIDECAR = ['--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '256', '--memory', '256m',
           '--read-only', '--user', '65534:65534',
           '--log-driver', 'json-file', '--log-opt', 'max-size=10m', '--log-opt', 'max-file=3']
RELAY, RELAY_OFFLINE, NETWORK = 'r2-relay', 'r2-relay-offline', 'r2int'
PLACEHOLDER = 'held-by-the-relay'          # what the work container receives instead of the credential


def hardened():
    memory = CONF['limits'].get('container_memory')
    return HARDENED + (['--memory', str(memory)] if memory else [])


def claude_auth():
    """Authentication mode with Claude: 'subscription' (token from `claude setup-token`, personal use)
    or 'api_key' (API key)."""
    auth = CONF['claude'].get('auth', 'subscription')
    if auth not in ('subscription', 'api_key'):
        raise RuntimeError(f'config: unknown claude.auth ({auth})')
    return auth


def claude_env(relay):
    """Variables given to a work container to reach Claude: the address of the relay of its zone and a dummy credential.
    The real credential never enters a work container: only the relay holds it."""
    name = 'ANTHROPIC_API_KEY' if claude_auth() == 'api_key' else 'CLAUDE_CODE_OAUTH_TOKEN'
    return ['-e', f'ANTHROPIC_BASE_URL={relay}', '-e', f'{name}={PLACEHOLDER}']


def door(zone):
    """Where a zone reaches its services: a folder of sockets that only r2 and its user can enter (docs/adr/0019)."""
    return f'{DATA}/bridge-{zone}/sockets'


def ensure_service(kind, name, secrets, settings, network=None, at=None, keeps=None):
    """One of r2's small long-running services (kind: relay or gateway, code in agent/<kind>.py): started on the bridge
    network, and reached either on an internal network or on a Unix socket, at: (zone, name). keeps: a volume that
    outlives it, the only place where it can write. Hardened (SIDECAR), its secrets passed as environment variables by
    name so that they appear on no command line. Recreated when its options, image, secrets, settings or code
    change (fingerprint in the label r2.<kind>); once started, it is given a second to listen."""
    if network and docker('network', 'inspect', network).returncode:
        docker('network', 'create', '--internal', network)
    if at:
        settings = {**settings, 'R2_SOCKET': f'/sockets/{at[1]}'}
    if keeps:
        settings = {**settings, 'R2_STATE': '/state'}
    image = CONF['claude']['image']
    source = f'{ROOT}/agent/{kind}.py'
    made_of = [SIDECAR, image, secrets, settings, network, at, keeps, open(source).read()]
    mark = fingerprint(json.dumps(made_of, sort_keys=True))
    state = docker('inspect', '-f', '{{.State.Running}} {{index .Config.Labels "r2.' + kind + '"}}'
                   '{{range $n, $_ := .NetworkSettings.Networks}} {{$n}}{{end}}', name).stdout.split()
    if state[:2] == ['true', mark] and (not network or network in state[2:]):
        return
    docker('rm', '-f', name)
    if keeps:
        in_volume(zones()['front'], image, keeps, 'chown -R 65534:65534 /v')   # the user of SIDECAR
    env = docker_env()
    env.update(secrets)
    r = docker('run', '-d', '--name', name, '--restart', 'unless-stopped', '--network', 'bridge', *SIDECAR,
               '--label', f'r2.{kind}={mark}', *[x for k in secrets for x in ('-e', k)],
               *[x for k, v in settings.items() for x in ('-e', f'{k}={v}')],
               *(['-v', f'{door(at[0])}:/sockets'] if at else []),
               *(['-v', f'{keeps}:/state'] if keeps else []),
               '-v', f'{source}:/{kind}.py:ro', image, 'python3', '-I', f'/{kind}.py', env=env)
    if r.returncode:
        raise Transient(f'{kind}: {r.stderr.strip()}')
    if network and (r := docker('network', 'connect', network, name)).returncode:
        raise Transient(f'{kind}: {r.stderr.strip()}')         # not on its network: made again at the next run
    time.sleep(1)


def ensure_relay(name=None, server_tools='', at=None):
    """A relay to the Claude API: for r2's own short calls, on an internal network; for each zone, on its own socket.
    They let no server tool through (a web search would be a way out of a zone without network), but the online zone's,
    which lets Anthropic's web search through (server_tools)."""
    ensure_service('relay', name or RELAY, {'R2_RELAY_CREDENTIAL': secret(CONF['claude']['credential_file'])},
                   {'R2_RELAY_AUTH': claude_auth(), 'R2_RELAY_SERVER_TOOLS': server_tools},
                   network=None if at else NETWORK, at=at)


def claude_errors(text):
    if re.search(r'(?i)usage limit|rate.?limit|overloaded|\b429\b|\b529\b', text):
        raise Transient('Claude: quota or overload')
    if re.search(r'(?i)\b401\b|invalid (bearer|api key|x-api-key)|authentication_error|oauth token|/login', text):
        raise AuthError('Claude: authentication refused')


# Where a container runs, and what it may hold and reach. No zone has the three properties (docs/adr/0010): untrusted
# input, private data, a way out. The Docker (whose user), the network, the relay and the web tools go together: a
# power only names its zone. user: the Unix user it runs as (None: r2 itself, for calls without tools only); kernel:
# what runs its containers; options: what a session or a run gets to reach its services; before: runs the command in
# it; sockets: the services behind its door.
Zone = namedtuple('Zone', 'user docker kernel network relay options before sockets untrusted private way_out')
# What a power asks for a session: docker options (mounts, environment), options of Claude Code, time limit in seconds,
# instructions for this work (the launcher adds who r2 is), model (None: the one of the config).
Session = namedtuple('Session', 'image docker claude limit instructions model', defaults=[None])
PORTS = {'relay.sock': 8080, 'gateway.sock': 3128}        # in a container, the local ports to them (bridge.py)
GATEWAY_URL = f'http://127.0.0.1:{PORTS["gateway.sock"]}'


def own_zone(name, sockets, options=(), **properties):
    """A zone with its own Unix user, r2-<name> (docs/adr/0016, 0018): no network, gVisor's kernel instead of the
    server's, its services through their sockets. Its Docker is driven by a program installed by root, the only one r2
    may run as this user."""
    user = f'r2-{name}'
    return Zone(user, ('sudo', '-n', '-u', user, f'/usr/local/bin/{user}-docker'), ['--runtime', 'runsc'], 'none',
                f'http://127.0.0.1:{PORTS["relay.sock"]}',
                ['-v', f'{door(name)}:/bridge:ro', '-v', f'{ROOT}/agent/bridge.py:/bridge.py:ro', *options],
                ['python3', '-I', '/bridge.py', *[f'{PORTS[x]}=/bridge/{x}' for x in sockets], '--'], sockets,
                **properties)


def zones():
    return {
        'front': Zone(None, ('docker',), [], NETWORK, f'http://{RELAY}:8080', [], [], (),
                      untrusted=True, private=True, way_out=False),
        'offline': own_zone('offline', ('relay.sock',), untrusted=True, private=True, way_out=False),
        'online': own_zone('online', ('gateway.sock', 'relay.sock'), proxy_env(),
                           untrusted=True, private=False, way_out=True)}


def confinement(zone):
    """What holds every session of a zone. The probe starts its containers with the same (agent/probe.py)."""
    return ['--network', zone.network, *zone.kernel, *hardened(), *zone.options, *claude_env(zone.relay)]


def discard(command, *args):
    """Removes what a session or a build that has ended leaves in the zone of this Docker. Its result is known: a Docker
    that does not answer must not have it done again. What stays is removed by the next start, under the same name."""
    try:
        docker(*args, command=command)
    except TimedOut as e:
        log('left in its zone', args[-1], e)


def volume(st):
    """What a thread keeps in its zone from one session to the next: first of all, Claude's own session."""
    return f'r2-{st["id"]}'


ABSENT, TOO_MUCH = 91, 90             # exit codes of `take`: nothing there; more files than r2 takes


class TooMuch(Exception):
    pass


def in_volume(zone, image, name, script, data=None, to=None):
    """A short root command on the files of a volume, mounted at /v: they belong to the user of its sessions. Nothing is
    shared with r2: what goes in and out is the command's input (data) and output (to), both files open here."""
    r = run_container(*(['-i'] if data else []), *zone.kernel, '--network', 'none', '--user', '0:0',
                      '--cap-drop', 'ALL', '--cap-add', 'CHOWN', '--cap-add', 'DAC_OVERRIDE', '--cap-add', 'FOWNER',
                      '--security-opt', 'no-new-privileges', '-v', f'{name}:/v', image, 'sh', '-c', script,
                      command=zone.docker, stdin=data or subprocess.DEVNULL, stdout=to or subprocess.DEVNULL,
                      text=False, timeout=600)
    if r.returncode == TOO_MUCH:
        raise TooMuch
    if r.returncode == ABSENT:
        raise RuntimeError(f'files of the zone: {r.stderr.decode(errors="replace").strip()[-300:]}')
    if r.returncode:
        raise Transient(f'files of the zone: {r.stderr.decode(errors="replace").strip()[-300:]}')
    if to:
        to.seek(0)


def scratch():
    """A file without a name, for a stream."""
    return tempfile.TemporaryFile(dir=DATA)


def pack(parts):
    """A tar stream of these files and folders: [(name in the stream, path)]."""
    data = scratch()
    with tarfile.open(fileobj=data, mode='w') as tar:
        for name, path in parts:
            tar.add(path, arcname=name)
    data.seek(0)
    return data


def unpack(data, folder, top, skip=()):
    """Writes in a new folder what a stream from a zone holds under top (a path), except skip. Only plain files and
    folders are taken, with ordinary rights, and nothing named .git, nor any name that is not UTF-8: git's output could
    not be read any more. Returns the names refused. A stream cut short is not taken for a smaller one."""
    data.seek(0, os.SEEK_END)
    data.seek(max(0, data.tell() - 1024))
    if data.read() != bytes(1024):
        raise Transient('files of the zone: the stream is cut short')
    data.seek(0)
    refused = []
    shutil.rmtree(folder, ignore_errors=True)                 # left by a run stopped on its way
    os.makedirs(folder)
    with tarfile.open(fileobj=data, mode='r:') as tar:
        for member in tar:
            name = member.name.removeprefix(top).removeprefix('/')
            if not f'{member.name}/'.startswith(f'{top}/') or any(f'{name}/'.startswith(f'{x}/') for x in skip):
                continue
            if not (member.isreg() or member.isdir()) or re.search('[\ud800-\udfff]', name) \
                    or any(x.lower() in ('.git', '..', '.') for x in member.name.split('/')):
                refused.append(name)
            elif member.isdir():
                os.makedirs(f'{folder}/{name}', exist_ok=True)
            else:
                path = f'{folder}/{name}'
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'xb') as f:
                    shutil.copyfileobj(tar.extractfile(member), f)
                os.chmod(path, 0o755 if member.mode & 0o111 else 0o644)
                os.utime(path, (member.mtime, member.mtime))
    return refused


def model(own=None):
    """The model of a session or a short call (docs/adr/0035): its own setting, otherwise the one of the config. Without
    either, Claude Code chooses, by the plan and by its version."""
    name = own or CONF['claude'].get('model')
    return ['--model', name] if name else []


def short_call(context, schema):
    """Short call to Claude with no tool, file, session or memory at all: the front of r2 (route), judging consent."""
    prompt = f'{context}\n\nAnswer with a single JSON object, with no text around it:\n{schema}'
    r = run_container(*confinement(zones()['front']), '-w', '/tmp',
                      CONF['claude']['image'], 'claude', '-p', prompt, *model(), '--tools', '', '--max-turns', '1',
                      '--output-format', 'json', '--no-session-persistence', timeout=300, stdin=subprocess.DEVNULL)
    out = parse_json_block(r.stdout, 'type') or {}
    if r.returncode or out.get('is_error'):
        claude_errors(r.stdout + r.stderr)
        raise RuntimeError(f'short call: code {r.returncode} {r.stderr.strip()[-300:]}')
    return parse_json_block(out.get('result', '')) or {}


def part(name, folder, where, *options):
    """Mounts a folder of a volume."""
    return ['--mount', ','.join(['type=volume', f'src={name}', f'dst={where}', f'volume-subpath={folder}', *options])]


def proxy_env():
    """Everything goes out through the gateway; the relay and the gateway themselves are reached directly."""
    return ['-e', f'HTTPS_PROXY={GATEWAY_URL}', '-e', f'HTTP_PROXY={GATEWAY_URL}', '-e', f'https_proxy={GATEWAY_URL}',
            '-e', f'http_proxy={GATEWAY_URL}', '-e', 'NO_PROXY=127.0.0.1', '-e', 'no_proxy=127.0.0.1',
            '-e', f'R2_GATEWAY={GATEWAY_URL}']


def ensure_relay_offline():
    ensure_relay(RELAY_OFFLINE, at=('offline', 'relay.sock'))
