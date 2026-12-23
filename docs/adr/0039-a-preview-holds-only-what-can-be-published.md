# ADR-0039 — A preview holds only what can be published

Status: IMPLEMENTED · Date: 2026-12-22 · Extends [ADR-0003](0003-consent-bound-to-a-commit.md) and
[ADR-0014](0014-one-way-to-approve-an-effect.md)

## Context

A person approves the pages they see, and a commit is published. A build also reads files that git ignores: data that a
script regenerates, processed images. A session could write there, on purpose or not. The preview then showed what
production would not, no list of files said so, and what was left there reached the next thread of the site.

## Decision

- **Before each preview, what git ignores is taken from production again.** Only the files that the configuration of the
  site names (`generated_paths`, `build_scratch`) are kept, in production's version; any other ignored file is removed.
- The same is done when a thread takes the preprod, and when it gives it back.

## Consequences

- A session that needs a new data file has to commit it, or ask for its script to run in production.
- Processed images are taken from the repository of production, where the builds of ADR-0026 no longer put any: the
  newer ones are processed again by the build of each preview.

## Alternatives set aside

- **Building from a fresh clone of the commit**: the same result, but every preview would start without the images
  already processed, which takes minutes on some sites.
