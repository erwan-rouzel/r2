# ADR-0018 — The offline zone: the session works on a copy, and git never comes back

Status: IMPLEMENTED · Date: 2026-12-15 · Applies [ADR-0010](0010-one-unix-user-per-trust-zone.md), follows
[ADR-0016](0016-the-online-zone.md) ·
Completed by [ADR-0019](0019-one-door-per-zone-and-a-way-back-all-or-nothing.md)

## Context

Site editing still runs under `r2`, the user that holds the mailbox, the credential and the approvals that a publication
trusts. An escape from a site session would reach all of it. [ADR-0010](0010-one-unix-user-per-trust-zone.md) gives these
sessions a user of their own, and left one question open: the git directory of a clone must stay out of reach of the
session, because git runs what its configuration says, and `r2` runs git there.

Sharing the clone between two users, with the right permissions on every file, was the first idea. The online zone has
shown a simpler one: share nothing.

## Decision

Sessions and builds of the sites run under the user `r2-offline`, in its own rootless Docker, held as the online zone is:
no network, gVisor, files in a volume, streams in and out, one `sudo` rule, a memory limit for the whole user.

- **One way out only, the relay**, through a socket of its own, in a folder that holds nothing else. No gateway.
- **`r2` keeps the reference clone.** A session receives a copy of it, with a copy of its git directory, so that it can
  read the history. What it does to that copy of git does not matter: it is never read again.
- **Only plain files come back**, of the working tree alone: no link, no device, nothing named `.git` at any depth, ordinary
  permissions, within limits of number and size. They are put in a new folder, which then takes the place of the former
  one: nothing is ever written through what a session has left. What was refused is told to Claude.
- **`r2` alone runs git**, on its own git directory, as today: the commit, the list of changed files and the diff shown
  before an approval come from there.
- **Builds run in the zone too**, since they run code that a session may have written. The pages come back in the same
  way, then go to the folder behind the preview address.
- In `r2`'s own Docker remain the relay, the gateway, and the short calls without tools (router, judge).
- The probe ([ADR-0017](0017-a-probe-of-the-live-zones.md)) covers the zone from its first deployment.

## What was measured

The five sites of the server (32 to 250 MB), in a temporary Docker:

| | |
|---|---|
| Copy of a site and of its git directory into the zone | 2 to 8 s |
| Return of the working tree | 1 to 7 s |
| Build under gVisor, against the usual runtime | 2 to 14 s more (the longest: 92 s instead of 78) |

None of the sites holds a link or anything else that the way back refuses. A tree trapped on purpose (links to files and
folders, a pipe, git directories hidden deeper or in capitals) loses exactly these.

## Consequences

- No session with tools runs under `r2` any more. An escape from a site session reaches copies of sites, their
  threads, and no approval, mailbox or credential.
- About ten seconds more per request, and the disk space of a copy per thread at work.
- The notes that Claude keeps about a site still come from the session. They come back as text files within limits;
  writing them by code is a separate step.
- Threads under way start a new session, with the reminder of the thread.
- A second user to install, by root, once. The installation script of the online zone is to serve both.
- Two zones share 7.7 GB of memory with other projects: the limit of this one is to be set after measuring a session.

## Alternatives set aside

- **The clone shared between the two users**: no copy, but a file left unreadable or a link followed is enough to
  break it or to open it.
- **No history for the session**: simpler, and Claude would lose what tells it why a page is as it is.
- **The session commits, `r2` fetches**: `r2` would run git on a repository that a session has written.
