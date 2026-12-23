#!/usr/bin/python3 -I
"""A mail to the admin from r2's mailbox, for the other programs of the server (docs/adr/0025, 0030).

Run as r2 (from the owner's programs: `sudo -n -u r2 python3 -I /opt/r2/agent/notify.py [--markdown] <subject> < text`).
With --markdown, the text is also sent as HTML, made by the agent as for its own mails.
Exit code 1, with the reason, if the mail did not leave: the caller must not take it as sent.
"""
import os
import sys

SUBJECT, TEXT = 200, 100_000        # characters: a notice, not a report


def notify(agent, subject, text, markdown=False):
    """Sends the notice as the agent sends its own alerts. Raises if it cannot be sent."""
    subject = ' '.join(subject.split())[:SUBJECT]       # one line: a header takes no line break
    if not subject or not text.strip():
        raise ValueError('a subject and a text are needed')
    agent.tell_admin(subject, agent.ends_of(text, TEXT), formatted=markdown)


def main():
    args = sys.argv[1:]
    markdown = args[:1] == ['--markdown']
    if markdown:
        del args[0]
    if len(args) != 1:
        sys.exit(__doc__)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import r2agent
    try:
        notify(r2agent, args[0], sys.stdin.read(), markdown)
    except Exception as e:
        sys.exit(f'notify: not sent: {type(e).__name__}: {e}')


if __name__ == '__main__':
    main()
