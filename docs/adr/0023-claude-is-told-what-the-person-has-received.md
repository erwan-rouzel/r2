# ADR-0023 — Claude is told what the person has received

Status: IMPLEMENTED · Date: 2026-12-17

## Context

A session writes its answer, then the script checks it, builds, and sends. The script also writes some mails by itself: a
technical problem, an alert of a watch, a publication that is live. The session only knew what it had written. When the
script failed between the answer and the mail, the session believed that its preview had been sent, and later wrote "here
is the preview again" to someone who had never received one.

## Decision

A session is told, with the next message it receives, what its correspondent has really received:

- every mail of the thread that the session did not write, quoted;
- an answer of its own that was not sent, or a mail of the person that had no answer.

The rule sits in the one function that replies in a thread, and applies by default: the code that sends what a session
wrote says so, and everything else is told. The script gives the facts, the session chooses its words.

Three limits:

- the keys of the preview links are removed, as everywhere;
- what is told at once is bounded, and the latest facts win: a watch can send many alerts before anyone answers;
- before a thread has a power, nothing is told. The question "which site is this about?" names the sites of the person, and
  the thread may then go to the research zone, which has a way out.

## Consequences

- A new mail written by the code is covered without thinking of it.
- A fact can be told twice to a session that replaces a lost one: it also receives the latest exchanges.
- If the machine stops between a sending and its record, the session may not know of that mail.

## Alternatives set aside

- **An instruction** ("do not say again"): it treats one sentence, and the session still lacks the fact.
- **The whole history at each turn**: the session already has its own; this would repeat it at each mail.
- **An event written by hand at each place that sends a mail**: this was the case, and two places had been forgotten.
