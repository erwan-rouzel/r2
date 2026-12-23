# ADR-0036 — r2 reads a new mail itself: it answers, or hands over to a power

Status: IMPLEMENTED · Date: 2026-12-22 · Completes [ADR-0012](0012-powers-are-code.md) and
[ADR-0022](0022-a-mail-can-concern-several-sites-and-a-former-request.md)

## Context

Someone wrote to r2: who are you, what can you do? The router knew two kinds of mail, a site or a research, found neither,
and the code sent its only sentence: "which site is this about?". That sentence did not even name the web research that was
open to this person. No session knew more: the one of a site thought itself a webmaster, the one of a research a
researcher. r2, which people take for one assistant, was nowhere told what it is.

## Decision

- **What r2 knows of itself is in three parts**, put together by the code for the front and for every session:
  - *who it is*: one text, written by hand, the same for everyone and whatever the powers;
  - *its powers*: each one says what it does, how, and what it does not. A power cannot be declared without it. The same
    for everyone: what changes is not what r2 can do, but who may ask for it;
  - *this person*: the powers open to them and those that are not, computed from their role at each mail.
- **The router becomes r2's front.** The same short call, without tool, file or network, reads a mail that no power has
  yet. It now sees these three parts, the conversation, where the requests of the person stand and the notes about them,
  and it either hands the mail over or answers it.
- **When there is something to do, it hands over; its answers never promise.** An answer does nothing by itself.
- **A power receives what the person wrote, as they wrote it**, never what the front said nor a rewording: a text that would
  fool the front cannot write instructions to a session.
- **The code still decides what is possible**: only what the person's role allows, and never a research together with a site.
- **The judge of agreements stays apart.** It is not told who r2 is and does not see the conversation: the one who converses
  does not decide that "ok" means "publish".
- **A session with a way out is not told which sites are the person's**, nor where their other requests stand.

## Consequences

- Conversation is not a power: it has no thread of its own kind, no zone and no effect. The thread takes a power at the first
  mail that needs one, and keeps it.
- A person with a single choice now costs a short call at each new conversation; before, their mail went straight to the
  session.
- r2 says that it has a power that is not open to the person, if asked for it. It does not name the sites, the powers or
  the requests of others.
- The front writes to people. Fooled by a forwarded text, it can mislead by its answer, or put a note about the person or a
  word to the admin, both reported to the admin; as a session already could.
- A general question is answered from memory, and says so; one that depends on current facts goes to the research.
- `bench/front.py` replays such mails with the real model: to be run before a change of the prompts or of the model.

## Alternatives set aside

- **A third power, "conversation"**: one more thing to choose, when choosing and answering take the same understanding.
- **A text written by hand that lists the powers**: wrong at the first change of the configuration.
- **A front with tools, or one session that does everything**: it would read untrusted text, hold private data and have a way
  out, the three that no zone has together ([ADR-0010](0010-one-unix-user-per-trust-zone.md)).
- **Changing the power of a thread on the way**: what a site session has read would enter the zone that has the web. The
  person is invited to write a new mail.
