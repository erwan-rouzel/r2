#!/usr/bin/python3 -I
"""r2 relay: the only way out of the work containers, and the only place that holds the Claude credential.

A work container runs Claude Code without any network: it reaches this relay through a Unix socket (docs/adr/0016), or,
for r2's own short calls, on an internal Docker network. It is given this relay as ANTHROPIC_BASE_URL and a placeholder
credential. The relay forwards every request to one fixed host, the Claude API,
after replacing the credential by the real one. So whatever runs in a work container can talk to the model, but can
neither read the credential nor reach any other host.

Environment:
    R2_RELAY_CREDENTIAL   the real credential (subscription token or API key)
    R2_RELAY_AUTH         "subscription" (Authorization: Bearer ...) or "api_key" (x-api-key: ...)
    R2_RELAY_SERVER_TOOLS optional, comma-separated type prefixes of the server tools allowed (web_search_); none
                          by default. A server tool runs on Anthropic's side, outside the container: it is a way out.
    R2_RELAY_UPSTREAM     optional, default https://api.anthropic.com (tests point it to a local server)
    R2_RELAY_PORT         optional, default 8080
    R2_SOCKET             optional: listen on this Unix socket instead of a port

Standard library only: it runs in the work image, read-only, as an unprivileged user.
"""
import contextlib
import http.client
import json
import os
import socketserver
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AUTH_MODES = ('subscription', 'api_key')
CREDENTIAL_HEADERS = ('authorization', 'x-api-key', 'proxy-authorization', 'cookie')
HOP_BY_HOP = ('connection', 'keep-alive', 'proxy-authenticate', 'proxy-connection', 'te', 'trailer',
              'transfer-encoding', 'upgrade', 'host', 'content-length')
MAX_BODY = 32 * 1024 * 1024     # the Messages API's own limit; each body is parsed (refusal) in a 256 MB container
# What Claude Code needs: the Messages API. Any other method or path is refused, so the credential cannot be used
# on the rest of the API (files, batches, administration...). Compared as received, before the query string.
ALLOWED = {('POST', '/v1/messages'), ('POST', '/v1/messages/count_tokens')}
# Request fields that make Anthropic reach other hosts for the container (remote MCP servers, code containers), or go on
# with a conversation that it keeps: its tools and messages would not be in the request, where they are checked.
FORBIDDEN_FIELDS = ('mcp_servers', 'container', 'thread')
# Where an image or a document of a message may come from: the request itself. Anthropic would fetch any other ("url"),
# and the address can carry what the session has read.
SOURCES = ('base64', 'text', 'content')


def unique(pairs):
    """A JSON object, refused if it names a field twice: the API could read the other one than the one checked here."""
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError('a field is given twice')
    return out


def outside_tool(tool, server_tools):
    """Why this tool may not be relayed, or None. Claude Code's own tools have no type (or "custom") and run in the
    container; a typed tool is a server tool (web search, web fetch, code execution...) that Anthropic runs outside it,
    so only the type prefixes given in server_tools are let through."""
    kind = tool.get('type') if isinstance(tool, dict) else 'without a definition'
    if kind in (None, 'custom') or isinstance(kind, str) and kind.startswith(tuple(server_tools)):
        return None
    return f'the server tool {str(kind)[:60]} is not relayed'


def outside_content(content, server_tools):
    """Why these messages may not be relayed, or None: at any depth, a source that is not in the request itself, or a
    tool defined there that the list of tools could not hold. The input of a tool call is data of the container's own
    tools: nothing in it is fetched."""
    todo = [content]
    while todo:
        item = todo.pop()
        if isinstance(item, list):
            todo += item
        elif isinstance(item, dict):
            source = item.get('source')
            if isinstance(source, dict) and source.get('type') not in SOURCES:
                return f'a source of type {str(source.get("type"))[:60]} is not relayed'
            if item.get('type') == 'tool_definition' and (why := outside_tool(item.get('definition'), server_tools)):
                return why
            call = str(item.get('type')).endswith('tool_use')
            todo += [v for k, v in item.items() if not (call and k == 'input')]
    return None


def refusal(body, server_tools):
    """Why this request body may not be relayed, or None."""
    try:
        request = json.loads((body or b'{}').decode(), object_pairs_hook=unique)     # UTF-8 only: one way to read it
    except (ValueError, RecursionError):
        return 'the body is not plain JSON'
    if not isinstance(request, dict):
        return 'the body is not a JSON object'
    for field in FORBIDDEN_FIELDS:
        if field in request:
            return f'the field {field} is not relayed'
    tools = request.get('tools') or []
    if not isinstance(tools, list):
        return 'tools is not a list'
    for tool in tools:
        if why := outside_tool(tool, server_tools):
            return why
    return outside_content([request.get('system'), request.get('messages')], server_tools)


