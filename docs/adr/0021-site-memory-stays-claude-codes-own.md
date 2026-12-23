# ADR-0021 — The memory of a site stays Claude Code's own

Status: IMPLEMENTED · Date: 2026-12-16

## Context

Claude Code keeps notes about a project and reads them again in its next sessions. In r2 a site is a project: what a session
learns about it serves every later thread. The session writes these notes itself, after reading untrusted text. A trapped
note could therefore outlive the mail that caused it, and reach the thread of someone else who looks after the same site.

## Decision

The native mechanism is kept as it is: the model decides what to note, sorts it and corrects it. The code only carries the
folder to the zone and back, one per site, Markdown files only, few and small.

The notes about a person remain written by the code: they follow the person from one site to another, which a memory tied
to a project does not do.

## Consequences

- r2 benefits from the progress of Claude Code's memory without any code of its own.
- A trapped note can mislead a later answer or proposal about that site. The frame bounds it: the session has no access to
  the web, and nothing is published without an agreement.

## Alternatives set aside

- **Notes proposed by the model, written by the code** with their date and origin, and a mail to the admin for each: the
  code cannot tell a trapped note from a good one, and the mails would be a burden for a small gain.
- **Read-only notes**: the sessions would learn nothing from one thread to the next.
