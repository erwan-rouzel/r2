# Security policy

r2 is built around one rule: security comes from construction, never from the model refusing a request.
[ARCHITECTURE.md](ARCHITECTURE.md) states the threat model, the invariants the code enforces, the test that
covers each of them, and the risks that are knowingly left open.

## Reporting a vulnerability

Please report privately, through GitHub: **Security → Report a vulnerability** on this repository
(private vulnerability reporting). Do not open a public issue for a security problem.

A useful report says which invariant of ARCHITECTURE.md is broken (or which one is missing), and how:
a mail, a file name, a repository content, a configuration. A failing test is the best possible report.

This is a personal project, maintained on personal time: there is no guaranteed response time and no bounty.

## Scope

In scope: anything that lets a mail, an attachment, a website content or a compromised work container

- publish to production without the consent described in ARCHITECTURE.md,
- run code on the host, outside a container,
- read the Claude credential, the mailbox password, an API key or the data of another zone,
- reach a network destination that its zone does not allow: the Claude Messages API for site editing, the public web for
  research.

Out of scope: what ARCHITECTURE.md lists as residual risks, the security of the mail provider and of the
senders' mail accounts, and the way a server is set up (docs/deployment.md describes one).

## Supported versions

Only the latest released version receives fixes.
