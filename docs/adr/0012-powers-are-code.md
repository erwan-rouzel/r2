# ADR-0012 — A power is code behind one front door, not a profile in the configuration

Status: IMPLEMENTED · Date: 2026-12-14 ·
Amended by [ADR-0040](0040-modules-where-there-is-a-border.md) ·
Completed by [ADR-0020](0020-the-router-reads-the-whole-mail.md) ·
Completed by [ADR-0022](0022-a-mail-can-concern-several-sites-and-a-former-request.md) ·
Completed by [ADR-0036](0036-r2-reads-the-mail-itself-and-knows-its-powers.md)

## Context

Site editing came first and web research was added beside it, with its own branches in shared code. A third power
must be a module, not new branches. The first idea was a profile in the configuration file: image, network, mounts.

## Decision

- **What r2 can do for a person is called a *power*.** A power is conferred by a role, confined to a zone, and never
  enough on its own to leak or to act without consent. "Capability" was the first word: it already names Linux
  privileges, dropped from every container here, and an access-control model. "Skill" names Claude Code's own.
- **The front door** owns what every power needs: mail, authentication, roles, threads, sending, the isolated
  judge, approvals, the hardened launcher.
- **A power** owns its role, its container, how a request starts, is followed and ends, and its effects. It
  is declared in code. Each thread carries the power that handles it.
- **The router** picks a power and its target among what the sender's role allows, so a fooled router can at worst
  pick something else they may ask for.
- **The configuration holds instances and policy** (sites, APIs, roles, limits), never mounts or networks: a typing
  mistake there must not be able to break an invariant.
- A test asserts that no power combines untrusted input, private data and a way out.

## Consequences

- Adding a power takes code and a review, on purpose.
- The bench plays the powers side by side: what one approves or receives must never act on another.
- Files are split only when a third power comes: two cases are too few to freeze an abstraction.

## Alternatives set aside

- **Powers as configuration**: flexible, and the invariant would depend on a file that no test reviews.
- **One agent program per power**: duplicates the mail, consent and thread handling, the parts that must be right.
