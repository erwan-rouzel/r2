"""The gateway is the only way out of a research container to the web, and the only holder of the API keys.

Address checks are tested on names resolved by a fake resolver; the declared APIs against a local server standing
for them, which records what it receives.
"""
import http.client
import os
import socket
import tempfile
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler
from unittest import mock

from helpers import load, serve

gateway = load('agent/gateway.py')
gateway.print = lambda *a, **k: None          # request log of the gateway: not wanted in test output

KEY = 'serpapi-real-key-0123456789'
HEADER_KEY = 'header-api-key-9876543210'


def resolving(*addresses):
    """A getaddrinfo that resolves every name to these addresses."""
    def getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET6 if ':' in x else socket.AF_INET, socket.SOCK_STREAM, 6, '', (x, port))
                for x in addresses]
    return mock.patch.object(gateway.socket, 'getaddrinfo', getaddrinfo)


class Pipe(unittest.TestCase):
    def test_what_was_sent_before_a_side_left_is_still_counted(self):
        """The request is logged after the pipe: a session that cuts the connection must not send without a trace."""
        a, inside = socket.socketpair()
        b, outside = socket.socketpair()
        for s in (a, b, inside):
            self.addCleanup(s.close)
        inside.sendall(b'x' * 6000)
        outside.close()
        self.assertEqual(gateway.pipe(a, b)[0], 6000)


class Addresses(unittest.TestCase):
    def test_public_addresses_are_allowed(self):
        for a in ('93.184.215.14', '2606:2800:21f:cb07:6820:80da:af6b:8b2c'):
            self.assertTrue(gateway.allowed(a), a)

    def test_private_loopback_link_local_and_mapped_addresses_are_refused(self):
        for a in ('127.0.0.1', '10.0.2.2', '172.17.0.1', '192.168.1.1', '169.254.169.254', '0.0.0.0', '::1',
                  'fe80::1', 'fc00::1', '::ffff:169.254.169.254', '::ffff:127.0.0.1', '100.64.0.1',
                  'fec0::1', '4000::1', '224.0.0.1', 'ff02::1', 'ff0e::1'):
            self.assertFalse(gateway.allowed(a), a)

    def test_an_ipv4_address_held_by_an_ipv6_one_is_judged_too(self):
        with mock.patch.object(gateway, 'DENIED', [gateway.ipaddress.ip_network('203.0.114.7/32')]):
            self.assertTrue(gateway.allowed('64:ff9b::5db8:d70e'), '93.184.215.14')
            for a in ('64:ff9b::cb00:7207', '64:ff9b::a00:5', '64:ff9b::a9fe:a9fe', '64:ff9b:1::a00:5', '2002:a00:5::1',
                      '2001:0:1::1', '::127.0.0.1', '::ffff:0:127.0.0.1', '::ffff:0:a00:5'):
                self.assertFalse(gateway.allowed(a), a)

    def test_the_servers_own_public_address_is_refused(self):
        with mock.patch.object(gateway, 'DENIED', [gateway.ipaddress.ip_network('203.0.114.7/32')]):
            self.assertFalse(gateway.allowed('203.0.114.7'))
            self.assertTrue(gateway.allowed('203.0.114.8'))

    def test_only_web_ports(self):
        with resolving('93.184.215.14'):
            self.assertTrue(gateway.vet('example.com', 443)[0])
            self.assertTrue(gateway.vet('example.com', 80)[0])
            for port in (22, 25, 3128, 8080, 8443):
                self.assertEqual(gateway.vet('example.com', port), ([], f'port {port}'))

    def test_a_name_with_one_private_address_is_refused(self):
        with resolving('93.184.215.14', '10.0.0.5'):
            infos, why = gateway.vet('mixed.example', 443)
        self.assertEqual(infos, [])
        self.assertIn('10.0.0.5', why)

    def test_the_connection_goes_to_the_checked_address_not_to_the_name(self):
        with resolving('93.184.215.14'), mock.patch.object(gateway.socket, 'socket') as made:
            gateway.Gateway.open(mock.Mock(), 'example.com', 443)
        made.return_value.connect.assert_called_once_with(('93.184.215.14', 443))


class FakeSerpApi(BaseHTTPRequestHandler):
    received = []
    headers_seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.do_GET()

    def do_GET(self):
        FakeSerpApi.received.append(self.path)
        FakeSerpApi.headers_seen.append(dict(self.headers))
        body = ('{"search_parameters": {"engine": "google_flights"}, "echo": "%s"}' % self.path).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)