def upstream_headers(received, auth, credential):
    """Headers sent to the API: those received, minus any credential and hop-by-hop header, plus the real credential."""
    out = {k: v for k, v in received if k.lower() not in CREDENTIAL_HEADERS + HOP_BY_HOP}
    if auth == 'api_key':
        out['x-api-key'] = credential
    else:
        out['Authorization'] = f'Bearer {credential}'
    return out


class Relay(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 60            # seconds a work container may stay silent on a connection before the relay drops it
    upstream = urllib.parse.urlsplit('https://api.anthropic.com')
    auth = 'subscription'
    credential = ''
    server_tools = ()

    def log_message(self, fmt, *args):            # one line per request on stderr; never a header, never a body
        pass

    def answer(self, status, text):
        body = text.encode()
        self.send_response(status)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def relay(self):
        if not self.path.startswith('/'):         # absolute-form or CONNECT target: this is not a forward proxy
            return self.answer(400, 'r2 relay: only origin-form paths are relayed')
        if (self.command, self.path.split('?')[0]) not in ALLOWED:
            print(self.command, self.path.split('?')[0][:200], 'refused: not in the allowed list', file=sys.stderr,
                  flush=True)
            return self.answer(403, 'r2 relay: this method and path are not relayed')
        if self.headers.get('Transfer-Encoding'):
            return self.answer(411, 'r2 relay: Content-Length required')
        declared = self.headers.get('Content-Length') or '0'
        if not declared.isascii() or not declared.isdigit():
            return self.answer(400, 'r2 relay: invalid Content-Length')
        length = int(declared)
        if length > MAX_BODY:
            return self.answer(413, 'r2 relay: request too large')
        body = self.rfile.read(length) if length else None
        why = refusal(body, self.server_tools)
        if why:
            print(self.command, self.path.split('?')[0], 'refused:', why, file=sys.stderr, flush=True)
            return self.answer(403, f'r2 relay: {why}')
        up = self.upstream
        make = http.client.HTTPSConnection if up.scheme == 'https' else http.client.HTTPConnection
        conn = make(up.hostname, up.port, timeout=900)
        started = False
        try:
            conn.request(self.command, self.path, body=body,
                         headers=upstream_headers(self.headers.items(), self.auth, self.credential))
            resp = conn.getresponse()
            self.send_response(resp.status, resp.reason)
            for k, v in resp.getheaders():
                if k.lower() not in HOP_BY_HOP:
                    self.send_header(k, v)
            self.send_header('Connection', 'close')       # body delimited by the end of the connection: streams as is
            self.end_headers()
            started, self.close_connection = True, True
            while chunk := resp.read1(65536):
                self.wfile.write(chunk)
                self.wfile.flush()
            print(self.command, self.path.split('?')[0], resp.status, file=sys.stderr, flush=True)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:                            # upstream unreachable, TLS failure, timeout
            print(self.command, self.path.split('?')[0], 'failed:', type(e).__name__, file=sys.stderr, flush=True)
            self.close_connection = True
            if not started:
                self.answer(502, 'r2 relay: upstream unreachable')
        finally:
            conn.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_OPTIONS = do_PATCH = relay

    def do_CONNECT(self):
        self.answer(405, 'r2 relay: CONNECT is not allowed')


class SocketServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """The same server on a Unix socket, for a zone without network (docs/adr/0016). Who may connect is decided by the
    folder that holds the socket."""
    daemon_threads = True

    def __init__(self, path, handler):
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
        super().__init__(path, handler)
        os.chmod(path, 0o666)


def main():
    auth = os.environ.get('R2_RELAY_AUTH', 'subscription')
    credential = os.environ.get('R2_RELAY_CREDENTIAL', '').strip()
    if auth not in AUTH_MODES or not credential:
        sys.exit('r2 relay: R2_RELAY_AUTH must be "subscription" or "api_key", and R2_RELAY_CREDENTIAL must be set')
    Relay.auth, Relay.credential = auth, credential
    Relay.server_tools = tuple(p for p in os.environ.get('R2_RELAY_SERVER_TOOLS', '').split(',') if p)
    Relay.upstream = urllib.parse.urlsplit(os.environ.get('R2_RELAY_UPSTREAM', 'https://api.anthropic.com'))
    path = os.environ.get('R2_SOCKET')
    server = SocketServer(path, Relay) if path else \
        ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('R2_RELAY_PORT', '8080'))), Relay)
    server.serve_forever()


if __name__ == '__main__':
    main()
