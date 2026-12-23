# ADR-0009 — A watch is approved once, then replayed by code

Status: IMPLEMENTED · Date: 2026-12-14 ·
Extended by [ADR-0014](0014-one-way-to-approve-an-effect.md)

## Context

"Tell me when a room frees up" is a lasting effect: something runs for weeks after the session that proposed it, a
session that has read the web.

## Decision

- The model **proposes** a watch as a declaration: one request to a declared API, the values to read, a condition, an
  interval, an end date.
- The script checks it against its limits and adds the exact terms to the mail, the source queried and the host of the
  link included. It starts only if the person replies to **that** mail and the isolated judge reads an agreement in
  their own words ([ADR-0003](0003-consent-bound-to-a-commit.md)). What starts is what was offered, not what the session may
  have written since.
- **Each run is code**, in a short container without secret, with no model call. Text read from the web is made inert
  before it enters an alert.
- Alerts are mails to the person who asked. The end date is mandatory; a plain reply stops it.

## Consequences

- A run costs nothing but the API call, so it can be frequent.
- Only what an API answers as data can be watched, not a page.

## Alternatives set aside

- **The model run again at each check**: costly, and a session with tools that nobody reads.
- **Push notifications**: one more way out, for no gain over a mail.
- **Any address chosen by the session**: it would let a page choose what the server polls for weeks.
