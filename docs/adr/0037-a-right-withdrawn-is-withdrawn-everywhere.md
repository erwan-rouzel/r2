# ADR-0037 — A right withdrawn is withdrawn from what is under way

Status: IMPLEMENTED · Date: 2026-12-22 · Amends [ADR-0012](0012-powers-are-code.md)

## Context

What a person may ask for was checked when a thread began, when r2's front chose a power. A thread keeps its power, and
can be answered months later. So a person whose site or whose access to research had been taken away in the configuration
could go on in a former thread, and even publish the preview that was waiting there. A watch went on, and wrote to them,
until its last day.

## Decision

- **The right is checked at each mail.** A mail that answers a thread whose power or site its sender may no longer ask
  for is dealt with as a new mail: r2's front reads it, with what is still open to them. What had been decided for a mail
  that waits is decided again if a right was withdrawn meanwhile.
- **A watch checks it at each run**, and stops for a person who left the configuration, or may no longer ask for a
  research.

## Consequences

- Taking a line out of the configuration is enough, at the next mail or the next run. A session at work ends its turn.
- The preprod held by such a thread is released when the thread expires, as for a person who no longer answers.

## Alternatives set aside

- **Closing the threads when the configuration changes**: it takes a memory of the former configuration, and a mistake in
  the file would close threads for good.
