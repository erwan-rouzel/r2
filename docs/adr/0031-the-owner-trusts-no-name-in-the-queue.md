# ADR-0031 — The owner trusts no name in the queue

Status: IMPLEMENTED · Date: 2026-12-21 · Amends [ADR-0001](0001-two-unix-users-and-a-bundle-queue.md)

## Context

The results of publications are in a folder that belongs to the site owner, but the folder above it belongs to `r2`.
Whoever takes over the user `r2` could move that folder away and put another one, or a link, under the same name. The
owner's script then wrote its result through a link prepared there, over any file of the owner. The result quotes file
names that `r2` chooses: over a file that a shell reads, such as `.bashrc`, that is a command run as the owner. This was
reproduced on a copy. No session runs as `r2`, so a mail alone could not do it, but ADR-0001 promises that a fully
compromised `r2` can at most propose a commit.

## Decision

r2-promote judges what it finds in the queue by what it is, not by its name.

- **Results**: the folder is opened once per run, without following a link. It must belong to the owner, and nobody else
  may write in it. Every file is then created anew inside this open folder, never through its path. Otherwise nothing is
  published, and the admin is told.
- **Requests**: only plain files of a bounded size are read, never a link nor a pipe. The bundle is copied to a file of
  the owner first, so that it cannot change between two readings.

## Consequences

- Nothing moves on the server and no right changes: the check holds whoever owns the folder above.
- `r2` can still stop publications by removing the folder. It always could, by asking for none.
- A folder of results that its group can write is refused: the installation sets it to mode 750.

## Alternatives set aside

- **A queue whose parent folder belongs to root**: sound, but it rests on an installation step that nothing checks at
  each run, and an existing server has to be changed by its administrator. It can be added, as a second barrier.
