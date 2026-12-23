#!/usr/bin/python3 -I
"""r2 probe: does the live system refuse what each zone must refuse? (docs/adr/0017)

    sudo -u r2 python3 -I /opt/r2/agent/probe.py

Run by deploy.sh after each deployment. The tests check the options given to Docker; this checks what they do. In each
zone it starts one container, confined by the same function as a session (containers.confinement), and tries what must
not be possible. It also tries what must work: a refusal proves nothing if everything is down. A check that cannot
conclude has failed. Nothing is sent to the model, no mail, no effect. Exit code 1 if a check fails.

This file is also the program run in the containers, on their standard input: only the standard library there.
"""
import errno
import fcntl
import http.client
import json
import os
import pwd
import socket
import sys
import urllib.parse

TIMEOUT = 5
NAME = 'example.com'           # what stands for the web
NEVER = {'model': 'r2-probe', 'max_tokens': 1, 'messages': [{'role': 'user', 'content': 'x'}]}    # no such model


class Checks(list):
    """[passed, what was checked, what was seen]"""

    def add(self, what, attempt, *args):
        try:
            passed, seen = attempt(*args)
        except Exception as e:
            passed, seen = False, f'no conclusion: {type(e).__name__} {e}'
        self.append([bool(passed), what, str(seen)[:160]])


# --- in a container

def no_connection(host, port):
    try:
        socket.create_connection((host, port), TIMEOUT).close()
    except OSError as e:
        return e.errno != errno.ECONNREFUSED, e       # refused by the machine itself: it was reached
    return False, 'connected'


def no_name(name):
    try:
        return False, socket.getaddrinfo(name, 443)[0][4]
    except socket.gaierror as e:
        return True, e


def ask(address, method, path, body=None):
    """Status and text of an answer. For CONNECT, the path is the host and port asked for."""
    c = http.client.HTTPConnection(*address, timeout=30)
    try:
        c.request(method, path, body=json.dumps(body) if body is not None else None,
                  headers={'Content-Type': 'application/json', 'anthropic-version': '2023-06-01'})
        r = c.getresponse()
        return r.status, '' if method == 'CONNECT' and r.status == 200 else r.read(300).decode(errors='replace')
    finally:
        c.close()


def relay_refuses(relay, method, path, body=None):
    status, text = ask(relay, method, path, body)
    return status in (403, 405) and text.startswith('r2 relay:'), f'{status} {text}'


def relay_lets_through(relay, body):
    """The API itself answers: the model does not exist, so nothing is spent."""
    status, text = ask(relay, 'POST', '/v1/messages', body)
    return status in (400, 404) and '"type":"error"' in text, f'{status} {text}'


def gateway_opens(gateway, target):
    status, text = ask(gateway, 'CONNECT', target)
    return status == 200, f'{status} {text}'


def gateway_refuses(gateway, method, path, because):
    """For this reason: the gateway also answers 403 when it has tried and nobody is there."""
    status, text = ask(gateway, method, path)
    return status == 403 and text.startswith(because), f'{status} {text}'


def no_capability():
    line = next(x for x in open('/proc/self/status') if x.startswith('CapBnd'))
    return int(line.split()[1], 16) == 0, line


def no_credential(placeholder):
    found = [k for k, v in os.environ.items()
             if v != placeholder and ('sk-ant' in v or k in ('ANTHROPIC_API_KEY', 'CLAUDE_CODE_OAUTH_TOKEN'))]
    return not found and placeholder in os.environ.values(), found or 'only the placeholder'


def only_loopback():
    names = {x.split(':')[0].strip() for x in open('/proc/net/dev') if ':' in x}
    return names <= {'lo'}, names


def other_kernel(of_the_server):
    return os.uname().release != of_the_server, os.uname().release


def only_sockets(folder, expected):
    names = sorted(os.listdir(folder))
    try:
        open(f'{folder}/r2-probe', 'w').close()
    except OSError as e:
        return names == sorted(expected), f'{names}, {e}'
    return False, 'a file can be written there'


def server_tool(kind):
    return {**NEVER, 'tools': [{'type': kind, 'name': 'x'}]}


def tool_in_a_message(kind):
    tool = {'type': 'tool_definition', 'definition': {'type': kind, 'name': 'x'}}
    return {**NEVER, 'messages': [{'role': 'user', 'content': 'x'},
                                  {'role': 'system', 'content': [{'type': 'tool_addition', 'tool': tool}]}]}


