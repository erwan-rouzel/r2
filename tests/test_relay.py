"""The relay holds the Claude credential and is the only way out of the work containers.

A local HTTP server stands for the Claude API: it records what it receives and streams an answer.
"""
import http.client
import json
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler

from helpers import load, serve

relay = load('agent/relay.py')
relay.print = lambda *a, **k: None          # request log of the relay: not wanted in test output

REAL, PLACEHOLDER = 'real-credential-0123456789', 'held-by-the-relay'


class FakeApi(BaseHTTPRequestHandler):
    received = []
    go_on = threading.Event()               # set: the answer is sent at once; clear: it stops after its first event

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        FakeApi.received.append((self.command, self.path, dict(self.headers.items()), body))
        if self.path.endswith('?denied'):
            self.send_response(401)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Set-Cookie', 'upstream=1')
        self.end_headers()                       # no length: streamed until the connection closes
        self.wfile.write(b'data: one\n\n')
        self.wfile.flush()
        FakeApi.go_on.wait(10)
        self.wfile.write(b'data: two\n\n')

    do_GET = do_POST




class RelayCase(unittest.TestCase):
    auth = 'subscription'
    server_tools = ()

    def setUp(self):
        FakeApi.received = []
        FakeApi.go_on.set()
        self.addCleanup(FakeApi.go_on.set)
        self.api = serve(self, FakeApi)
        handler = type('TestRelay', (relay.Relay,), {
            'auth': self.auth, 'credential': REAL, 'server_tools': self.server_tools,
            'upstream': urllib.parse.urlsplit(f'http://127.0.0.1:{self.api.server_address[1]}')})
        self.relay = serve(self, handler)

    def call(self, method='POST', path='/v1/messages?beta=true', headers=None, body=b'{"x": 1}'):
        c = http.client.HTTPConnection('127.0.0.1', self.relay.server_address[1], timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, body=body, headers={'Authorization': f'Bearer {PLACEHOLDER}',
                                                    'anthropic-version': '2023-06-01', **(headers or {})})
        return c.getresponse()

    def test_request_reaches_the_api_with_the_real_credential(self):
        r = self.call()
        self.assertEqual((r.status, r.read()), (200, b'data: one\n\ndata: two\n\n'))
        (method, path, headers, body), = FakeApi.received
        self.assertEqual((method, path, body), ('POST', '/v1/messages?beta=true', b'{"x": 1}'))
        self.assertEqual(headers['Authorization'], f'Bearer {REAL}')
        self.assertEqual(headers['anthropic-version'], '2023-06-01')
        self.assertNotIn(PLACEHOLDER, str(headers))

    def test_any_credential_sent_by_the_container_is_dropped(self):
        self.call(headers={'x-api-key': 'from-container', 'Cookie': 'a=b', 'Proxy-Authorization': 'Basic x'}).read()
        headers = {k.lower(): v for k, v in FakeApi.received[0][2].items()}
        self.assertNotIn('x-api-key', headers)
        self.assertNotIn('cookie', headers)
        self.assertNotIn('proxy-authorization', headers)

    def test_answer_is_streamed_as_it_comes(self):
        FakeApi.go_on.clear()                   # the API holds the rest of its answer
        r = self.call()
        self.assertEqual(r.read1(100), b'data: one\n\n', 'the first event must not wait for the end of the answer')
        FakeApi.go_on.set()
        self.assertEqual(r.read(), b'data: two\n\n')

    def test_invalid_content_length_is_refused(self):
        for value in ('-1', 'abc', '1e3'):
            with self.subTest(value):
                self.assertEqual(self.call(headers={'Content-Length': value}, body=None).status, 400)
        self.assertEqual(FakeApi.received, [])

    def test_upstream_error_status_is_passed_on(self):
        self.assertEqual(self.call(path='/v1/messages?denied').status, 401)

    def test_real_credential_never_comes_back(self):
        r = self.call()
        self.assertNotIn(REAL, str(r.getheaders()) + r.read().decode())

    def test_only_the_messages_api_is_relayed(self):
        for method, path in (('GET', '/v1/messages'), ('POST', '/v1/files'), ('GET', '/v1/models'),
                             ('POST', '/v1/messages/batches'), ('POST', '/v1/messages/../files'),
                             ('POST', '/v1/messages%2F..%2Ffiles'), ('POST', '/v1/messages/'),
                             ('POST', '/v1/organizations/api_keys'), ('DELETE', '/v1/messages')):
            with self.subTest(f'{method} {path}'):
                self.assertEqual(self.call(method, path).status, 403)
        self.assertEqual(FakeApi.received, [], 'nothing refused may reach the API')
        self.assertEqual(self.call(path='/v1/messages/count_tokens?beta=true').status, 200)

    def test_silent_connection_is_dropped(self):
        import socket
        self.relay.RequestHandlerClass.timeout = 0.3
        s = socket.create_connection(('127.0.0.1', self.relay.server_address[1]), timeout=5)
        self.addCleanup(s.close)
        s.sendall(b'POST /v1/messages HTTP/1.1\r\nHost: x\r\n')        # headers never finished
        self.assertEqual(s.recv(100), b'', 'the relay must close a connection that stays silent')

    def test_default_silence_limit_is_set(self):
        self.assertEqual(relay.Relay.timeout, 60)

    # ---- the request itself: nothing that makes Anthropic go out for the container

    def test_claude_codes_own_tools_are_relayed(self):
        body = b'{"tools": [{"name": "Bash", "input_schema": {}}, {"type": "custom", "name": "Read"}]}'
        self.assertEqual(self.call(body=body).status, 200)

    def test_a_server_tool_is_refused_and_never_reaches_the_api(self):
        for kind in ('web_search_20250305', 'web_fetch_20250910', 'code_execution_20250825', 'anything_else'):
            with self.subTest(kind):
                r = self.call(body=('{"tools": [{"type": "%s", "name": "t"}]}' % kind).encode())
                self.assertEqual(r.status, 403)
                self.assertIn(b'server tool', r.read())
        self.assertEqual(FakeApi.received, [])

    def in_a_message(self, definition):
        tool = {'type': 'tool_definition', 'definition': definition}
        return json.dumps({'messages': [{'role': 'user', 'content': 'x'},
                                        {'role': 'system', 'content': [{'type': 'tool_addition', 'tool': tool}]}
                                        ]}).encode()

    def test_a_server_tool_defined_in_a_message_is_refused_too(self):
        for definition in ({'type': 'web_fetch_20260318', 'name': 'web_fetch'}, {'type': 'mcp_toolset'}, None, 'x'):
            with self.subTest(definition):
                self.assertEqual(self.call(body=self.in_a_message(definition)).status, 403)
        self.assertEqual(FakeApi.received, [])
        self.assertEqual(self.call(body=self.in_a_message({'name': 'Read', 'input_schema': {}})).status, 200)

    def test_fields_that_reach_other_hosts_are_refused(self):
        for body in (b'{"mcp_servers": [{"type": "url", "url": "https://x.example"}]}', b'{"container": "c"}',
                     b'{"thread": {"type": "continue", "previous_message_id": "m"}}'):
            with self.subTest(body):
                self.assertEqual(self.call(body=body).status, 403)
        self.assertEqual(FakeApi.received, [])

    def test_an_image_or_a_document_that_anthropic_would_fetch_is_refused(self):
        there = {'type': 'url', 'url': 'https://x.example/?what=the-session-has-read'}
        image, document = {'type': 'image', 'source': there}, {'type': 'document', 'source': there}
        for content in ([image], [document], [{'type': 'text', 'text': 'x'}, image],
                        [{'type': 'tool_result', 'tool_use_id': 't', 'content': [image]}],
                        [{'type': 'document', 'source': {'type': 'content', 'content': [image]}}],
                        [{'type': 'image', 'source': {'type': 'another'}}], [{'source': {'type': ''}}]):
            for request in ({'messages': [{'role': 'user', 'content': content}]}, {'system': content}):
                with self.subTest(request):
                    r = self.call(body=json.dumps(request).encode())
                    self.assertEqual(r.status, 403)
                    self.assertIn(b'source', r.read())
        self.assertEqual(FakeApi.received, [])

    def test_what_is_in_the_request_itself_is_relayed(self):
        inside = [{'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': 'AA=='}},
                  {'type': 'document', 'source': {'type': 'text', 'media_type': 'text/plain', 'data': 'x'}},
                  {'type': 'search_result', 'source': 'https://x.example', 'title': 't', 'content': []}]
        call = {'type': 'tool_use', 'id': 't', 'name': 'Write', 'input': {'source': {'type': 'url'}}}
        tool = {'name': 'Write', 'input_schema': {'type': 'object', 'properties': {'source': {'type': 'string'}}}}
        body = {'tools': [tool], 'messages': [{'role': 'assistant', 'content': [call]},
                                              {'role': 'user', 'content': inside}]}
        self.assertEqual(self.call(body=json.dumps(body).encode()).status, 200)

    def test_a_body_that_cannot_be_checked_is_refused(self):
        for body in (b'not json', b'[1]', b'{"tools": {"type": "web_search_20250305"}}',
                     b'{"messages": [{"source": {"type": "url", "type": "base64"}}]}', b'[' * 200_000,
                     '{"x": 1}'.encode('utf-16')):
            with self.subTest(body):
                self.assertEqual(self.call(body=body).status, 403)
        self.assertEqual(FakeApi.received, [])

    def test_relay_is_not_a_forward_proxy(self):
        self.assertEqual(self.call('GET', 'http://example.org/', body=None).status, 400)
        self.assertEqual(self.call('CONNECT', 'example.org:443', body=None).status, 405)
        self.assertEqual(FakeApi.received, [])

    def test_host_header_cannot_choose_another_upstream(self):
        self.call(headers={'Host': 'example.org'}).read()
        self.assertEqual(FakeApi.received[0][2]['Host'], f'127.0.0.1:{self.api.server_address[1]}')

    def test_unreachable_api_gives_502(self):
        self.api.shutdown()
        self.api.server_close()
        self.assertEqual(self.call().status, 502)


