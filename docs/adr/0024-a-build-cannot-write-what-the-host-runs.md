# ADR-0024 — A build cannot write what the host runs

Status: SUPERSEDED by [ADR-0027](0027-every-production-build-is-read-only.md) ·
Date: 2026-12-19 · Amends [ADR-0001](0001-two-unix-users-and-a-bundle-queue.md) · Amended by
[ADR-0026](0026-a-production-build-that-cannot-write-the-repository.md)

## Context

[ADR-0001](0001-two-unix-users-and-a-bundle-queue.md) says that nothing r2 wrote runs on the host: a build happens in a
container without network, and the files of a site that run on the host are listed in `host_executed`, which r2 cannot
change, even with the admin's approval by mail.

The check was made on the commit only. The production build then ran with the whole repository writable, and the build
script is code that a session may have written and the admin approved by mail. Such a build could:

- write a hook or a setting in git's folder, which the owner's git runs a moment later (reset, status, push, with the
  push credentials);
- replace a `host_executed` file, which the step after the build, or a nightly job, then runs on the host;
- replace a tool of `shared_paths`, which other programs of the owner run on the host.

So a change that the commit check refuses could be made by the build instead. Nothing shows that it happened: it was
found by reading the code.

## Decision

- **The production build cannot write git's folder, nor what the host runs.** These are mounted read-only in its
  container: `.git`, and what holds the paths of `host_executed` and `shared_paths`.
- **What is guarded is the whole entry of the repository's root** that holds such a path (`tools/` for
  `tools/indexnow.py`), not the file. Only a mount point resists a rename: with a read-only file deeper down, the build
  renames its folder and makes another one, with its own file in it. Tried in a container: refused for an entry of the
  root, since the root is itself the mount of the repository.
- **A host step runs only if its program was out of reach of the build that has just run.** An entry that did not exist
  before the build, or that is a link, cannot be guarded: the build could have made it, so nothing in it is run, and
  the owner is told.
- **The configuration is refused** if one of these paths is not inside the repository.
- **Once a build is over, the owner's script looks at what it left**, on the host, whether it succeeded or not:
  - a symbolic link that the build made, anywhere in the repository, is removed and reported. A link is refused in a
    commit because the web server would serve the file of the host it points to; a build could make one all the same,
    in any folder that is served;
  - a file that the build changed or made, as git sees it, is reported: a tool of the owner could load it later, such
    as the instructions or the settings that an AI coding session reads in the repository. Git can be asked, since the
    build could not write its folder.

## Consequences

- Invariants 10, 11 and 12 hold against the build too, not only against the commit.
- A build can write nothing in a folder of the root that also holds a file run on the host. Measured on copies of the
  five sites of the reference server: their builds write the output folder, a lock, and one data file under the
  sources; none writes these folders. A site whose build needs to would move its host files to a folder of their own.
- Python does not keep its compiled files for the tools of a guarded folder: it skips them silently.
- A report is a warning in the result of the publication, and in the log of a nightly build, which then ends in error.
- Left open:
  - a link made by a build is served for the few seconds until the build ends;
  - a changed file is reported, not undone, and one that git ignores is not seen. The build script is code, changed
    only on the admin's consent;
  - a file of the repository, which the build reads, can be copied into the pages: the build publishes what it wants
    of the site, as before.
- The preprod build is not concerned: it runs in the offline zone, on a copy that never comes back
  ([ADR-0018](0018-the-offline-zone.md)).

## Alternatives set aside

- **Read-only files, one mount per `host_executed` path**: got around by renaming the folder (above).
- **The whole repository read-only, with the output folder writable**: the right default, but the builds publish by
  renaming folders at the root of the repository, which a mount point forbids. Each site's build would have to change
  first.
- **Only checking after the build**, without the read-only mounts: it comes after the fact, and a git command for it
  would read the very folder the build could have changed.

## When to revisit

When the builds write only their output folder: the repository can then be mounted read-only as a whole, and nothing
is left to report but the links.
