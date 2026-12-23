# ADR-0030 — A notice can be formatted

Status: IMPLEMENTED · Date: 2026-12-20 · Amends [ADR-0025](0025-one-command-to-tell-the-admin.md)

## Context

ADR-0025 gave the owner's programs one command to write to the admin, without any formatting. That suits an alert of a
few lines. A notice with several parts (what happened, where, an excerpt of a text) is hard to read that way.

## Decision

`agent/notify.py` takes an option, `--markdown`. The text is then read as Markdown and sent both as it is and as HTML,
by the same function as r2's own mails. Without the option, nothing changes.

The program gives Markdown, never HTML: raw HTML is shown as text, links lead only to web and mail addresses, and no
image is loaded.

## Consequences

- The rest of ADR-0025 holds: the admin alone, no attachment, a bounded subject and text, a failure that is told.
- A text taken from elsewhere can now format itself and show a link under other words. The program that quotes one has to
  set it apart (a quotation), or send its notice without the option.

## Alternatives set aside

- **Formatting every notice**: the existing programs write plain text, whose signs Markdown would misread.
- **Letting the program give HTML**: r2's mailbox would send a page that nothing checked.
