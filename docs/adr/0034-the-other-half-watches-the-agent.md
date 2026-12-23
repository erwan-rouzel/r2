# ADR-0034 — The other half tells the admin when the agent is silent

Status: IMPLEMENTED · Date: 2026-12-21 · Uses [ADR-0025](0025-one-command-to-tell-the-admin.md)

## Context

The agent tells the admin of what fails. It cannot tell that it hangs. Its connection to the mailbox had no time limit: a
server that stopped answering would have held it for up to three hours, without a word.

## Decision

- The connection to the mailbox has a time limit of a minute, as sending already had.
- The agent dates a file, `alive`, at each run and while it waits for a session. r2-promote, another process of another
  user, looks at that date each minute. After an hour of silence it tells the admin with `notify.py`, once a day, and tries
  again after an hour if the mail did not leave.

## Consequences

- An hour is well above the ten minutes that the agent stays at most to follow sessions, and the time since the server
  started bounds the silence: neither a long work nor a restart raises an alert.
- The notice leaves by r2's mailbox. If the server is off, the mail provider refuses it, or r2-promote is stopped too,
  nobody is told: only a watch outside the server could do that.

## Alternatives set aside

- **An outside service that expects a regular call**: it covers a server that is off, but needs an account and one more way
  out. It can be added later, without changing the rest.
- **`OnFailure=` of systemd**: a run that hangs has not failed, until its time limit.
