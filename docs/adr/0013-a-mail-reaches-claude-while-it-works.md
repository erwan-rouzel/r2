# ADR-0013 — A mail reaches Claude while it works

Status: IMPLEMENTED · See [ADR-0015](0015-one-launcher-for-every-session.md) · Date: 2026-12-15

## Context

A mail that arrives while Claude works waits until the end, which can take half an hour for a research. At a keyboard,
Claude Code queues a prompt typed during the work, or takes it at once when interrupted. "Stop and give me what you
have" should work the same way by mail.

## Decision

- Sessions run with streamed input (`--input-format stream-json`): the host appends the mail to a file that the
  container only reads.
- **The mail is queued at once; if Claude has not read it after two minutes, the turn is interrupted.** There is no
  classification of the mail: Claude reads it and decides.
- It applies to every power, which means that every turn runs in the background.
- Only the thread's own correspondent, authenticated, can write to a running session. Consent to publish stays tied to
  the one mail that replies to the preview.

## Consequences

- Tried with the real Claude Code: a queued mail is read as soon as the running command ends, but only after a sub-agent
  has finished; an interruption is answered within seconds, and loses what the sub-agent had not reported.
- The host must close the input when there is nothing left to say, since the process no longer ends by itself.

## Alternatives set aside

- **A judge that detects "stop"**: a special case for one of the many things a person may write meanwhile.
- **Interrupting at every mail**: loses work for a mere addition.
