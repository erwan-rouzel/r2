# ADR-0029 — A host step loads only protected files

Status: IMPLEMENTED · Date: 2026-12-20 · Amends [ADR-0027](0027-every-production-build-is-read-only.md)

## Context

A step after a publication (`post_publish`) runs on the host, as the owner of the sites. It was run if its program was a file
of `host_executed`, which r2 can never change. But an interpreter loads more than the file it is given: `python3
tools/ping.py` looks for its modules in `tools/` first. With `tools/ping.py` alone protected, a commit that adds
`tools/json.py` would have its code run on the host. Found by a review of the code; the reference server runs its steps with
`python3 -I`, which does not look there.

## Decision

A step is run only if, besides its program, what it loads by itself is out of r2's reach:

- the whole folder of the program is in `host_executed`, whatever the interpreter;
- or it is run by `python3 -I`, which loads nothing from the folder of the program, nor from the environment.

A step that is neither is refused, and the admin is told, as for an unprotected program.

## Consequences

- `host_executed: [deploy/]` is enough for any program in it. A file protected alone has to be a Python program run with
  `-I`.
- What a program reads or runs by its own code stays its author's concern: a protected program that runs an unprotected one
  gives it the host.
- The programs that the owner runs otherwise, such as a nightly job, are not checked by r2: the same rule is theirs to
  follow.

## Alternatives set aside

- **Protecting the folder of each program of `host_executed` by itself**: it would reserve, without saying so, files that a
  site wants r2 to change.
- **Running the steps from a folder outside the repository**: Python looks in the folder of the program, not in the current
  one.
