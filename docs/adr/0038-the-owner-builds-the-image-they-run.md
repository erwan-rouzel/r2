# ADR-0038 — The site owner builds the image that they run

Status: IMPLEMENTED · Date: 2026-12-22 · Extends [ADR-0031](0031-the-owner-trusts-no-name-in-the-queue.md)

## Context

The image of the agent runs in three Dockers: r2's, the offline zone's, and the site owner's, for production builds. It
was built in r2's, then given to the two others. A compromised `r2` could have given the owner another image, which would
have written the pages of the next nightly build without any commit; or an archive with the names of other images, which
the owner's other projects would then have run. Yet a compromised `r2` can at most propose a commit (ADR-0031).

## Decision

The image of the agent is built in the owner's Docker, from the owner's repository, and given to r2 and to the zone.
Nothing is loaded in the owner's Docker from another one. The image of the researches, which the owner does not run, is
still built by r2.

## Alternatives set aside

- **Comparing the images after the copy**: an archive has already put its names in place when it is compared, and what it
  is compared with comes from r2 too.
- **Building it in each Docker**: three builds, and three images that differ.
