#!/usr/bin/python3 -I
"""r2 gateway: the only way out of a web-research container to the web, and the only place that holds the
keys of the web APIs.

The container has no network: it reaches this gateway through a Unix socket (docs/adr/0016). Its browser,
Claude Code's page reading and its shell tools are given this gateway as their HTTP proxy. The gateway resolves
each host itself, refuses any address that is not public or that belongs to the server, connects to the address it
checked (so a name cannot change between check and use), and logs every request. HTTPS goes through CONNECT (the
gateway sees host and port, not the content); plain HTTP is forwarded.

Web APIs with a key are reached at http://<gateway>/<api>/<path>: the gateway adds the key, which never enters the
container. Each API is declared with its upstream, the paths and methods allowed (read-only ones: a key can do
nothing else), where the key goes (a query parameter or a header) and a number of calls per day. Any key sent by the
container is dropped; the key is masked in responses. Only a few request headers are passed on.

Environment:
    GW_DENY             comma-separated networks to refuse on top of every non-public address (the server's own)
    GW_PORT             optional, default 3128
    R2_SOCKET           optional: listen on this Unix socket instead of a port
    R2_STATE            optional: a folder that outlives the gateway: the calls of the day (without it, the limits start
                        again with the gateway) and its log, one file a month, for a year
    GW_APIS             optional, JSON: {"<api>": {"upstream": "https://...", "paths": ["/search.json", "/v1/*"],
                        "methods": ["GET"], "key_in": "query:api_key" or "header:X-Api-Key", "key_prefix": "",
                        "daily_calls": 150}}
    GW_KEY_<API>        the key of each API (name in capitals); without it, the API answers 503

Standard library only: it runs in the work image, read-only, as an unprivileged user.
"""
import contextlib
import datetime
import glob
import http.client
import ipaddress
import json
import os
import re
import select
import socket
import socketserver
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORTS = {80, 443}
IDLE = 60            # seconds of silence before a connection is closed
CONNECT_TIMEOUT = 15
DENIED = [ipaddress.ip_network(n.strip()) for n in os.environ.get('GW_DENY', '').split(',') if n.strip()]
HOP_BY_HOP = ('connection', 'keep-alive', 'proxy-authorization', 'proxy-connection', 'te', 'trailer', 'upgrade')
API_NAME = re.compile(r'^[a-z][a-z0-9_]{0,30}$')
API_PATH = re.compile(r'^(/[A-Za-z0-9._~-]+)+/?$')       # no encoded characters, no empty segment
PASSED_HEADERS = ('accept', 'accept-language', 'content-type')
MAX_BODY = 1 << 20        # of a request, for an API or over plain HTTP: it is held in memory
NAT64 = ipaddress.ip_network('64:ff9b::/96')         # holds an IPv4 address, the one that is reached
PUBLIC6 = ipaddress.ip_network('2000::/3')           # the only public IPv6 addresses there are: any other is refused
TUNNELS = [ipaddress.ip_network(n) for n in ('2002::/16', '2001::/32')]       # of these, those that hold an IPv4 one
STATE = os.environ.get('R2_STATE')
LOGS_KEPT = 13        # months, the current one included
LOG_MB = 200          # of a month at most: what a session asks for is written there
_calls = {}
_calls_lock = threading.Lock()
_log_lock = threading.Lock()


def are_paths(paths):
    """A list of paths. A text alone would be read letter by letter, and its "*" would allow them all."""
    return isinstance(paths, list) and bool(paths) and all(isinstance(p, str) and p.startswith('/') for p in paths)


def load_apis(environ):
    """The declared APIs, each with its key. A malformed declaration stops the gateway (a mistake in the config)."""
    apis = {}
    for name, a in json.loads(environ.get('GW_APIS') or '{}').items():
        upstream = urllib.parse.urlsplit(a['upstream'])
        kind, _, where = a.get('key_in', 'query:api_key').partition(':')
        if (not API_NAME.match(name) or upstream.scheme not in ('https', 'http') or not upstream.hostname
                or kind not in ('query', 'header') or not where or not are_paths(a.get('paths'))):
            raise SystemExit(f'gateway: API {name!r} is badly declared')
        apis[name] = {'upstream': upstream, 'paths': a['paths'],
                      'methods': [m.upper() for m in a.get('methods', ['GET'])], 'key_in': (kind, where),
                      'key_prefix': a.get('key_prefix', ''), 'daily': int(a.get('daily_calls', 100)),
                      'key': environ.get(f'GW_KEY_{name.upper()}', '').strip()}
    return apis


APIS = load_apis(os.environ)


def allowed(address):
    a = ipaddress.ip_address(address.split('%')[0])
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    elif a in NAT64:
        a = ipaddress.ip_address(int(a) & 0xffffffff)
    if a.version == 6 and a not in PUBLIC6:
        return False
    return a.is_global and not a.is_multicast and not any(a in n for n in DENIED + TUNNELS)


