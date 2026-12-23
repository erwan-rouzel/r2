# ADR-0040 — Modules where there is a border, one file for the rest

Status: IMPLEMENTED · Date: 2026-12-22 · Amends [ADR-0012](0012-powers-are-code.md)

## Context

The agent was one file of 4,100 lines. Its functions were short and in sections, but nothing held the sections apart:
any function could call any other. The code that reads what anybody can send could not be reviewed alone, and a power
was an interface on paper only.

## Decision

- **A part leaves `r2agent.py` when it has a border that can be stated, and tested**, not because the file is long:
  - `mail_in`: reads hostile input and returns facts about a mail. It decides nothing else.
  - `containers`: the zones and what confines a container. It knows neither the threads nor the powers.
  - `research` and `watches`: a power, in files of its own.
  - `base`: the configuration, the folders, the log, a few tools without state.
- **A module never imports `r2agent`.** A power gets what it needs of the frame through `frame`, a short list of
  functions that `r2agent.py` fills in when it starts.
- **`tests/test_modules.py` lists what each module may import.** A new dependency is added there, on purpose.
- **Threads, sessions, approvals and site editing stay together.** They change together, and separating them would only
  turn calls into imports in both directions.

## Consequences

- The next power is written in its own file, as `research` is, with `frame` as all it sees of the agent.
- These borders are for the reader and the reviewer. They are not a protection: the modules run in one process, as one
  user. What must hold against an attacker is still held by the Unix users and the zones.
- The agent runs isolated (`python3 -I`), which leaves its own folder out of the import path: `r2agent.py` adds it. That
  folder belongs to the site owner, and r2 cannot write in it.

## Alternatives set aside

- **One file**: simple to deploy and to search, but no border could be checked.
- **A module per section**, ten or more: most would import each other.

## When to revisit

When site editing changes without the frame, or the reverse: it would then become a power in its own file.
