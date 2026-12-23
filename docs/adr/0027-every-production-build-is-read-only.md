# ADR-0027 — Every production build is read-only

Status: IMPLEMENTED · Date: 2026-12-19 · Supersedes [ADR-0024](0024-a-build-cannot-write-what-the-host-runs.md) · Amends
[ADR-0026](0026-a-production-build-that-cannot-write-the-repository.md) · Amended by
[ADR-0029](0029-a-host-step-loads-only-protected-files.md)

## Context

[ADR-0026](0026-a-production-build-that-cannot-write-the-repository.md) gave a site the choice: a build that cannot
write its repository, or the build of [ADR-0024](0024-a-build-cannot-write-what-the-host-runs.md), which writes all of
it but a few folders, and is looked at afterwards. The second one was there for the sites whose build script had not been
changed yet. All of them have been.

Two modes are two sets of guarantees to describe and to test, and a site declared without the setting would get the
weaker one without anybody choosing it.

## Decision

- **The build of ADR-0026 is the only one.** The setting `read_only_build` is gone. So are the folders guarded one by
  one, the search for links and changed files after a build, and the warnings about them.
- **What ADR-0024 decided and still holds is held this way:**
  - git's folder and what the host runs are out of reach of a build because the whole repository is;
  - what is written for a build (pages, kept paths, lock) shares no entry of the repository's root with them: the
    configuration is refused otherwise, and so is a path that is not inside the repository;
  - a host step runs only if its program, once links are followed, is a file of `host_executed`: a link that leads to
    the pages a build wrote, or out of the repository, is refused. There is no need any more to know which entries
    existed before the build: it can make none. The owner is still told of a step that is refused.
- **Once the pages are online, what goes wrong is a warning**: a host step that is refused or cannot be run, the rebuild
  of another site. The commit stays. Taking it back, as for a failed build, would leave production behind its pages.
- **Git must ignore the two folders where the pages are swapped**, or the build is refused: one left by a build that was
  killed would show as uncommitted work, and every publication would wait.

## Consequences

- A build command must write its pages in the folder named by `R2_OUTPUT`. One that ignores it fails, at its first
  build, with the site unchanged: a plain `hugo` has to be told where to write.
- The invariants about builds have one wording, without "if the site has asked".
- The way a build script runs by hand or in the preprod, where it publishes its pages itself, does not change.

## Alternatives set aside

- **Keeping the setting, true by default**: the weaker build would stay, with its code and its tests, for no site.
- **Refusing a configuration that still has the setting**: with the weaker build gone, the setting can only be useless,
  not dangerous.
