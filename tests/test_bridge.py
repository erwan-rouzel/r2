"""From a local port to a Unix socket, as in a container of the online zone (agent/bridge.py, docs/adr/0016)."""
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest

from helpers import REPO, serve
from test_relay import FakeApi, REAL, relay

CLIENT = """
import http.client, sys
c = http.client.HTTPConnection('127.0.0.1', int(sys.argv[1]), timeout=10)
c.request('POST', sys.argv[2], body='{}', headers={'Authorization': 'Bearer held-by-the-relay'})
r = c.getresponse(); print(r.status, r.read().decode()); sys.exit(7)
"""


class BridgeCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='r2-bridge-')
        self.addCleanup(folder.cleanup)
        self.path = f'{folder.name}/relay.sock'
        FakeApi.received = []
        FakeApi.go_on.set()
        api = serve(self, FakeApi)
        handler = type('TestRelay', (relay.Relay,), {
            'auth': 'subscription', 'credential': REAL,
            'upstream': relay.urllib.parse.urlsplit(f'http://127.0.0.1:{api.server_address[1]}')})
        open(self.path, 'w').close()                         # left by a former run: replaced
        server = relay.SocketServer(self.path, handler)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def ask(self, path, sock=None):
        port = 20000 + os.getpid() % 20000
        return subprocess.run([sys.executable, '-I', f'{REPO}/agent/bridge.py', f'{port}={sock or self.path}', '--',
                               sys.executable, '-c', CLIENT, str(port), path],
                              capture_output=True, text=True, timeout=20)

    def test_a_request_goes_through_the_socket_and_the_relay_keeps_its_rules(self):
        r = self.ask('/v1/messages')
        self.assertIn('200 data: one', r.stdout)
        self.assertIn('data: two', r.stdout, 'the whole answer, as it comes')
        self.assertEqual(r.returncode, 7, "the command's own exit code")
        self.assertEqual(FakeApi.received[0][2]['Authorization'], f'Bearer {REAL}')
        self.assertIn('403', self.ask('/v1/files').stdout)

    def test_the_folder_decides_who_may_connect(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o666)

    def test_a_missing_socket_is_an_error_of_the_connection_not_of_the_command(self):
        r = self.ask('/v1/messages', sock='/nowhere.sock')
        self.assertIn('bridge: /nowhere.sock', r.stderr)


if __name__ == '__main__':
    unittest.main()
