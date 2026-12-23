# ADR-0004 — A credential relay instead of an egress proxy

Status: IMPLEMENTED · Date: 2026-12-13 · Supersedes the egress proxy of the first version ·
Amended by [ADR-0011](0011-one-relay-per-zone-no-server-tool.md)

## Context

A work container runs Claude Code with all permissions, on content that may carry injected instructions. It
needs the Claude API and nothing else. The first version gave the container the credential and a forward proxy
(tinyproxy) that allowed one host. A forward proxy tunnels TLS: it sees a host name, not the request, so it
cannot add a credential. The credential therefore had to live inside the container, readable by whatever ran
there.

## Decision

Replace the proxy by a relay that terminates the request (`agent/relay.py`, about a hundred lines, standard
library only). The work container gets the relay's address as its API base URL and a placeholder credential, on
an internal Docker network with no route to the internet. The relay:

- forwards to one fixed upstream, the Claude API, over verified TLS;
- drops any credential it receives and adds the real one, which only it holds;
- relays only the Messages API (`POST /v1/messages`, `POST /v1/messages/count_tokens`) and refuses the rest;
- refuses to act as a forward proxy, and drops connections that stay silent.

It runs in the work image, read-only, unprivileged, with no capability, and is replaced when the credential
changes.

## Consequences

- No secret at all is left in a work container.
- The egress boundary is now code of this project. It is small, has no dependency, and is tested without Docker
  (`tests/test_relay.py`); the container command lines are tested too (`tests/test_containers.py`).
- A work container can still spend the credential on the Messages API for as long as it runs. Its run time and
  number of turns are bounded.
- Python's `http.server` is not meant for hostile networks. Here the relay is reachable only from the internal
  network, by containers r2 itself started, one request per upstream connection.

## Alternatives set aside

- **tinyproxy, or any forward proxy**: cannot inject a credential (see context).
- **Caddy or nginx as a reverse proxy**: does the same job in a few lines of configuration, with a mature HTTP
  implementation. Set aside for now: one more image to pin and update, a full web server behind a function of
  forty useful lines, and tests that need Docker.
- **A model gateway** (LiteLLM, Envoy AI Gateway): far more than is needed.

## When to revisit

Switch to Caddy or an equivalent if the relay ever has to serve several tenants, be reachable beyond the
internal network, or terminate TLS on the container side.
