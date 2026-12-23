# Architecture decision records

One file per decision that shaped r2: the context, what was decided, what it costs, and what was set aside.
A record is dated and is not rewritten afterwards; a later decision that changes it gets its own record and
says which one it supersedes or amends. Only its status line is kept up to date.
[ARCHITECTURE.md](../../ARCHITECTURE.md) describes the result.

A record is named `ADR-NNNN`, in its title and wherever it is mentioned. Its status is one of:

- `DRAFT`: being written;
- `PROPOSED`: ready, waits for a decision;
- `ACCEPTED`: decided, not built yet, or not entirely: the status line then says what is missing (`Not built yet: …`);
- `IMPLEMENTED`: decided and built;
- `REFUSED`: decided against, kept for its reasons;
- `SUPERSEDED`: replaced by the record that the status line names.

| # | Decision | Status | Date |
|---|---|---|---|
| [ADR-0001](0001-two-unix-users-and-a-bundle-queue.md) | Two Unix users, and a queue of git bundles between them | IMPLEMENTED | 2026-11-01 |
| [ADR-0002](0002-a-solid-frame-to-give-freedom.md) | A solid frame, to give the model as much freedom as possible | IMPLEMENTED | 2026-12-12 |
| [ADR-0003](0003-consent-bound-to-a-commit.md) | Consent to publish is bound to a commit and read by an isolated judge | IMPLEMENTED | 2026-12-12 |
| [ADR-0004](0004-credential-relay.md) | A credential relay instead of an egress proxy | IMPLEMENTED | 2026-12-13 |
| [ADR-0005](0005-subscription-token-or-api-key.md) | Subscription token or API key, chosen in the configuration | IMPLEMENTED | 2026-12-13 |
| [ADR-0006](0006-no-specification-document.md) | No specification document: architecture, decision records and tests | IMPLEMENTED | 2026-12-13 |
| [ADR-0007](0007-one-gateway-out-to-the-web.md) | Web research goes out through one gateway, which holds the keys | IMPLEMENTED | 2026-12-14 |
| [ADR-0008](0008-sources-declared-by-hand.md) | Sources are declared by hand, one skill each, and the model chooses | IMPLEMENTED | 2026-12-14 |
| [ADR-0009](0009-watches-approved-then-replayed-by-code.md) | A watch is approved once, then replayed by code | IMPLEMENTED | 2026-12-14 |
| [ADR-0010](0010-one-unix-user-per-trust-zone.md) | One Unix user per trust zone | ACCEPTED | 2026-12-14 |
| [ADR-0011](0011-one-relay-per-zone-no-server-tool.md) | One relay per zone, and no tool run by the API provider | IMPLEMENTED | 2026-12-14 |
| [ADR-0012](0012-powers-are-code.md) | A power is code behind one front door, not a profile in the configuration | IMPLEMENTED | 2026-12-14 |
| [ADR-0013](0013-a-mail-reaches-claude-while-it-works.md) | A mail reaches Claude while it works | IMPLEMENTED | 2026-12-15 |
| [ADR-0014](0014-one-way-to-approve-an-effect.md) | One way to approve an effect | IMPLEMENTED | 2026-12-15 |
| [ADR-0015](0015-one-launcher-for-every-session.md) | One launcher for every session, always in the background | IMPLEMENTED | 2026-12-15 |
| [ADR-0016](0016-the-online-zone.md) | The online zone: its own user, no network, a kernel of its own | IMPLEMENTED | 2026-12-15 |
| [ADR-0017](0017-a-probe-of-the-live-zones.md) | A probe checks the live zones after each deployment | IMPLEMENTED | 2026-12-15 |
| [ADR-0018](0018-the-offline-zone.md) | The offline zone: the session works on a copy, and git never comes back | IMPLEMENTED | 2026-12-15 |
| [ADR-0019](0019-one-door-per-zone-and-a-way-back-all-or-nothing.md) | One door per zone, and a way back that is all or nothing | IMPLEMENTED | 2026-12-15 |
| [ADR-0020](0020-the-router-reads-the-whole-mail.md) | The router reads the whole mail, forwarded parts included | IMPLEMENTED | 2026-12-15 |
| [ADR-0021](0021-site-memory-stays-claude-codes-own.md) | The memory of a site stays Claude Code's own | IMPLEMENTED | 2026-12-16 |
| [ADR-0022](0022-a-mail-can-concern-several-sites-and-a-former-request.md) | A mail can concern several sites, and refer to a former request | IMPLEMENTED | 2026-12-16 |
| [ADR-0023](0023-claude-is-told-what-the-person-has-received.md) | Claude is told what the person has received | IMPLEMENTED | 2026-12-17 |
| [ADR-0024](0024-a-build-cannot-write-what-the-host-runs.md) | A build cannot write what the host runs | SUPERSEDED | 2026-12-19 |
| [ADR-0025](0025-one-command-to-tell-the-admin.md) | One command for the server's other programs to tell the admin | IMPLEMENTED | 2026-12-19 |
| [ADR-0026](0026-a-production-build-that-cannot-write-the-repository.md) | A production build that cannot write the repository | IMPLEMENTED | 2026-12-19 |
| [ADR-0027](0027-every-production-build-is-read-only.md) | Every production build is read-only | IMPLEMENTED | 2026-12-19 |
| [ADR-0028](0028-a-mail-counts-for-what-its-signature-covers.md) | A mail counts for what its signature covers | IMPLEMENTED | 2026-12-20 |
| [ADR-0029](0029-a-host-step-loads-only-protected-files.md) | A host step loads only protected files | IMPLEMENTED | 2026-12-20 |
| [ADR-0030](0030-a-notice-can-be-formatted.md) | A notice can be formatted | IMPLEMENTED | 2026-12-20 |
| [ADR-0031](0031-the-owner-trusts-no-name-in-the-queue.md) | The owner trusts no name in the queue | IMPLEMENTED | 2026-12-21 |
| [ADR-0032](0032-an-interrupted-publication-is-resumed.md) | An interrupted publication is resumed | IMPLEMENTED | 2026-12-21 |
| [ADR-0033](0033-names-that-tools-obey-are-code-everywhere.md) | Names that tools obey are code, in any folder | IMPLEMENTED | 2026-12-21 |
| [ADR-0034](0034-the-other-half-watches-the-agent.md) | The other half tells the admin when the agent is silent | IMPLEMENTED | 2026-12-21 |
| [ADR-0035](0035-the-model-is-named-in-the-configuration.md) | The model is named in the configuration, and changes with the images | IMPLEMENTED | 2026-12-21 |
| [ADR-0036](0036-r2-reads-the-mail-itself-and-knows-its-powers.md) | r2 reads a new mail itself: it answers, or hands over to a power | IMPLEMENTED | 2026-12-22 |
| [ADR-0037](0037-a-right-withdrawn-is-withdrawn-everywhere.md) | A right withdrawn is withdrawn from what is under way | IMPLEMENTED | 2026-12-22 |
| [ADR-0038](0038-the-owner-builds-the-image-they-run.md) | The site owner builds the image that they run | IMPLEMENTED | 2026-12-22 |
| [ADR-0039](0039-a-preview-holds-only-what-can-be-published.md) | A preview holds only what can be published | IMPLEMENTED | 2026-12-22 |
| [ADR-0040](0040-modules-where-there-is-a-border.md) | Modules where there is a border, one file for the rest | IMPLEMENTED | 2026-12-22 |
