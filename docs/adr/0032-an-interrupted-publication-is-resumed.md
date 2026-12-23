# ADR-0032 — An interrupted publication is resumed

Status: IMPLEMENTED · Date: 2026-12-21

## Context

A publication moves production to the approved commit, builds, puts the pages online, then pushes and writes its result.
If the server stopped in between, the next run saw that production was no longer on the expected commit, and refused. The
person was told that the site was unchanged, while their commit stayed in production, neither built nor pushed, and would
have gone online with the next nightly build.

## Decision

Before it moves production, r2-promote notes the publication in a file of the site owner: request, former commit, new
commit. The note is removed once the result is written. A request that matches the note, with production on its commit, is
**resumed**: same checks, new build, push.

The note also says when the pages are online. From there on the commit stays, even if the second build fails: that is then
a warning. Before that, a failed build takes production back, as usual.

## Consequences

- Being on the expected commit is not enough to resume. `r2` could otherwise ask again for a commit already in production,
  with an older one as its base, and have production taken back to it if the build failed.
- A container left by the interrupted run is removed before the new build.
- The service may last three hours instead of one: a resumed build must not be stopped in turn.
- A stop during the merge itself can leave uncommitted files. The request then waits, as for any uncommitted work, until
  the owner looks at it.

## Alternatives set aside

- **Always going back to the former commit at the next run**: the pages may already be online, and the commit pushed.
- **Building before moving production**: the build reads the production repository, with its untracked tools, in place.
