# ADR-0005 — Subscription token or API key, chosen in the configuration

Status: IMPLEMENTED · Date: 2026-12-13

## Context

Claude Code can authenticate with a long-lived token tied to a personal subscription (`claude setup-token`) or
with a Claude API key. The first suits one person automating their own work. Whether it may be used once other people write to r2, as
site owners will, depends on Anthropic's terms, which the author has only read through secondary sources and
which change: read them at the source before choosing. An API key is the conservative choice.

## Decision

`claude.auth` in the configuration is `subscription` or `api_key`, and `claude.credential_file` holds the
matching secret. Only the relay reads it ([ADR-0004](0004-credential-relay.md)); it sends `Authorization: Bearer`
or `x-api-key` accordingly, and the work containers get a placeholder under the matching variable name.

The documentation presents the API key as the default. The subscription token is described as an option for
the personal use of one's own plan.

## Consequences

- Switching is two lines of configuration and no code.
- The reminder before the yearly expiry applies to subscription tokens only.
- The API key path is covered by tests of the relay and of the container command lines, but has not been run
  against the live API by the author, who uses a subscription token.