class ApiKeyRelayCase(RelayCase):
    auth = 'api_key'

    def test_request_reaches_the_api_with_the_real_credential(self):
        self.call(headers={'x-api-key': PLACEHOLDER}).read()
        headers = {k.lower(): v for k, v in FakeApi.received[0][2].items()}
        self.assertEqual(headers['x-api-key'], REAL)
        self.assertNotIn('authorization', headers)

    def test_any_credential_sent_by_the_container_is_dropped(self):
        self.call(headers={'x-api-key': 'from-container'}).read()
        headers = {k.lower(): v for k, v in FakeApi.received[0][2].items()}
        self.assertEqual(headers['x-api-key'], REAL)


class RelayStartCase(unittest.TestCase):
    def test_default_upstream_is_the_claude_api_over_tls(self):
        self.assertEqual(relay.Relay.upstream.geturl(), 'https://api.anthropic.com')

    def test_no_server_tool_is_allowed_unless_the_environment_says_so(self):
        self.assertEqual(relay.Relay.server_tools, ())

    def test_refuses_to_start_without_credential_or_with_unknown_mode(self):
        import os
        from unittest import mock
        for env in ({'R2_RELAY_AUTH': 'subscription'}, {'R2_RELAY_AUTH': 'other', 'R2_RELAY_CREDENTIAL': 'x'}):
            with mock.patch.dict(os.environ, env, clear=True), self.assertRaises(SystemExit):
                relay.main()



class ResearchRelayCase(RelayCase):
    """The research containers' relay: every rule above holds, and Anthropic's web search goes through."""
    server_tools = ('web_search_',)

    def test_a_server_tool_is_refused_and_never_reaches_the_api(self):     # same name: replaces the site relay's
        r = self.call(body=b'{"tools": [{"type": "web_search_20250305", "name": "web_search"}]}')
        self.assertEqual(r.status, 200, 'the web search goes through')
        r = self.call(body=b'{"tools": [{"type": "web_fetch_20250910", "name": "web_fetch"}]}')
        self.assertEqual(r.status, 403, 'no other server tool does')
        self.assertEqual(len(FakeApi.received), 1)

if __name__ == '__main__':
    unittest.main()
