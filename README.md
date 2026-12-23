# r2 — change a website by writing a mail

> The more constraints one imposes, the more one frees one's self of the chains that shackle the spirit.
> — Igor Stravinsky, *Poetics of Music*

r2 is an AI assistant you write to, as you would to a webmaster. It prepares the change with Claude Code, sends
you a preview, and publishes only after you answer "ok". It has no administration interface and listens on no
port: everything goes through its mailbox.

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

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/security.dark.svg">
  <img alt="Risks and the barrier against each" src="docs/diagrams/security.light.svg">
</picture>

A few of the properties the code enforces whatever the model decides:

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
powers, each in its own confinement, under one rule: no power combines untrusted input, private data or secrets,
and an open network. What is planned, not built yet, is at the end of [ARCHITECTURE.md](ARCHITECTURE.md#evolution).

## License

[Apache License 2.0](LICENSE). Copyright 2026 Erwan Rouzel.
