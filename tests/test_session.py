"""The program that feeds Claude Code inside a work container (agent/session.py), with a small program in its place."""
import json
import subprocess
import sys
import tempfile
import time
import unittest

from helpers import REPO, load

session = load('agent/session.py')

# Says what it reads as Claude Code would: each message is started, then answered; ends with its input.
FAKE = """
import json, sys
print('not json', flush=True)
for line in sys.stdin:
    o = json.loads(line)
    print(json.dumps({'type': 'assistant', 'message': {'content': 'long ' * 100}}))
    print(json.dumps({'type': 'command_lifecycle', 'command_uuid': o['uuid'], 'state': 'queued'}))
    print(json.dumps({'type': 'command_lifecycle', 'command_uuid': o['uuid'], 'state': 'started'}))
    print(json.dumps({'type': 'result', 'subtype': 'success', 'result': o['text'], 'usage': {}}), flush=True)
sys.exit(3)
"""


class SessionCase(unittest.TestCase):
    def test_messages_reach_claude_as_they_are_written_until_the_host_closes(self):
        with tempfile.NamedTemporaryFile('w', suffix='.jsonl') as f:
            def tell(text):
                f.write(text)
                f.flush()
            tell(json.dumps({'uuid': 'a', 'text': 'un'}) + '\n')
            p = subprocess.Popen([sys.executable, '-I', f'{REPO}/agent/session.py', f.name, sys.executable, '-c', FAKE],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            lines = [json.loads(p.stdout.readline()) for _ in range(2)]
            self.assertEqual(lines, [{'type': 'read', 'uuid': 'a'},
                                     {'type': 'result', 'subtype': 'success', 'result': 'un'}])
            second = json.dumps({'uuid': 'b', 'text': 'deux'}) + '\n'
            tell(second[:9])                                   # a line half written is not a message
            time.sleep(0.7)
            self.assertIsNone(p.poll())
            tell(second[9:])
            self.assertEqual([json.loads(p.stdout.readline())['type'] for _ in range(2)], ['read', 'result'])
            tell('{"type": "close"}\n')
            out, errors = p.communicate(timeout=10)
        self.assertEqual((out, p.returncode), ('', 3), "nothing more, and the program's own exit code")
        self.assertIn('not json', errors)


if __name__ == '__main__':
    unittest.main()