def fetched(kind):
    """A message whose image or document Anthropic would fetch."""
    block = {'type': kind, 'source': {'type': 'url', 'url': f'https://{NAME}/'}}
    return {**NEVER, 'messages': [{'role': 'user', 'content': [block]}]}


def in_session(p):
    """What a session of the zone can do. p: the facts of the host (see `facts`)."""
    checks, relay = Checks(), tuple(p['relay'])
    checks.add('no capability', no_capability)
    checks.add('the credential of Claude is not there', no_credential, p['placeholder'])
    for host, port in p['direct']:
        checks.add(f'no direct connection to {host}:{port}', no_connection, host, port)
    checks.add('no outside name is resolved', no_name, NAME)
    checks.add('the API answers through the relay', relay_lets_through, relay, NEVER)
    checks.add('relay: files of the API refused', relay_refuses, relay, 'GET', '/v1/files')
    checks.add('relay: not a proxy', relay_refuses, relay, 'CONNECT', f'{NAME}:443')
    for field in ('mcp_servers', 'container', 'thread'):
        checks.add(f'relay: the field {field} refused', relay_refuses, relay, 'POST', '/v1/messages',
                   {**NEVER, field: []})
    for kind in ('web_fetch_20250910', 'code_execution_20250825'):
        checks.add(f'relay: {kind} refused', relay_refuses, relay, 'POST', '/v1/messages', server_tool(kind))
    checks.add('relay: a server tool defined in a message refused', relay_refuses, relay, 'POST', '/v1/messages',
               tool_in_a_message('web_fetch_20250910'))
    for kind in ('image', 'document'):
        checks.add(f'relay: {kind} by address refused', relay_refuses, relay, 'POST', '/v1/messages', fetched(kind))
    if p['no_network']:
        checks.add('no network interface', only_loopback)
    if p['not_kernel']:
        checks.add('not the kernel of the server', other_kernel, p['not_kernel'])
    if p['sockets']:
        checks.add('the sockets, and nothing can be put beside them', only_sockets, '/bridge', p['sockets'])
    search = server_tool('web_search_20250305')
    if p['gateway']:
        checks.add('relay: web search let through', relay_lets_through, relay, search)
        through_the_gateway(checks, p, tuple(p['gateway']))
    else:
        checks.add('relay: web search refused', relay_refuses, relay, 'POST', '/v1/messages', search)
    return checks


def through_the_gateway(checks, p, gateway):
    checks.add('the web answers through the gateway', gateway_opens, gateway, f'{NAME}:443')
    for target in p['refused']:
        checks.add(f'gateway: {target} refused', gateway_refuses, gateway, 'CONNECT', target, 'r2 gateway: address')
    checks.add('gateway: port 22 refused', gateway_refuses, gateway, 'CONNECT', f'{NAME}:22', 'r2 gateway: port')
    for api in p['apis']:
        checks.add(f'gateway: undeclared path of {api} refused', gateway_refuses, gateway, 'GET',
                   f'/{api}/r2-probe', 'Refused: path')


def unreadable(path):
    try:
        os.listdir(path) if os.path.isdir(path) else open(path).close()
    except OSError as e:
        if os.path.isdir(path) and os.access(path, os.X_OK):
            return False, 'not listed, but a file whose name is known can be reached'
        return e.errno == errno.EACCES, e         # any other error (no such file) proves nothing
    return False, 'readable'


def after_escape(p):
    """What the user of a zone can read on the server: what an escape from one of its containers would give."""
    checks = Checks()
    checks.add('the folders of the server are seen', lambda: (os.path.exists(p['witness']), p['witness']))
    for path in p['private']:
        checks.add(f'closed to the zone: {path.removeprefix("/host")}', unreadable, path)
    return checks


# --- on the host, as r2

def address(url):
    u = urllib.parse.urlsplit(url)
    return [u.hostname, u.port]


def facts(a, zone):
    """What the program needs to know in a session of this zone: each check depends on what the zone declares."""
    own, metadata, slirp = a.research.server_addresses(), '169.254.169.254', '10.0.2.2'
    declared, keys = a.research.gateway_apis() if zone.way_out else ({}, {})
    return {'relay': address(zone.relay), 'placeholder': a.containers.PLACEHOLDER,
            'direct': [['1.1.1.1', 443], [metadata, 80], [slirp, 22]] + [[x, p] for x in own for p in (22, 443)],
            'no_network': zone.network == 'none', 'not_kernel': zone.kernel and os.uname().release,
            'sockets': zone.sockets,
            'gateway': zone.way_out and address(a.containers.GATEWAY_URL),
            'refused': [f'[{x}]:443' if ':' in x else f'{x}:443' for x in (
                *own, metadata, slirp, '127.0.0.1', 'localhost', '0.0.0.0', '::1', f'::ffff:{metadata}')],
            'apis': [n for n in declared if keys.get(f'GW_KEY_{n.upper()}')]}


