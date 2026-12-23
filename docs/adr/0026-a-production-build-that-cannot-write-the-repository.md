# ADR-0026 — A production build that cannot write the repository

Status: IMPLEMENTED · Date: 2026-12-19 · Amends [ADR-0024](0024-a-build-cannot-write-what-the-host-runs.md) ·
Amended by [ADR-0027](0027-every-production-build-is-read-only.md)

## Context

[ADR-0024](0024-a-build-cannot-write-what-the-host-runs.md) keeps a production build from writing git's folder and what the
host runs. It left three things open, which all come from the same fact, that the build still writes the repository:

- a symbolic link that the build makes is served by the web server until the build ends, and removed afterwards;
- a file that the build changes elsewhere in the repository is reported, not undone, and not seen if git ignores it;
- the build publishes its pages itself, by renaming folders at the root of the repository: the owner's script comes
  after the fact.

ADR-0024 named the way out, and what stood in the way: the builds of the sites published by renaming folders, which a
read-only repository forbids.

## Decision

A site can ask for a **read-only build** (`read_only_build`). Its production build then sees the whole repository
read-only, and no longer publishes:

- **The build writes its pages in an empty folder, named by `R2_OUTPUT`.** The folder is made by the owner's script
  next to the one that is served, on the same disk.
- **The owner's script puts the pages online**, once the build has succeeded and the folder holds only plain files and
  folders. It gives them the rights of plain pages first, whatever the build gave: a closed folder is opened and looked
  into. A symbolic link or a pipe, at any depth: the whole build is refused, the pages that are online stay, and a
  publication is taken back as for any failed build. So it is for a build that makes the owner's script fail.
- **What a build keeps from one run to the next** is named in the configuration (`build_scratch`: a cache of processed
  images, a data file computed before the pages). Each is held outside the repository, in the owner's cache, and
  mounted writable at its place in the repository. A file must be in the repository, ignored by git: what is kept
  starts as that copy.
- **Neither the output folder nor a kept path may share an entry of the repository's root with what the host runs**
  (`host_executed`, `shared_paths`, git's folder): the configuration is refused otherwise. A host step still runs only
  from such an entry, as in ADR-0024.
- **None of what the build writes is inside another** (output folder, kept paths, lock): a build would otherwise
  prepare, in what it keeps, the place where the next mount is made, and have a folder of its choice mounted writable.
  What is kept is checked again to be where it should, before each build.
- **The site's own lock is held** (`build_lock`) from the start of the build until the pages are in place, when the
  site has one: a build run by hand, which takes the same lock, waits instead of replacing the pages at the same time.
  The owner's script waits for such a build fifteen minutes, as long as that build waits itself, then gives up: every
  publication is behind this one.
- **A build that does not end is removed by name** before anything else is done. Stopping the client alone would leave
  the container writing.

The build of ADR-0024 stays for a site that has not asked: a site joins when its build script no longer publishes itself.

## Consequences

- For a site with a read-only build, nothing is left of what ADR-0024 left open: a link is never served, and no file of
  the repository can be changed, ignored by git or not. There is nothing to look for after the build.
- The build script of a site has two ways to run, which it tells apart by `R2_OUTPUT`: under the owner's script, and
  by hand or in the preprod, where it publishes itself as before. A fault in the first way alone is not seen in the
  preview. It is seen at publication, which fails and leaves the site as it was.
- A site's build script must be changed before the site joins, and a kept path that is a file must be written in
  place, not replaced: it is a mount point.
- What is kept between builds is written by a build and read by the next ones, in their containers only. A build could
  spoil it for the next one. It holds no program that the host runs, and it can be deleted: it is rebuilt.
- The repository holds a copy of the kept paths that production no longer updates (the one a build by hand uses).
- The pages are still replaced by two renames: for an instant the served folder does not exist, as before.
- Measured on the reference server: the builds of five sites, changed this way, give the same pages as before, file for
  file, apart from the time stamps that a build writes. A hostile build tried on a copy could not write the repository,
  and each of its attempts to put a link or a pipe online, in a closed folder too, was refused with the site unchanged.

## Alternatives set aside

- **Mounting the kept paths from the repository itself**: one copy instead of two, but a build would still write the
  repository, in places that a build by hand reads afterwards on the host.
- **Mounting the empty folder in the place of the served one**, so that a plain build command needs no variable: the
  build scripts at hand remove and rename that folder, which a mount point forbids, so they had to change anyway; a
  variable says plainly which way the script is run.
- **Building on a copy of the repository**: nothing to change in the sites, but a copy of several gigabytes at each
  build for the larger ones.
- **Removing the links and serving the rest**, as ADR-0024 does: the build has shown what it is, and nothing is online yet.

## When to revisit

When no site is left with the build of ADR-0024: its code, and the look at what a build left, can go.
