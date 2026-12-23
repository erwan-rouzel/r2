# ADR-0006 — No specification document: architecture, decision records and tests

Status: IMPLEMENTED · Date: 2026-12-13

## Context

r2 had a specification that described the process step by step, the formats, the files, a log of what was done
and when. It drifted: within weeks it disagreed with the code on the configuration file name, the polling
period, how DKIM is verified and the number of scenarios. Most of the code is written with an AI coding agent,
for which the code itself is the most precise description of behaviour; keeping a prose copy of it up to date
costs effort and attention on every change and is still wrong the day after.

Some things the code cannot say: why a choice was made, what was set aside, which risks are accepted, and the
guarantees that are an *absence* — "the owner never runs git inside r2's repository" appears nowhere in the code,
precisely because it is something the code does not do.

## Decision

- **No specification.** Behaviour is described by the code and by the tests.
- **[ARCHITECTURE.md](../../ARCHITECTURE.md)**, short and slow to change: components, trust boundaries, threat
  model, invariants and residual risks. Each invariant names the code that enforces it and the test that fails
  if it stops holding, so drift shows up as a red test rather than as a stale paragraph.
- **Decision records** in this directory for the choices that shaped the design. They are historical by nature
  and do not go out of date.
- **The bench is the executable description of the frame**: each scenario is a situation and what the frame must
  let through.

## Consequences

- Reading the invariants and their tests is enough to review the security of a change.
- A newcomer has less prose to read and must read tests to learn exact behaviour.
- An invariant that cannot be tied to a test is a signal: either the test is missing or the invariant is a wish.
