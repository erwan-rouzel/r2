# ADR-0010 — One Unix user per trust zone

Status: ACCEPTED · Not built yet: `r2-private`, the labels on data that crosses ·
Date: 2026-12-14 · Extends [ADR-0001](0001-two-unix-users-and-a-bundle-queue.md)

## Context

Three properties must never meet in one session: untrusted input, private data or secrets, and a way out or a change of
state (the [lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/), the
[agents rule of two](https://ai.meta.com/blog/practical-ai-agent-security/)). Containers keep them apart, but whoever
escapes a container gets what its Unix user holds. Today the work containers of sites and of research run under the user
that also holds the mailbox, the keys and the consent records.

## Decision

A **zone** is a combination of these properties and of whose private data it holds. Each has its own Unix user and
rootless Docker, shared by the powers of that zone.

| User | Holds | Runs |
|---|---|---|
| `r1` | production | the administrator, and the actuator of publications |
| `r2` | mail, threads, consent records, credential, keys | code, and model calls without tools (router, judge); **no session with tools** |
| `r2-online` | nothing private | untrusted input with the web: research, runs of watches |
| `r2-offline` | the sites' working copies | untrusted input without any way out: site editing |
| `r2-private` | the administrator's own data | untrusted input without any way out; created with its first use |

- The relay and the gateway stay under `r2`. A zone reaches them through its own Unix socket, mounted in its containers:
  the socket tells who calls, hence rules and limits per zone.
- **New needs are met by combining zones through the front door, not by a zone with a third property.** A session
  proposes, a person approves what the code shows them, code acts on the approved record.
- Data keeps its label when it crosses: whom it comes from, and whose it is. Private data leaves only as the exact text
  that a person has approved.

Order: `r2-online` first (its input is the whole web), then `r2-offline`.

## Consequences

- The consent record that the publication trusts is written by a user under which no session with tools ever runs.
- Inside a zone, an escape reaches the other threads of that zone.
- A task that mixes private data and the web takes several steps, each approved by hand. Standing approvals are set
  aside for now.
- All zones share the kernel: a kernel flaw crosses them. A stronger sandbox for `r2-online`, on the same machine, is to
  be tried (gVisor, if Chrome keeps its own sandbox inside).
- To try before building: the socket between two rootless Dockers, a forwarder in the images, and the git directory of
  the working copies staying out of reach of `r2-offline`.

## Alternatives set aside

- **One user per power**: more users for no new boundary, since what an escape gains depends on the combination.
- **A single user, containers only**: the present state, accepted while only the admin can ask for research. It limits
  how often a hostile page is read, not what it could reach.
- **A separate machine for the online zone**: a stronger wall, one more server to keep.
