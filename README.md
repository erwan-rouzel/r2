# r2 — change a website by writing a mail

[![Tests](https://github.com/erwan-rouzel/r2/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/erwan-rouzel/r2/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/erwan-rouzel/r2?color=informational)](https://github.com/erwan-rouzel/r2/releases)
[![Python: 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)](#tests)
[![Agent: Claude Code](https://img.shields.io/badge/agent-Claude%20Code-D97757)](#how-it-works)
[![Sandbox: gVisor](https://img.shields.io/badge/sandbox-gVisor-darkgreen)](#security-by-design)
[![Decisions: ADR](https://img.shields.io/badge/decisions-ADR-555)](docs/adr/README.md)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-green)](LICENSE)

> The more constraints one imposes, the more one frees one's self of the chains that shackle the spirit.
> — Igor Stravinsky, *Poetics of Music*

r2 is an AI assistant you write to, as you would to a webmaster. It prepares the change with Claude Code, sends
you a preview, and publishes only after you answer "ok".

**It has no administration interface and listens on no port: everything goes through its mailbox.** There is no login
page to attack and no API to scan ([what this brings, and what it does not](#no-door-open-to-the-internet)).

It is also a worked example of **security by design for an AI agent**. A language model with a shell reads mails
from the outside world, so nothing in r2 relies on the model refusing a request. A small frame of code decides
who is writing, what a container can see and reach, and what may be published on whose consent. Inside that
frame, the model is free: it leads the conversation, decides what to do and writes the mails.

*A solid frame, to give as much freedom as possible.*

- [ARCHITECTURE.md](ARCHITECTURE.md): components, threat model, the invariants with the test behind each one,
  and the risks left open.
- [Decision records](docs/adr/README.md): why it is built this way, and what was set aside.
- [SECURITY.md](SECURITY.md): how to report a vulnerability. [CONTRIBUTING.md](CONTRIBUTING.md): how to take part.

## What it is like to use

You write in your own words and your own language. There is no keyword and no code to type.

| Mail | What r2 does |
|---|---|
| "On the club's site, add this date to the March workshop" | Changes the page and sends a preview to approve |
| A photo or a Word file attached | Converts it and places it in the page |
| A mail from someone else, forwarded as is | Handles the third party's request; what you add above it takes precedence |
| "ok", in reply to the preview | Publishes, then confirms with the links |
| "Actually, make it the 14th" | Corrects and sends a new preview |
| "Undo yesterday's change" | Prepares the rollback, to approve like anything else |

A simple request takes two mails on each side: request, preview, "ok", "it's live". The preview mail shows the
change itself, before and after, so it can be approved from a phone.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture.dark.svg">
  <img alt="Architecture of r2: a front door, zones under users of their own, one door of services per zone, the owner of the sites" src="docs/diagrams/architecture.light.svg">
</picture>

Several Unix users share the work, and the operating system is the wall between them.

- **r2** reads the mails, keeps the approvals and the credentials, and runs code. It cannot write to the sites, and calls
  the model only without tools, to route a mail or to read an agreement.
- **The zones** run Claude Code, each under a user that owns nothing else, on gVisor and without network: `r2-offline`
  edits a copy of a site and has no way out; `r2-online` does web research and has no private data. Each reaches its
  services, a relay to the Claude API first of all, through a door of its own: a session never sees a credential. A third
  zone, for the private data of the admin, is planned (dashed in the diagram).
- **The site owner** owns the sites. Their script, r2-promote, takes an approved commit, checks it, rebuilds the
  site in a container without network, then publishes. It never runs, outside a container, a file r2 could have
  changed.

The passage from one to the other is a file (a git bundle) dropped in a queue: the owner never runs a command
inside r2's directories.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/mail-flow.dark.svg">
  <img alt="A request, from the mail to the publication" src="docs/diagrams/mail-flow.light.svg">
</picture>

## Security by design

### The principles it follows

No one knows yet how to make a model reliably refuse an instruction hidden in what it reads. r2 therefore starts from
what a session *can* do, not from what it is asked to do. Two published rules serve as its reference:

- **The [lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)** (Simon Willison): an agent that
  combines untrusted content, private data and a way to communicate outside can be led to leak that data.
- **The [Agents Rule of Two](https://ai.meta.com/blog/practical-ai-agent-security/)** (Meta) extends it to actions: of
  untrusted input, sensitive access, and changing state or communicating outside, a session gets two at most, or a
  person supervises it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/principles.dark.svg">
  <img alt="Untrusted input, private data and a way out: each zone of r2 has two at most. A task that needs all three takes several steps: a session proposes, a person approves, code acts" src="docs/diagrams/principles.light.svg">
</picture>

Each zone lacks one of the three: `r2-offline` has no way out but the Claude API, `r2-online` no private data but the
request itself. These rules are a starting point, not a proof of safety. r2 adds its own:

| Principle | In r2 |
|---|---|
| An instruction is not a guard | What must hold is code; the prompts only describe a goal ([ADR-0002](docs/adr/0002-a-solid-frame-to-give-freedom.md)) |
| Least privilege, held by the operating system | One Unix user per trust zone, and no credential in a session ([ADR-0010](docs/adr/0010-one-unix-user-per-trust-zone.md), [ADR-0004](docs/adr/0004-credential-relay.md)) |
| A person approves an exact effect, not an intention | The "ok" is bound to what the mail showed ([ADR-0003](docs/adr/0003-consent-bound-to-a-commit.md), [ADR-0014](docs/adr/0014-one-way-to-approve-an-effect.md)) |
| Assume the session is turned, and verify | Tests script a manipulated model; a probe tries the live zones after each deployment ([ADR-0017](docs/adr/0017-a-probe-of-the-live-zones.md)) |
| Say what is not covered | The [residual risks](ARCHITECTURE.md#residual-risks) are written down |

### No door open to the internet

r2 is a client only: it opens the connections, to its mailbox (IMAP and SMTP over TLS), to the Claude API and to the web.
Nothing on the internet can open one to r2.

| What does not exist | What this removes |
|---|---|
| A listening port | Port scans find nothing of r2, and a flaw that needs to reach a network service has no service to reach |
| An administration page, an API, a webhook | No password to guess, no session to steal, no forgotten endpoint, no web framework to keep patched |
| Remote configuration | Rights and settings change on the server only, never by mail |

What remains is one narrow entry, the mail. Anyone can send one, but without a valid DKIM signature and a sender on the
allowlist, the model never reads it.

This reduces the attack surface; it does not make it zero. The code that reads mails handles hostile input, and it, its
libraries, Docker and the kernel still need their security updates. The mail accounts, of r2 and of the people it
obeys, become what must be protected first, with two-step verification. And the web server that shows the sites is
exposed like any other, but it is not part of r2 and gives no access to it.

### The barrier against each risk

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/security.dark.svg">
  <img alt="Risks and the barrier against each" src="docs/diagrams/security.light.svg">
</picture>

### What the code enforces

A few of the properties that hold whatever the model decides:

- **Authenticated senders only.** A valid DKIM signature aligned on the sender's domain, which covers what r2
  reads of the mail, and an allowlist. Anything else is logged and never answered.
- **No secret in a session, and only the way out of its zone.** Credentials stay in the services. Site editing reaches
  the Claude API and nothing else; web research, the web through a gateway. Builds have no network at all.
- **Consent is bound to a commit.** Publishing requires a reply, from the authenticated sender, to the preview of
  the exact commit in preprod, in which an isolated judge (a model call with no tool, no session, no memory) reads
  a clear agreement. A "publish now" inside a forwarded mail or a web page never counts.
- **Nothing the model writes runs on the host.** Files that do run on the host are reserved: r2 cannot change
  them, under any name, even with the admin's approval by mail.
- **Technical changes need the admin.** Outside the content paths, the preview mail shows the diff and only the
  admin's "ok" publishes; the owner's side checks it again.

[ARCHITECTURE.md](ARCHITECTURE.md) lists all of them, each with the function that enforces it and the tests that
fail if it stops holding, and then the residual risks.

## Repository

| Path | Content |
|---|---|
| `agent/r2agent.py` | The mail agent: threads, sessions, approvals, site editing, outgoing mails |
| `agent/mail_in.py` | Incoming mail: fetch, authentication of the sender, what they wrote themselves |
| `agent/containers.py` | The zones, and what confines every container |
| `agent/research.py`, `agent/watches.py` | Web research, and the watches it can propose |
| `agent/base.py`, `agent/frame.py` | What every part uses; what the frame gives to a power in its own file |
| `agent/relay.py` | The credential relay: the way to the model, the only way out of site editing |
| `agent/gateway.py` | The gateway of web research: the way to the web, and the keys of the web APIs |
| `agent/session.py`, `agent/bridge.py` | What runs next to Claude in a container: its messages in and out, the way to its services |
| `agent/skills/` | The skills given to a web research |
| `agent/notify.py` | Notices to the admin, for the other programs of the owner |
| `agent/probe.py` | Checks on the live system, after each deployment, that each zone refuses what it must |
| `agent/prompts/` | The instructions given to the model: a goal and the frame, not a list of cases |
| `agent/r2history.py` | What happened in a thread, for the operator |
| `promote/r2promote.py` | Publication of approved commits and nightly builds, run by the site owner |
| `config/r2.example.yaml` | Mailbox, senders and their sites, sites, limits |
| `tests/` | Unit and contract tests: no Docker, no network, no model |
| `bench/` | `scenarios.py`: whole threads against the frame, with scripted model decisions. `live.py`: threads replayed with the real model |
| `image/` | Images of the work containers: one for the sites, one for web research |
| `systemd/`, `deploy.sh` | Timers and deployment script of the reference server: an example, not an installer |
| `bricks/` | Narrow services a site can use, such as a contact-form mail relay |
| `docs/` | Decision records, diagrams, deployment, operations |

## Tests

```sh
pip install -r requirements.txt ruff
./check.sh                                 # all the tests, the bench and the lint, at the same time (CI, deploy.sh)
python3 -m unittest discover -s tests      # authentication, containers, relay, promotion, contract, docs
python3 bench/scenarios.py                 # the frame, on scripted threads
```

They need Python 3.12 or later, git and openssl, and take a few minutes at most. (Python 3.11
is refused: its email library damages long Message-IDs, which the consent to publish relies on.) The bench scripts the
model's decisions, including wrong and manipulated ones, and checks what the frame lets through: it is the part
of r2 that must hold whatever the model is.

`bench/live.py` replays threads with the real model, in real containers. It is run before any change of the
instructions or of the model, because either is a change of behaviour.

## Running it

r2 was built for one server and runs there in production. The core is configurable
([`config/r2.example.yaml`](config/r2.example.yaml)): sites, branch, build command, host steps, senders, identity
of the assistant, subscription token or API key. The deployment is not packaged:
[docs/deployment.md](docs/deployment.md) describes how the reference server is set up (a dedicated Unix user,
rootless Docker for each user, a private preview address per site, two timers), and
[docs/operations.md](docs/operations.md) how it is run.

A site needs to be a git repository with a build command that works without network. The examples use Hugo.

On authentication to Claude: the configuration accepts an API key or a subscription token
([ADR-0005](docs/adr/0005-subscription-token-or-api-key.md)). The API key path is covered by tests, but has not been run
against the live API yet. Check Anthropic's terms for your use.

## Roadmap

Two powers are built, website editing and web research, behind an assistant that knows what it is, what it can do and for
whom. The direction is one assistant in front of several
powers, each in its own confinement, under [the same principles](#the-principles-it-follows). What is planned, not built yet, is at the end of [ARCHITECTURE.md](ARCHITECTURE.md#evolution).

## License

[Apache License 2.0](LICENSE). Copyright 2026 Erwan Rouzel.