def vet(host, port):
    """Addresses to try for host:port, or ([], reason). Every address the name resolves to must be allowed."""
    if port not in PORTS:
        return [], f'port {port}'
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return [], 'no such name'
    addresses = sorted({i[4][0] for i in infos})
    if not addresses or not all(allowed(a) for a in addresses):
        return [], 'address ' + ' '.join(addresses)
    return sorted(infos, key=lambda i: i[0] != socket.AF_INET), 'ok'


def api_of(path):
    """The declared API a request path is for (/<api>/...), or None."""
    name = path.split('/')[1] if path.startswith('/') else ''
    return name if name in APIS else None


def path_allowed(api, path):
    if not API_PATH.match(path) or '..' in path.split('/'):
        return False
    return any(path == p or (p.endswith('*') and path.startswith(p[:-1])) for p in api['paths'])


def api_request(name, path):
    """Upstream path and query for a request to an API, or (None, reason). Any key sent by the container is
    dropped; the gateway's key is added when it goes in the query."""
    api = APIS[name]
    url = urllib.parse.urlsplit(path[len(name) + 1:])
    if not path_allowed(api, url.path):
        return None, f'path {url.path[:80]}'
    kind, where = api['key_in']
    params = [(k, v) for k, v in urllib.parse.parse_qsl(url.query, keep_blank_values=True)
              if not (kind == 'query' and k.lower() == where.lower())]
    if kind == 'query':
        params.append((where, api['key_prefix'] + api['key']))
    base = api['upstream'].path.rstrip('/')
    return base + url.path + ('?' + urllib.parse.urlencode(params) if params else ''), 'ok'


def record(line):
    """The log: on the standard output, and in the file of the month."""
    line = ''.join(c if c.isprintable() else '?' for c in line[:400])
    at = time.strftime('%Y-%m-%d %H:%M:%S')
    print(f'{at[11:]} {line}', flush=True)
    if not STATE:
        return
    with _log_lock:
        try:
            with open(f'{STATE}/{at[:7]}.log', 'a') as f:
                size = f.tell()
                if size < LOG_MB << 20:
                    f.write(f'{at} {line}\n')
            if not size:                      # a new month
                for old in sorted(glob.glob(f'{STATE}/????-??.log'))[:-LOGS_KEPT]:
                    os.remove(old)
        except OSError as e:                  # the web stays reachable; the standard output still tells
            print(f'gateway: log not written: {e}', file=sys.stderr, flush=True)


def load_calls():
    """The calls already made today, by a gateway that this one replaces."""
    if STATE:
        with contextlib.suppress(FileNotFoundError), open(f'{STATE}/calls.json') as f:
            _calls.update(json.load(f))


def keep_calls():
    if STATE:
        with open(f'{STATE}/calls.new', 'w') as f:
            json.dump(_calls, f)
        os.replace(f'{STATE}/calls.new', f'{STATE}/calls.json')


def call_allowed(name):
    """Counts one call against the API's daily limit; False once it is reached. Counted before it is made: a call that
    cannot be counted is not made (OSError)."""
    today = datetime.date.today().isoformat()
    with _calls_lock:
        count = _calls.setdefault(name, {'day': None, 'calls': 0})
        if count['day'] != today:
            count.update(day=today, calls=0)
        if count['calls'] >= APIS[name]['daily']:
            return False
        count['calls'] += 1
        keep_calls()
        return True


def pipe(a, b):
    """Copy both ways until one side closes or both stay silent IDLE seconds. Returns bytes a->b, b->a."""
    counts = {a: 0, b: 0}
    other = {a: b, b: a}
    while True:
        ready, _, _ = select.select([a, b], [], [], IDLE)
        if not ready:
            break
        for s in ready:
            try:
                data = s.recv(65536)
            except OSError:
                data = b''
            if not data:
                return counts[a], counts[b]
            counts[s] += len(data)            # counted first: what a side that leaves has been sent is logged too
            try:
                other[s].sendall(data)
            except OSError:
                return counts[a], counts[b]
    return counts[a], counts[b]


