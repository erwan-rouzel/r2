# ADR-0033 — Names that tools obey are code, in any folder

Status: IMPLEMENTED · Date: 2026-12-21 · Extends [ADR-0003](0003-consent-bound-to-a-commit.md)

## Context

What is outside the content paths is code, and needs the admin's consent. Content was judged by its folder alone. Yet some
files act from any folder: an AI coding session of the owner, which has far more rights than r2, reads the `CLAUDE.md` or
`.claude/` of the folders it works in, and git applies a `.gitattributes` wherever it is. A correspondent could have
published the first with their own consent. The second could make git call a text "binary", which emptied the notice of
new external domains.

## Decision

- **A closed list of names is code at any depth**, whatever their case: `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`,
  `.claude`, `.mcp.json`, `.gitattributes`, `.gitignore`, `.gitmodules`. Both halves hold it, and a test compares them.
- **The notices do not depend on the change they describe.** The file list and the diff of code ignore the attributes of
  the repository. New domains are searched in every file as text, except for media, fonts, documents and archives, whose
  metadata name many domains.

## Consequences

- The admin can still approve such a file: they see it listed as code, with its diff.
- The list follows the tools the owner uses, and must be completed with them.
- A domain written in a file named as an image is not reported. The notice informs, it does not block (residual risks).

## Alternatives set aside

- **Refusing these names altogether**: the admin may have a good reason to change a `.gitignore` by mail.
- **The list in the configuration**: a site has no reason to differ, and an omission would be silent.
