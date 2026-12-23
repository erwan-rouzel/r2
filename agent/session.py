#!/usr/bin/python3 -I
"""r2 session: runs Claude Code in a work container, and lets mails reach it while it works (docs/adr/0013, 0015).

    session.py <input file> claude -p --input-format stream-json --output-format stream-json ...

The host appends to the input file, which the container only reads, one JSON object a line: a message of Claude Code's
streaming input, or {"type": "close"} when there is nothing more to say. Claude Code's own output is long (every tool
call and its result); only what the host needs is printed, one JSON object a line:
    {"type": "read", "uuid": ...}     this message has reached Claude
    {"type": "result", ...}           the end of a turn: its text, its errors, the session id
Anything else that is not JSON goes to the error output. The exit code is Claude Code's.

Standard library only: it runs in the work images.
"""
import json
import os
import subprocess
import sys
import threading
import time

KEPT = ('type', 'subtype', 'is_error', 'result', 'session_id', 'num_turns')


def feed(path, out, pause=0.3):
    """Copies the lines of the file to Claude Code as they come, until the host closes."""
    rest = b''
    while not os.path.exists(path):                # the host may write it just after the container has started
        time.sleep(0.1)
    with open(path, 'rb') as f:
        while True:
            rest += f.read()
            *lines, rest = rest.split(b'\n')           # an unfinished line waits for its end
            for line in lines:
                if line and json.loads(line).get('type') == 'close':
                    return out.close()
                out.write(line + b'\n')
                out.flush()
            time.sleep(pause)


def summary(line):
    """What the host is told of a line of Claude Code's output, or None."""
    event = json.loads(line)
    if event.get('type') == 'result':
        return {k: event[k] for k in KEPT if k in event}
    if event.get('type') == 'command_lifecycle' and event.get('state') == 'started':
        return {'type': 'read', 'uuid': event.get('command_uuid')}
    return None


def main(path, *command):
    claude = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    threading.Thread(target=feed, args=(path, claude.stdin), daemon=True).start()
    for line in claude.stdout:
        try:
            told = summary(line)
        except ValueError:
            sys.stderr.buffer.write(line)
            continue
        if told:
            print(json.dumps(told), flush=True)
    return claude.wait()


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