class Gateway(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = IDLE

    def log_message(self, *args):
        pass

    def note(self, verdict, host, port, up=0, down=0):
        record(f'{self.command} {host}:{port} {verdict} up={up} down={down}')

    def refuse(self, host, port, why):
        self.note(f'REFUSED ({why})', host, port)
        self.answer(403, f'r2 gateway: {why}\n'.encode())

    def open(self, host, port):
        infos, why = vet(host, port)
        if not infos:
            self.refuse(host, port, why)
            return None
        for family, kind, proto, _, address in infos:
            s = socket.socket(family, kind, proto)
            s.settimeout(CONNECT_TIMEOUT)
            try:
                s.connect(address)
                s.settimeout(None)
                return s
            except OSError:
                s.close()
        self.refuse(host, port, 'unreachable')
        return None

    def do_CONNECT(self):
        host, _, port = self.path.rpartition(':')
        host, port = host.strip('[]'), int(port) if port.isdigit() else 0
        upstream = self.open(host, port)
        if not upstream:
            return
        self.send_response(200, 'Connection established')
        self.end_headers()
        with upstream:
            up, down = pipe(self.connection, upstream)
        self.note('ok', host, port, up, down)
        self.close_connection = True

    def answer(self, code, body, content_type='text/plain; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def length(self):
        """Declared size of the body, or None if it is not one that can be read: no size, or beyond MAX_BODY."""
        declared = self.headers.get('Content-Length') or '0'
        chunked = 'chunked' in self.headers.get('Transfer-Encoding', '').lower()
        if chunked or not re.fullmatch('[0-9]{1,9}', declared) or int(declared) > MAX_BODY:
            return None
        return int(declared)

    def api(self, name):
        api, path = APIS[name], urllib.parse.urlsplit(self.path).path
        if not api['key']:
            self.note('API REFUSED (no key)', name, path)
            return self.answer(503, f'{name} is not configured on this gateway.\n'.encode())
        if self.command not in api['methods']:
            self.note('API REFUSED (method)', name, path)
            return self.answer(405, f'Allowed: {", ".join(api["methods"])}.\n'.encode())
        upstream_path, why = api_request(name, self.path)
        if not upstream_path:
            self.note(f'API REFUSED ({why})', name, path)
            return self.answer(403, f'Refused: {why}.\n'.encode())
        length = self.length()
        if length is None:
            self.note('API REFUSED (body)', name, path)
            return self.answer(413, b'Request body refused.\n')
        body = self.rfile.read(length) if length else None
        try:
            if not call_allowed(name):
                self.note('API REFUSED (daily limit)', name, path)
                return self.answer(429, f'Daily limit of {api["daily"]} {name} calls reached.\n'.encode())
        except OSError as e:
            self.note(f'API REFUSED (not counted: {e.strerror})', name, path)
            return self.answer(503, f'{name}: calls cannot be counted at the moment.\n'.encode())
        headers = {k: v for k, v in self.headers.items() if k.lower() in PASSED_HEADERS}
        kind, where = api['key_in']
        if kind == 'header':
            headers[where] = api['key_prefix'] + api['key']
        u, key = api['upstream'], api['key'].encode()
        connection = http.client.HTTPSConnection if u.scheme == 'https' else http.client.HTTPConnection
        try:
            conn = connection(u.hostname, u.port, timeout=120)
            conn.request(self.command, upstream_path, body=body, headers=headers)
            r = conn.getresponse()
            data = r.read().replace(key, b'***')
            status, content_type = r.status, r.getheader('Content-Type', 'application/octet-stream')
            conn.close()
        except (OSError, http.client.HTTPException) as e:
            self.note(f'API FAILED ({type(e).__name__})', name, path)
            return self.answer(502, f'{name} unreachable.\n'.encode())
        self.note(f'api {status} (call {_calls[name]["calls"]} today)', name, path, len(body or b''), len(data))
        self.answer(status, data, content_type)

    def forward(self):
        name = api_of(self.path)
        if name:
            return self.api(name)
        url = urllib.parse.urlsplit(self.path)
        if url.scheme != 'http' or not url.hostname:
            self.refuse(self.path[:80], 0, 'not a proxy request')
            return
        length = self.length()
        if length is None:
            self.refuse(url.hostname, url.port or 80, 'request body without a size, or too large')
            return
        port = url.port or 80
        upstream = self.open(url.hostname, port)
        if not upstream:
            return
        path = urllib.parse.urlunsplit(('', '', url.path or '/', url.query, ''))
        lines = [f'{self.command} {path} HTTP/1.1']
        lines += [f'{k}: {v}' for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP]
        lines += ['Connection: close', '', '']
        body = self.rfile.read(length)
        up = down = 0
        with upstream, contextlib.suppress(OSError):
            upstream.sendall('\r\n'.join(lines).encode('latin-1') + body)
            up, down = pipe(self.connection, upstream)
        self.note('ok', url.hostname, port, up + len(body), down)
        self.close_connection = True

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = forward


# The same in relay.py: each service is one file, mounted alone in its container.
class SocketServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The same server on a Unix socket, for a zone without network (docs/adr/0016). Who may connect is decided by the
    folder that holds the socket."""
    daemon_threads = True

    def __init__(self, path, handler):
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
        super().__init__(path, handler)
        os.chmod(path, 0o666)


if __name__ == '__main__':
    load_calls()
    port = int(os.environ.get('GW_PORT', '3128'))
    apis = ', '.join(f'{n} ({a["daily"]} calls a day{"" if a["key"] else ", no key"})' for n, a in APIS.items())
    path = os.environ.get('R2_SOCKET')
    print(f'gateway on {path or port}, refusing every non-public address and {[str(n) for n in DENIED]}; '
          f'APIs: {apis or "none"}', flush=True)
    ThreadingHTTPServer.daemon_threads = True
    (SocketServer(path, Gateway) if path else ThreadingHTTPServer(('', port), Gateway)).serve_forever()
    sys.exit(1)
