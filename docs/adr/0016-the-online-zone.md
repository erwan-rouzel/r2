# ADR-0016 — The online zone: its own user, no network, a kernel of its own

Status: IMPLEMENTED · Date: 2026-12-15 · Applies [ADR-0010](0010-one-unix-user-per-trust-zone.md) ·
Amended by [ADR-0019](0019-one-door-per-zone-and-a-way-back-all-or-nothing.md)

## Context

[ADR-0010](0010-one-unix-user-per-trust-zone.md) decided that research leaves the user that holds the mailbox, the keys and the
consent records, and left open how: two rootless Dockers do not share networks, and all containers share the kernel.
Each unknown was tried between two real users of the server.

## Decision

Sessions of the online zone, and the runs of watches, run under the user `r2-online`, in its own rootless Docker.

- **No network at all** (`--network none`). The relay and the gateway stay under `r2` and listen on Unix sockets, in a
  folder that only the group of the zone can enter. In the container, a small program opens two local ports that lead to
  these sockets. The session has no interface to scan and no name resolution.
- **gVisor runs the container** (`runsc`, its default mode). The session talks to a kernel written in a memory-safe
  language, not to the server's. Chrome keeps its own sandbox inside it, with the seccomp profile already in use.
- **No folder is shared.** The session's files live in a volume of the zone's Docker. Attachments go in as a stream, files
  come out as a stream, of which only plain files are taken: never a link, a folder or a device. Mails are written by
  `r2` in a file of the container that the session can read and not write.
- **`r2` drives the zone, never the reverse**: one `sudo` rule lets `r2` run one fixed program, installed by root, which is
  the zone's `docker` command. `r2-online` has no right over `r2`, no secret, no mailbox, no key.
- gVisor is installed by root at a fixed version, checked by its published checksum.
- **Memory is limited for the whole user**, by systemd. Under gVisor and without root, Docker's limit of a container is
  not enforced: one limited to 300 MB took 900.

## What was measured

| | Usual runtime | gVisor | gVisor with KVM |
|---|---|---|---|
| Four sites opened in Chrome by Claude | 24 s | 37 s | 44 s |
| Memory taken from the server | 0.8 GB | 0.9 GB | 0.9 GB |
| Chrome's own sandbox | yes | yes | yes |

Reading pages, web search, the browser, mails during the work and the refusals of the gateway all work through the sockets.

## Consequences

- An escape from a research container meets a second kernel first, then a user that owns nothing but other researches.
- Pages with much script are about half slower; most of the time of a research is spent elsewhere.
- One more Docker to keep: its images take 2.3 GB, and are updated with those of `r2`.
- Installing it takes root once. A research begun before starts a new session, with the reminder of its thread.
- What r2 owned and anyone on the server could read (clones, site memories, publication requests, the configuration) is
  closed to others: a new user is one more reader.
- The zone has no limit on disk: a session can fill the server's. To watch.
- The sessions of the zone share its memory: one that takes too much can end another, never the server's other work.

## Alternatives set aside

- **A folder shared between the two users**: simpler, but its rights must be right on every file, and a link planted by the
  session would be followed by `r2`.
- **gVisor with KVM**: no faster here, and it needs a right on a device.
- **A virtual machine per session**: a stronger wall still, with an image and a memory of its own to manage on a small
  server.
- **gVisor alone, under `r2`**: one wall instead of two, and the consent records on the wrong side of it.
