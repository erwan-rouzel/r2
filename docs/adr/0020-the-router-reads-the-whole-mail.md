# ADR-0020 — The router reads the whole mail, forwarded parts included

Status: IMPLEMENTED · Date: 2026-12-15 · Completes [ADR-0012](0012-powers-are-code.md) ·
Completed by [ADR-0022](0022-a-mail-can-concern-several-sites-and-a-former-request.md)

## Context

The choice of a power is also the choice of a zone, hence of its protections. The router, a short call to the model without
tools, reads the whole mail, including what a third party wrote and the sender has forwarded. Such a text could try to have
a site request taken for a web research, and its content would then reach the zone that has the web.

## Decision

The router keeps reading everything. Understanding what a person wants is the model's work, and a forwarded mail often
says what the few words above it do not: which site, which request. The frame does not prevent a wrong choice, it bounds
what it can cost: only what the sender may ask for, the content of that mail alone, nothing published without an agreement.

## Consequences

- A forwarded text that fools the router can bring that one mail into the online zone. The person then receives the answer
  to a research that they did not ask for.

## Alternatives set aside

- **Choosing the power on the sender's own text only**: a rule that understands less than the model does, for a small gain.

To be looked at again with a zone that holds the private data of a person: what would go from there to the web is shown and
approved ([ADR-0010](0010-one-unix-user-per-trust-zone.md)), whatever the router has chosen.