class Gateway(unittest.TestCase):
    def setUp(self):
        FakeSerpApi.received, FakeSerpApi.headers_seen = [], []
        self.api = serve(self, FakeSerpApi)
        self.gw = serve(self, gateway.Gateway)
        upstream = f'http://127.0.0.1:{self.api.server_address[1]}'
        apis = gateway.load_apis({
            'GW_APIS': gateway.json.dumps({
                'serpapi': {'upstream': upstream, 'paths': ['/search.json'], 'key_in': 'query:api_key',
                            'daily_calls': 5},
                'other': {'upstream': upstream + '/base', 'paths': ['/v1/*'], 'methods': ['GET', 'POST'],
                          'key_in': 'header:Authorization', 'key_prefix': 'Bearer '},
                'nokey': {'upstream': upstream, 'paths': ['/x']}}),
            'GW_KEY_SERPAPI': KEY, 'GW_KEY_OTHER': HEADER_KEY})
        for name, value in (('APIS', apis), ('_calls', {})):
            patcher = mock.patch.object(gateway, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def call(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection('127.0.0.1', self.gw.server_address[1], timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, r.read()

    def test_serpapi_gets_the_gateways_key_not_the_containers(self):
        status, body = self.call('GET', '/serpapi/search.json?engine=google_flights&departure_id=GVA&api_key=mine'
                                        '&API_KEY=other&output=md')
        self.assertEqual(status, 200)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(FakeSerpApi.received[0]).query)
        self.assertEqual(query['api_key'], [KEY])
        self.assertNotIn('API_KEY', query)
        self.assertEqual(query['output'], ['md'])
        self.assertEqual(query['engine'], ['google_flights'])
        self.assertEqual(query['departure_id'], ['GVA'])

    def test_a_body_whose_size_is_not_known_or_too_large_is_not_read(self):
        for size in ('-1', '+5', 'abc', str(gateway.MAX_BODY + 1), '9' * 5000):
            for path, code in (('/other/v1/x', 413), ('http://example.com/', 403)):
                with self.subTest(size=size[:10], path=path):
                    self.assertEqual(self.call('POST', path, {'Content-Length': size})[0], code)
        self.assertEqual(FakeSerpApi.received, [])

    def test_paths_that_are_not_a_list_are_refused(self):
        """Letter by letter, "/v1/*" holds a "*" alone, which allows every path of the API."""
        for paths in ('/v1/*', [], ['v1'], [1], None):
            with self.subTest(paths), self.assertRaises(SystemExit):
                api = {'upstream': 'https://x.example', 'paths': paths}
                gateway.load_apis({'GW_APIS': gateway.json.dumps({'x': api})})

    def test_the_key_never_comes_back(self):
        status, body = self.call('GET', '/serpapi/search.json?engine=google&q=x')
        self.assertEqual(status, 200)
        self.assertNotIn(KEY.encode(), body)
        self.assertIn(b'***', body)

    def test_only_the_search_path_and_only_get(self):
        for method, path, code in (('GET', '/serpapi/account.json', 403), ('GET', '/serpapi/searches/1.json', 403),
                                   ('GET', '/serpapi/search.json/../account.json', 403),
                                   ('GET', '/serpapi/%73earch.json?engine=google', 403),
                                   ('GET', '/serpapi//search.json?engine=google', 403),
                                   ('POST', '/serpapi/search.json?engine=google', 405),
                                   ('DELETE', '/serpapi/search.json?engine=google', 405)):
            self.assertEqual(self.call(method, path)[0], code, (method, path))
        self.assertEqual(FakeSerpApi.received, [])

    def test_daily_limit(self):
        codes = [self.call('GET', '/serpapi/search.json?engine=google&q=x')[0] for _ in range(7)]
        self.assertEqual(codes, [200] * 5 + [429] * 2)
        self.assertEqual(len(FakeSerpApi.received), 5)

    def stateful(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(gateway, 'STATE', folder.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        return folder.name

    def test_the_calls_of_the_day_outlive_the_gateway(self):
        self.stateful()
        for _ in range(3):
            self.call('GET', '/serpapi/search.json?engine=google&q=x')
        with mock.patch.object(gateway, '_calls', {}):                    # another gateway takes its place
            gateway.load_calls()
            codes = [self.call('GET', '/serpapi/search.json?engine=google&q=x')[0] for _ in range(3)]
            self.assertEqual(codes, [200, 200, 429])
            gateway._calls['serpapi']['day'] = '2000-01-01'
            self.assertEqual(self.call('GET', '/serpapi/search.json?engine=google&q=x')[0], 200, 'a new day')

    def test_a_call_that_cannot_be_counted_is_not_made(self):
        with mock.patch.object(gateway, 'STATE', '/nonexistent'):
            self.assertEqual(self.call('GET', '/serpapi/search.json?engine=google&q=x')[0], 503)
            self.assertEqual(self.call('GET', 'http://127.0.0.1/')[0], 403, 'the rest goes on without its log')
        self.assertEqual(FakeSerpApi.received, [])

    def test_the_log_is_kept_by_month_without_any_key_or_search(self):
        folder = self.stateful()
        for i in range(20):
            open(f'{folder}/20{i:02}-01.log', 'w').close()
        self.call('GET', '/serpapi/search.json?engine=google&q=private-words')
        self.call('GET', 'http://127.0.0.1/x')
        files = sorted(x for x in os.listdir(folder) if x.endswith('.log'))
        self.assertEqual(len(files), gateway.LOGS_KEPT)
        log = open(f'{folder}/{files[-1]}').read()
        self.assertIn('serpapi:/serpapi/search.json api 200 (call 1 today)', log)
        self.assertIn('127.0.0.1:80 REFUSED', log)
        self.assertNotIn('private-words', log)
        self.assertNotIn(KEY, log)

    def test_a_session_can_neither_forge_a_line_of_the_log_nor_fill_the_disk(self):
        folder = self.stateful()
        gateway.record('GET a\nb ' + 'x' * 5000)
        path = f'{folder}/{os.listdir(folder)[0]}'
        self.assertEqual(len(open(path).read().splitlines()), 1)
        self.assertLess(os.path.getsize(path), 500)
        with mock.patch.object(gateway, 'LOG_MB', 0):
            gateway.record('one more')
        self.assertNotIn('one more', open(path).read())

    def test_without_a_key_serpapi_is_off(self):
        self.assertEqual(self.call('GET', '/nokey/x')[0], 503)
        self.assertEqual(FakeSerpApi.received, [])

    def test_a_header_key_replaces_the_containers_and_only_a_few_headers_pass(self):
        status, body = self.call('POST', '/other/v1/items?q=1', body=b'{"a": 1}',
                                 headers={'Authorization': 'Bearer mine', 'Cookie': 'session=1', 'X-Forwarded-For': '1',
                                          'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        self.assertEqual(FakeSerpApi.received, ['/base/v1/items?q=1'])
        seen = {k.lower(): v for k, v in FakeSerpApi.headers_seen[0].items()}
        self.assertEqual(seen['authorization'], 'Bearer ' + HEADER_KEY)
        self.assertNotIn('cookie', seen)
        self.assertNotIn('x-forwarded-for', seen)
        self.assertEqual(seen['content-type'], 'application/json')

    def test_a_prefix_path_allows_what_is_under_it_only(self):
        for path, code in (('/other/v1/a/b', 200), ('/other/v1', 403), ('/other/v2/a', 403),
                           ('/other/v1/../admin', 403)):
            self.assertEqual(self.call('GET', path)[0], code, path)

    def test_each_api_has_its_own_daily_count(self):
        for _ in range(5):
            self.call('GET', '/serpapi/search.json?engine=google&q=x')
        self.assertEqual(self.call('GET', '/serpapi/search.json?engine=google&q=x')[0], 429)
        self.assertEqual(self.call('GET', '/other/v1/a')[0], 200)

    def test_a_badly_declared_api_stops_the_gateway(self):
        for bad in ({'x': {'upstream': 'ftp://h', 'paths': ['/a']}}, {'x': {'upstream': 'https://h'}},
                    {'Bad': {'upstream': 'https://h', 'paths': ['/a']}},
                    {'x': {'upstream': 'https://h', 'paths': ['/a'], 'key_in': 'cookie:k'}}):
            with self.assertRaises(SystemExit):
                gateway.load_apis({'GW_APIS': gateway.json.dumps(bad)})

    def test_a_private_host_is_refused_as_a_proxy_target(self):
        port = self.api.server_address[1]
        self.assertEqual(self.call('GET', f'http://127.0.0.1:{port}/search.json')[0], 403)
        c = http.client.HTTPConnection('127.0.0.1', self.gw.server_address[1], timeout=10)
        self.addCleanup(c.close)
        c.request('CONNECT', 'localhost:443')
        self.assertEqual(c.getresponse().status, 403)
        self.assertEqual(FakeSerpApi.received, [])

    def test_a_plain_request_that_is_not_for_a_proxy_is_refused(self):
        self.assertEqual(self.call('GET', '/anything')[0], 403)


if __name__ == '__main__':
    unittest.main()
