# ADR-0017 — A probe checks the live zones after each deployment

Status: IMPLEMENTED · Date: 2026-12-15 · Applies [ADR-0010](0010-one-unix-user-per-trust-zone.md) ·
The offline zone has its own user since [ADR-0018](0018-the-offline-zone.md)

## Context

The tests check the options that r2 gives to Docker. They replace Docker, so they cannot see what these options do on the
server: a network that is not as closed as its name says, a folder whose rights have changed, a runtime that ignores a
limit. Each trial of a zone checked its refusals by hand, once.

## Decision

`agent/probe.py`, run as `r2` at the end of each deployment, tries in each zone what must not be possible.

- **It is confined as a session is**, by the same function (`confinement`), with the same images: what it checks cannot
  drift from what is launched.
- **In a session**: a direct connection, a name resolution, the files and the server tools of the API, a capability, the
  credential. In the online zone, also the server's own and private addresses through the gateway, an undeclared path of
  an API with a key, the kernel, the folder of the sockets.
- **After an escape**: a container without any confinement reads the server's folders as the user of the zone. What
  r2 holds must be closed to it.
- **A refusal must come from the right place, for the right reason.** An address where nobody answers proves nothing, nor
  does a service that is down: the probe also tries what must work, and the gateway now says why it refuses. A check that
  cannot conclude has failed.
- It costs nothing and changes nothing: it names a model that does not exist, sends no mail, writes no thread.

## Consequences

- A deployment takes about half a minute more, and fails loudly. The new version is then already in service: the probe
  looks at the live system, so it cannot run before.
- The checks follow what each zone declares (its network, kernel, sockets, user), so a new zone is probed as it is; the
  probe stops if it is not told which image to use there.
- Not covered yet: what an escape from the offline zone would give. It runs under `r2` itself, so it would give everything
  `r2` holds, until that zone has its own user.

## Alternatives set aside

- **A nightly run, with an alert by mail**: it would also see a change made by hand on the server. Worth adding if one
  happens.
- **Trying real escapes**: what matters here is that the walls are where they should be, not how strong the kernel is.
