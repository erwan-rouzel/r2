# ADR-0015 — One launcher for every session, always in the background

Status: IMPLEMENTED · Date: 2026-12-15 · Applies [ADR-0012](0012-powers-are-code.md) and
[ADR-0013](0013-a-mail-reaches-claude-while-it-works.md)

## Context

A site session ran while the agent waited for it: up to half an hour during which no other mail was read. A research ran in
the background, with its own code to start, follow, retry and give up. A mail can only reach a session at work if every
session runs in the background, and the second launcher had already drifted from the first.

## Decision

- **One launcher starts, follows and ends the sessions of every power.** A power declares its zone, its image, its mounts
  and its instructions; it receives the answer, and may say why it is refused, which starts another round.
- **The zone decides the network, the relay and the tools**, not the power: the network and the web tools of a container
  cannot be chosen one without the other. A test asserts that no zone combines untrusted input, private data and a way
  out.
- A small program in the container (`agent/session.py`) feeds Claude Code from a file that the host appends to and that
  the container only reads, and prints what the host needs: which messages were read, and the answers.
- **An answer counts when every message sent has been read**, so that an answer written before the last mail is not taken
  for the reply to it.
- **The container is stopped before the code acts on an answer.** The session shares the working copy with the code that
  checks, commits and builds it: nothing of the session may still run at that moment. A refused action starts a new
  container on the same session.
- The state of a session is written in the thread before anything depends on it. Stopped at any point, the agent takes it
  up again from the container's output; a mail is removed from the inbox once its thread has it.
- **At its time limit, a session is asked for what it has**, by a message and an interruption, and is stopped three
  minutes later.
- **What cannot start or go on waits in its thread**, whatever the reason and the power: no place left (two sessions at
  work by default), a quota, an overload, a refused credential, a container that does not start. It is tried again after
  one, two, four, eight, then every ten minutes, for six hours; a new mail in the thread is a reason to try at once. What
  waits takes no place.
- While a session works, the agent stays and looks at it every few seconds, and reads the mailbox several times a minute.

## Consequences

- A long work on a site no longer holds the mails of the others.
- The text of a mail no longer appears on a command line.
- The agent may run for ten minutes in a row: installing a new version waits for it.
- If the agent stops between sending a reply and recording it, the reply can be sent twice. An effect cannot
  ([ADR-0014](0014-one-way-to-approve-an-effect.md)).

## Alternatives set aside

- **Keeping the session alive between two rounds**: saves two seconds, and leaves what it started running while the code
  checks its work.
- **A permanent service instead of a timer**: no minute to wait, but a process to supervise, and a state in memory to
  lose.
- **The Agent SDK in the agent itself**: the model's process would leave its container.
