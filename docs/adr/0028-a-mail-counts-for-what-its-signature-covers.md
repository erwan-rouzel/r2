# ADR-0028 — A mail counts for what its signature covers

Status: IMPLEMENTED · Date: 2026-12-20 · Completes [ADR-0003](0003-consent-bound-to-a-commit.md) and
[ADR-0014](0014-one-way-to-approve-an-effect.md)

## Context

A sender was authenticated by a valid DKIM signature aligned on the domain of the `From` address. But a signature covers the
headers it lists and no other, and it stays valid when headers are added to the mail. r2 read all of them alike. An audit,
by experiment, found that whoever holds a genuine mail of a sender could send it again to r2 with:

- an `In-Reply-To` of their choice: an "ok, go ahead" written to someone else became the answer to an offer;
- a new `Message-ID`: a mail already handled passed for a new one;
- a second `Content-Type`: the same signed text was cut in another way.

The verifier and Python's mail parser also disagreed on where a header ends: a carriage return alone ends a line for the
second only. A whole unsigned mail, with its own `From`, could be hidden in front of a signed one.

## Decision

A mail is authenticated only if an aligned signature vouches for everything that r2 acts on:

- **Every header that r2 reads is signed if it is there**: `From`, `To`, `Cc`, `Subject`, `Message-ID`, `In-Reply-To`,
  `References`, `Content-Type`. None is given twice.
- **Every other header is dropped** once the mail is authenticated, so that neither r2 nor Python's library can read what
  nobody vouches for. A header that r2 would read one day without adding it to the list would be missing, not forged.
- **The mail was written to r2**: its address is in the signed `To` or `Cc`.
- **It has a `Message-ID`.** Signed, it makes a mail count once: those already handled are kept without limit of time.
- **All the text is signed** (no `l=`), with SHA-256.
- **Headers that hold a carriage return alone are refused** before anything is verified.

A mail that fails is treated as any unauthenticated one: logged with the reason, never answered.

## Consequences

- What someone wrote to another person can no longer be used with r2, and a mail to r2 counts once, as it was written.
- A provider that signs fewer headers cannot be used to write to r2, even a well-known one. It is checked for each sender
  before they are added, with a reply and not only a new mail.
- r2 in hidden copy, or a mail redirected to r2 by a rule, is ignored. Forwarding by hand works: it is a new mail.
- Measured on the reference server: the 51 mails kept with their signature, all from one large provider, replies included,
  meet these rules.
- `Content-Transfer-Encoding` may be unsigned, as some programs' mails have it so: changing it can only garble a mail
  which was written to r2.

## Alternatives set aside

- **Requiring only what an approval rests on** (`In-Reply-To`, `Message-ID`): the rest decides which site a request is about
  and what its text is.
- **A list of providers with their own rules**: it would age, and say less than the signature itself.
- **A maximum age of the signature**: a mail counts once, whatever its age, and r2 must be able to catch up after a stop.
- **Trusting the result written by r2's own provider** (`Authentication-Results`): it says that a signature is valid, not
  that it covers what r2 reads.

## When to revisit

When someone who must write to r2 has a provider that does not sign these headers: an option for that sender, limited to new
requests and never to an approval, would be a decision of its own.