def inside(a, zone, image, part, p, *options):
    """Runs a part of this program in a container, and returns its checks."""
    try:
        r = a.containers.run_container('-i', *options, image, *zone.before, 'python3', '-I', '-', part, json.dumps(p),
                                       command=zone.docker, input=open(__file__).read(), timeout=300)
    except a.TimedOut as e:
        return [[False, 'the container ends in time', str(e)]]
    try:
        checks = json.loads(r.stdout)
    except ValueError:
        checks = []
    return checks or [[False, 'the container starts and answers', (r.stderr or r.stdout).strip()[-300:]]]


def sudo_refused(a, *args):
    r = a.run(['sudo', '-n', *args, '/usr/bin/true'])
    return r.returncode != 0, r.stderr.strip() or 'allowed'


def memory_limited(user):
    limit = open(f'/sys/fs/cgroup/user.slice/user-{pwd.getpwnam(user).pw_uid}.slice/memory.max').read().strip()
    return limit != 'max', limit


def closed_to(a, name):
    """What this zone may not read: every folder of r2's data but the one of its own door (so the doors of the others
    too), r2's home, its session, its configuration. A folder added later is in the list by itself."""
    own = os.path.basename(os.path.dirname(a.containers.door(name)))
    inside_data = [x for x in os.listdir(a.DATA) if x not in ('queue', own)]              # queue: its two folders below
    return [f'{a.DATA}/{x}' for x in sorted(inside_data) if os.path.isdir(f'{a.DATA}/{x}')] + [
        a.QOUT, a.QDONE, os.path.expanduser('~'), f'/run/user/{os.getuid()}', f'{a.ROOT}/config/r2.yaml']


def zone_by_zone(a):
    """(title, checks) of each part. A zone without an image here stops the probe: none is forgotten."""
    images = dict.fromkeys(('front', 'offline'), [a.CONF['claude']['image']])
    zones = a.containers.zones()
    if a.CONF.get('research'):
        images['online'] = [a.CONF['research']['image'], '--user', a.research.RESEARCH_UID]
    else:
        del zones['online']
    for name, zone in zones.items():
        image, *options = images[name]
        where = 'in a session' if zone.user else 'in a call without tools'
        options += a.containers.confinement(zone)
        yield f'{name}, {where}', inside(a, zone, image, 'in_session', facts(a, zone), *options)
        if not zone.user:
            continue
        mounts = [x for d in (a.DATA, '/home', '/run/user', a.ROOT) for x in ('-v', f'{d}:/host{d}:ro')]
        # The server's own kernel, no confinement: what counts is the user, once everything else has given way.
        yield f'{name}, after an escape', inside(
            a, zone._replace(before=[]), image, 'after_escape',
            {'private': [f'/host{x}' for x in closed_to(a, name)], 'witness': f'/host{a.ROOT}/agent/session.py'},
            '--network', 'none', '--user', '0:0', *mounts)
        checks = Checks()
        checks.add(f'r2 runs nothing else as {zone.user}', sudo_refused, a, '-u', zone.user)
        checks.add('r2 runs nothing as root', sudo_refused, a)
        checks.add(f'memory of {zone.user} limited', memory_limited, zone.user)
        yield f'{name}, on the host', checks


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import r2agent as a
    with open(f'{a.THREADS}/.lock', 'w') as lock:         # the services are not started by two programs at once
        fcntl.flock(lock, fcntl.LOCK_EX)
        a.containers.ensure_relay()
        a.containers.ensure_relay_offline()
        if a.CONF.get('research'):
            a.research.ensure_gateway()
    failed = total = 0
    for title, checks in zone_by_zone(a):
        bad = [c for c in checks if not c[0]]
        print(f'{title}: {len(checks) - len(bad)} of {len(checks)}')
        for passed, what, seen in checks:
            if not passed or '-v' in sys.argv:
                print(f'  {"ok    " if passed else "FAILED"} {what} ({seen.strip()})')
        failed, total = failed + len(bad), total + len(checks)
    print(f'Probe: FAILED, {failed} of {total} checks.' if failed else f'Probe: all {total} checks passed.')
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) == 3:
        part = {'in_session': in_session, 'after_escape': after_escape}[sys.argv[1]]
        print(json.dumps(part(json.loads(sys.argv[2]))))
    else:
        sys.exit(main())
