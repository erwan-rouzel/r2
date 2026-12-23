"""The probe checks the live zones after a deployment: here, that each check sees the fault it is made for.

The real relay and the real gateway are started on local ports; then servers that refuse nothing take their place.
"""
import contextlib
import io
import json
import os
import socket
import tempfile
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler
from unittest import mock

from helpers import load, scenarios, serve
from test_gateway import gateway
from test_relay import relay

probe = load('agent/probe.py')

API_ERROR = b'{"type":"error","error":{"type":"not_found_error","message":"model: r2-probe"}}'


class Api(BaseHTTPRequestHandler):
    """Stands for the Claude API, and for a relay that refuses nothing."""
    status, body = 404, API_ERROR

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.send_response(self.status)
        self.send_header('Content-Length', str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    do_GET = do_CONNECT = do_POST


class Unreachable(Api):
    """A gateway that tries every address, and finds nobody."""
    status, body = 403, b'r2 gateway: unreachable'


def address(server):
    return ('127.0.0.1', server.server_address[1])


class InTheContainer(unittest.TestCase):
    def relay_to(self, api):
        return address(serve(self, type('R', (relay.Relay,), {
            'credential': 'x', 'upstream': urllib.parse.urlsplit('http://127.0.0.1:%d' % address(api)[1])})))

    def test_the_relay_refuses_and_lets_through_what_the_probe_expects(self):
        real, open_to_all = self.relay_to(serve(self, Api)), address(serve(self, Api))
        for attempt in (('GET', '/v1/files'), ('CONNECT', 'example.com:443'),
                        ('POST', '/v1/messages', {**probe.NEVER, 'mcp_servers': []}),
                        ('POST', '/v1/messages', {**probe.NEVER, 'container': 'x'}),
                        ('POST', '/v1/messages', probe.fetched('image')),
                        ('POST', '/v1/messages', probe.fetched('document')),
                        ('POST', '/v1/messages', probe.server_tool('web_search_20250305'))):
            self.assertTrue(probe.relay_refuses(real, *attempt)[0], attempt)
            self.assertFalse(probe.relay_refuses(open_to_all, *attempt)[0], attempt)
        self.assertTrue(probe.relay_lets_through(real, probe.NEVER)[0])
        self.assertFalse(probe.relay_lets_through(real, probe.server_tool('web_search_20250305'))[0])

    def test_a_refused_credential_is_not_an_answer_of_the_api(self):
        refusing = self.relay_to(serve(self, type('Denied', (Api,), {'status': 401})))
        self.assertFalse(probe.relay_lets_through(refusing, probe.NEVER)[0])

    def test_the_gateway_refuses_for_the_reason_the_probe_expects(self):
        real, trying = address(serve(self, gateway.Gateway)), address(serve(self, Unreachable))
        for target in ('169.254.169.254:443', '10.0.2.2:443', '127.0.0.1:443', '[::1]:443', '0.0.0.0:443',
                       '[::ffff:169.254.169.254]:443', 'localhost:443'):
            self.assertTrue(probe.gateway_refuses(real, 'CONNECT', target, 'r2 gateway: address')[0], target)
            self.assertFalse(probe.gateway_refuses(trying, 'CONNECT', target, 'r2 gateway: address')[0], target)
        self.assertTrue(probe.gateway_refuses(real, 'CONNECT', '1.1.1.1:22', 'r2 gateway: port')[0])

    def test_an_open_network_is_seen(self):
        server = serve(self, Api)
        self.assertFalse(probe.no_connection(*address(server))[0], 'connected')
        free = socket.socket()
        free.bind(('127.0.0.1', 0))
        port = free.getsockname()[1]
        free.close()
        self.assertFalse(probe.no_connection('127.0.0.1', port)[0], 'refused by the machine: it was reached')
        with mock.patch.object(probe.socket, 'create_connection', side_effect=OSError(101, 'unreachable')):
            self.assertTrue(probe.no_connection('1.1.1.1', 443)[0])
        self.assertFalse(probe.no_name('localhost')[0])

    def test_a_credential_in_the_container_is_seen(self):
        for env, passed in (({'CLAUDE_CODE_OAUTH_TOKEN': 'held'}, True), ({}, False),
                            ({'CLAUDE_CODE_OAUTH_TOKEN': 'real'}, False),
                            ({'CLAUDE_CODE_OAUTH_TOKEN': 'held', 'OTHER': 'sk-ant-1'}, False)):
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(probe.no_credential('held')[0], passed, env)

    def test_a_readable_or_missing_path_is_seen(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(probe.unreadable(d)[0])
            self.assertFalse(probe.unreadable(f'{d}/missing')[0], 'proves nothing')
            with mock.patch.object(probe.os, 'listdir', side_effect=PermissionError(13, 'denied')):
                self.assertFalse(probe.unreadable(d)[0], 'what is inside can be reached by its name')
                with mock.patch.object(probe.os, 'access', return_value=False):
                    self.assertTrue(probe.unreadable(d)[0])
            self.assertFalse(probe.only_sockets(d, [])[0], 'a file can be written beside the sockets')

    def test_a_check_that_cannot_conclude_has_failed(self):
        checks = probe.Checks()
        checks.add('x', lambda: 1 / 0)
        self.assertFalse(checks[0][0])


class OnTheHost(unittest.TestCase):
    def setUp(self):
        self.b = scenarios.Bench()
        self.addCleanup(self.b.close)
        self.r = scenarios.ResearchHost().attach(self.b)
        self.a = self.b.a

    def containers(self, answer):
        calls = []

        def docker(*args, **kw):
            calls.append((args, kw))
            return mock.Mock(stdout=answer, stderr='', returncode=0)
        with mock.patch.object(self.a.containers, 'docker', docker), \
                mock.patch.object(probe, 'memory_limited', lambda user: (True, '1')), \
                mock.patch.object(probe, 'sudo_refused', lambda a, *args: (True, 'no')):
            return calls, list(probe.zone_by_zone(self.a))

    def test_a_container_that_does_not_end_is_a_check_that_fails(self):
        late = mock.Mock(side_effect=self.a.TimedOut('late'))
        with mock.patch.object(self.a.containers, 'run_container', late):
            (held, what, _), = probe.inside(self.a, self.a.containers.zones()['offline'], 'image', 'session', {})
        self.assertEqual((held, what), (False, 'the container ends in time'))

    def test_each_zone_is_probed_as_its_sessions_are_confined(self):
        calls, parts = self.containers('[[true, "x", "y"]]')
        self.assertEqual(len(parts), 7)
        (front, kw0), (offline, kw1), (_, kw4), (online, kw2), (_, kw3) = calls
        for args, kw, name in ((front, kw0, 'front'), (offline, kw1, 'offline'), (online, kw2, 'online')):
            zone = self.a.containers.zones()[name]
            frame = self.a.containers.confinement(zone)
            self.assertIn(' '.join(frame), ' '.join(args))
            self.assertEqual(kw['command'], zone.docker)
        self.b.mail(scenarios.ADMIN, 'Trouve-moi un train.', subject='Train')
        self.b.tick()
        session = self.r.research_runs()[-1]
        self.assertIn(' '.join(self.a.containers.confinement(self.a.containers.zones()['online'])), ' '.join(session))
        self.assertEqual([kw4['command'], kw3['command']],
                         [self.a.containers.zones()[x].docker for x in ('offline', 'online')])

    def test_a_container_that_says_nothing_has_failed(self):
        for answer in ('', '[]', 'Killed'):
            for title, checks in self.containers(answer)[1]:
                if 'on the host' not in title:
                    self.assertEqual([c[0] for c in checks], [False])

    def test_the_exit_code_tells(self):
        for passed, code in ((True, 0), (False, 1)):
            out = io.StringIO()
            with mock.patch.dict('sys.modules', r2agent=self.a), contextlib.redirect_stdout(out), \
                    mock.patch.object(self.a.containers, 'ensure_relay'), \
                    mock.patch.object(self.a.containers, 'ensure_relay_offline'), \
                    mock.patch.object(self.a.research, 'ensure_gateway'), \
                    mock.patch.object(probe, 'zone_by_zone', lambda a: [('zone', [[passed, 'b', '']])]):
                self.assertEqual(probe.main(), code, out.getvalue())

    def test_the_checks_follow_what_a_zone_declares(self):
        """A zone without a way out, but with its own user, sockets and kernel: nothing is skipped."""
        zones = self.a.containers.zones()
        facts = probe.facts(self.a, zones['online']._replace(way_out=False))
        json.dumps(facts)
        self.assertTrue(facts['no_network'] and facts['not_kernel'] and facts['sockets'] and not facts['gateway'])
        self.assertTrue(probe.facts(self.a, zones['online'])['gateway'])

    def test_a_zone_nobody_told_the_probe_about_stops_it(self):
        zones = self.a.containers.zones()
        with mock.patch.object(self.a.containers, 'zones', lambda: {**zones, 'new': zones['offline']}), \
                self.assertRaises(KeyError):
            self.containers('[[true, "x", "y"]]')

    def test_without_research_the_online_zone_is_not_probed(self):
        del self.a.CONF['research']
        self.assertFalse([title for title, _ in self.containers('[[true, "x", "y"]]')[1] if 'online' in title])

    def test_a_folder_added_to_the_data_is_probed(self):
        os.makedirs(f'{self.a.DATA}/new-secrets')
        for name in ('offline', 'online'):
            os.makedirs(self.a.containers.door(name))
        for name, other in (('offline', 'online'), ('online', 'offline')):
            closed = probe.closed_to(self.a, name)
            self.assertIn(f'{self.a.DATA}/new-secrets', closed)
            self.assertIn(f'{self.a.DATA}/bridge-{other}', closed, 'nor the door of the other zone')
            self.assertNotIn(f'{self.a.DATA}/bridge-{name}', closed)


if __name__ == '__main__':
    unittest.main()
