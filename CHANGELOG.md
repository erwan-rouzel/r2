# Changelog

Notable changes of each published version. The format follows [Keep a Changelog](https://keepachangelog.com/).

## [0.1.0] — 2026-12-23

First public version: an assistant driven by e-mail, with two powers, website editing and web research.

- Mail agent (`agent/r2agent.py`): senders authenticated by a DKIM signature that covers what is read of the mail, threads,
  several sites in one mail, mails that reach Claude while it works.
- Approvals: every effect is an offer shown by mail, bound to what will be applied, and read by an isolated judge.
- Website editing: Claude Code on a copy of the site, a preview behind a private link, publication of the exact commit.
- Web research: a browser and web APIs through a gateway (`agent/gateway.py`) that holds the keys and limits their use;
  watches approved once, then run by code.
- Zones: each kind of session under its own Unix user, without network, on gVisor, with its own relay to the Claude API
  (`agent/relay.py`). The Claude credential never enters a session. Subscription token or API key.
- Promotion (`promote/r2promote.py`): run by the site owner; checks the approved commit again, builds it in a container
  without network that cannot write the repository, publishes.
- A probe (`agent/probe.py`) that tries on the live system what each zone must refuse.
- Tests without Docker or network (`tests/`), a bench of the frame (`bench/scenarios.py`) and a live bench with the real
  model (`bench/live.py`).
