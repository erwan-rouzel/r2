# ADR-0007 — Web research goes out through one gateway, which holds the keys

Status: IMPLEMENTED · Date: 2026-12-14 ·
Amended by [ADR-0016](0016-the-online-zone.md)

## Context

Web research needs what site editing is denied: the open web, a browser, web APIs with a key. Any page read may carry
instructions for the model, which has a shell in its container. Putting the keys and an open network in that container
would let one page take both.

## Decision

- The research container sits on an internal network. Its only way to the web is a **gateway** outside it
  (`agent/gateway.py`): a forward proxy that refuses private networks, the metadata address and the server's own
  addresses, connects to the address it has checked, and logs each request.
- **Keys stay in the gateway.** An API with a key is reached at a path of the gateway, which adds the key, accepts only
  declared methods and paths, caps the calls per day, and masks the key in the answers.
- **Nothing private is mounted**: no site, no other thread, no note about the person.
- The browser keeps Chrome's own sandbox, by a seccomp profile that allows the calls it needs, never `--no-sandbox`.
- **Anti-bot protections are not worked around.** A site that refuses the robot is reported as unread, with a link
  already filled in for the person to open.

## Consequences

- A steered session can leak what the person wrote in the request, and nothing else. Accepted while only the admin may
  ask; to decide again before opening research to others.
- Research cannot read the sites hosted on the same server.
- Prices and availabilities behind anti-bot protections are out of reach unless an official API or connector gives them.

## Alternatives set aside

- **An open network with a firewall**: filters addresses, cannot hold a key or cap its use.
- **Keys in the container, with instructions not to show them**: an instruction is not a barrier.
- **Residential proxies, captcha solving, a disguised browser**: a site's refusal is an answer, and the address that
  would be blacklisted also serves the websites.
