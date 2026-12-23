# ADR-0001 — Two Unix users, and a queue of git bundles between them

Status: IMPLEMENTED · Date: 2026-11-01 ·
Extended by [ADR-0010](0010-one-unix-user-per-trust-zone.md) ·
Amended by [ADR-0027](0027-every-production-build-is-read-only.md) and
[ADR-0031](0031-the-owner-trusts-no-name-in-the-queue.md)

## Context

r2 reads mails written by people, some of them forwarded from third parties, and lets a language model act on
them with a shell. Everything such a session reads is untrusted, and a prompt is not a barrier: sooner or later a
mail will contain instructions the model follows. The websites, their git history, their push credentials and the
other secrets of the server belong to the person who runs them.

## Decision

Two Unix users share the work, and the operating system is the wall between them.

- **r2** owns the mailbox password and runs the model. It has no sudo and no write access to the sites. It works
  on a clone of each site, the preprod, in containers of its own rootless Docker.
- **The site owner** (r1 on the reference server) owns the production repositories and everything else. A small
  script of theirs, r2-promote, is the only thing that changes production.

The only passage from r2 to the owner is a directory where r2 drops a request: a JSON file and a **git bundle**
holding the approved commit. r2-promote reads the bundle as a file. The owner never runs a git command inside a
repository that r2 can write: a `git fetch` from r2's clone would run `git-upload-pack` and whatever that
repository's configuration says, under the owner's identity.

## Consequences

- A fully compromised r2 can at most propose a commit. It still has to pass r2-promote's checks, and nothing it
  wrote runs on the host: every build happens in a container without network.
- The interface between the two halves is narrow enough to test: `tests/test_promote.py`,
  `tests/test_contract.py`.
- Two timers, two logs, two Docker daemons: more to install than a single service.
- The files of a site that run on the host (deployment scripts, anything that needs the network after a build)
  must be listed in `host_executed`; r2 cannot change them, even with the admin's approval by mail.

## Alternatives set aside

- **One user, restricted commands** (allowlist of tools for the model): the list is either too tight to be
  useful or too loose to be safe, and it protects nothing once a build script written by the model runs.
- **A pull request on a forge, merged by hand**: safe, but it turns "answer ok to a mail" into a developer
  workflow, which is what r2 exists to avoid.
- **The owner fetching from r2's repository**: runs r2-controlled git configuration as the owner (see above).
