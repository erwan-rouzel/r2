# ADR-0019 — One door per zone, and a way back that is all or nothing

Status: IMPLEMENTED · Date: 2026-12-15 · Completes [ADR-0018](0018-the-offline-zone.md), amends
[ADR-0016](0016-the-online-zone.md) and [ADR-0011](0011-one-relay-per-zone-no-server-tool.md)

## Context

Writing the offline zone raised four questions that [ADR-0018](0018-the-offline-zone.md) had left open: what remains under
`r2`, how two zones reach their services without meeting, what an incomplete return means, and when it takes place.

## Decision

- **Three places to run.** `front` is `r2`'s own Docker: the services, and the short calls to the model without any tool
  (router, judge). `offline` and `online` are the zones, each with its user. No session with tools has a place in `front`.
- **One door per zone**: a folder of sockets that only `r2` and the user of the zone can enter, with the services of that
  zone and no other. A site session that escapes must not find the gateway to the web: it would then hold the
  third property. The probe tries the doors of the other zones.
- **Three relays**, one per place. Only that of the online zone lets a web search through.
- **The return is all or nothing.** The copy replaces the clone, so a file that is missing would become a deletion. An
  incomplete stream changes nothing and is read again later; beyond the limits, nothing is taken and Claude is told. A
  link or a device in the place of a file of the site does not delete it: the former file stays.
- **It takes place as soon as nothing of the session runs, before any decision**, whatever the end: an answer, a
  failure, a container that has disappeared. The thread records that a copy is out, before the session starts: after a
  crash, its work is neither lost nor taken twice. The clone must not have moved meanwhile.
- **What is built is what `r2` holds** after the return, from a fresh copy, never what the session has left in its own.
- **The copy lasts one turn.** Claude's own session stays in the zone, in a volume of the thread.

## Consequences

- All the code that looks at the clone (previews, consent, commits) is unchanged: it finds the work there, as before.
- The two zones are installed by the same script, and a third one would be.
- The volume of a thread is kept, as its Claude session was: small, and without limit of time.

## Alternatives set aside

- **One folder for all the sockets, opened to both users**: one permission away from giving the web to the sites.
- **Taking the changed files only**: lighter, but the list would come from the session.
