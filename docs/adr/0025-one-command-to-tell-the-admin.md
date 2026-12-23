# ADR-0025 — One command for the server's other programs to tell the admin

Status: IMPLEMENTED · Date: 2026-12-19 · Amended by [ADR-0030](0030-a-notice-can-be-formatted.md)

## Context

The owner of the sites runs other programs on the server: updates, a security watch. They need to tell the admin when
something is wrong. r2 already has a mailbox, and the admin already reads its mails.

These programs first imported the agent's module and called its `send` function. That is a private function of the
agent: its name and arguments change with it, no test covered this use, and a change would have stopped the notices
with only a line in a log that nobody reads. The same lines were copied in each program.

## Decision

- **One command, `agent/notify.py`**, takes a subject as its argument and a text on its standard input, and sends them
  to the admin of the configuration with the agent's own `send`.
- **Nothing else can be chosen**: no other recipient, no attachment, no formatting. The subject is one line and both
  are bounded.
- **It is run as `r2`**, which the owner may do. The password of the mailbox stays with r2.
- **It fails loudly**: a mail that did not leave ends in an error code, with the reason. The caller decides what to do.

## Consequences

- The mails r2 sends are still to the admin or to the authenticated sender of a thread (invariant 18): this adds a
  writer, not a recipient.
- A notice is not written by the model nor checked by the frame: under r2's name, the admin also reads what the
  owner's programs wrote, with texts they took from elsewhere (the title of a published flaw). The subject carries the
  same mark as r2's own alerts.
- A notice belongs to no thread. A reply to it is a new request from the admin, which quotes that text.
- If r2's mailbox or configuration is broken, the notices stop with it. Each program keeps its own log, and should
  send one notice at a fixed pace, whose absence is the signal.
- Nothing in a zone can run it: a session has neither the user `r2` nor the agent's code.

## Alternatives set aside

- **Each program imports the agent and calls `send`**: what was done first (above).
- **A second mailbox for the server**: another password to keep and another sender for the admin to trust.
- **A push notification service**: another account and another channel, for a need that mail covers.

## When to revisit

When a notice should carry an offer that the admin approves by replying ([ADR-0014](0014-one-way-to-approve-an-effect.md)):
it then has to enter r2 as a thread, through the front door, and not only leave it.
