# ADR-0014 — One way to approve an effect

Status: IMPLEMENTED · Date: 2026-12-15 · Extends [ADR-0003](0003-consent-bound-to-a-commit.md) and
[ADR-0009](0009-watches-approved-then-replayed-by-code.md) ·
Completed by [ADR-0028](0028-a-mail-counts-for-what-its-signature-covers.md)

## Context

Two effects need a person's agreement today: publishing a site and starting a watch. Each has its own code for the same
idea. They have drifted, and the next effects (a calendar event, a draft reply, a booking) would each add a copy of the
part that must be right. A review of both, checked by playing the sequences, found that an agreement can be taken for
another:

- **"Replies to the offer" meant "somewhere below it".** A mail cites all its ancestors. After an offer, a question and
  its answer, "ok great, thanks" given to the answer counted as a reply to the offer. Only the judge stood in the way.
- **The judge was shown text written by the session** (the title of a watch) as a fact established by the script.
- **The judge could be asked again after a no**, on the same mail, as often as the session asked.
- **The preview could change after it was sent.** The folder behind the preview link is writable by the session and
  ignored by git: the commit stayed the one announced, but the page shown could be another.
- A crash between applying an effect and recording it could apply it twice.

## Decision

**An effect is applied only from an *offer* that a person has approved.** The front door owns the offer and its approval. A
power brings what is offered, and the actuator that applies it.

An offer is written by code in the thread: an id, its kind, `what` (everything the actuator will use), the mails that
showed it, its date and its state. A thread has **one open offer at most**: a new one, of any kind, replaces it.

### The rules

`approved(offer, mail)` is the only function that answers yes, and all of these must hold:

1. **A mail**, from an authenticated sender. Never an event, never a session.
2. **A direct reply to a mail that shows this offer.** What counts is the mail it answers, not those further up. So that
   people can talk before they agree, **every mail r2 sends while an offer is open ends with a reminder of it**, written by
   code, and thus shows it too.
3. **From someone who may approve it**: the thread's sender, or the admin when the offer requires it. The role is read when
   the mail arrives, not when the offer was made.
4. **The offer still stands**: open, not older than a thread may wait, and the world has not moved. For a publication, the
   preprod is still that commit **and the preview served is still the one built from it**: only the script's build can
   write it.
5. **The isolated judge reads a clear agreement.** It is shown the terms established by code and the sender's own words,
   nothing written by a session. It is told whether the mail answered was the offer or a later mail with a reminder, where
   a mere "thanks" agrees to nothing.

### Deciding once, applying once

- **One verdict for a mail and an offer, yes or no.** Reading the mail again, or asking again, returns the same one. If the
  judge cannot be asked, the mail waits: no answer is never a yes.
- **The agreement is recorded before acting.** An offer goes from *open* to *approved by this mail*, then *applied*. After
  a crash, it is applied again under the same id, and the actuator does nothing if it already has.
- **If applying fails, the same offer opens again**, and the mail that says so shows it. Trying again takes a new mail:
  the former "ok" is used up.
- **The last word wins.** When several mails arrive together ([ADR-0013](0013-a-mail-reaches-claude-while-it-works.md)), an
  agreement is found in one of them, never assembled from several, and a later mail that does not agree cancels it.
- **The actuator works from `what`, whole**: the recorded commit and not the current state of the working copy, the list
  of pages, the full declaration of the watch. Nothing comes from the session or from a file that it can write.
- Who agreed, in which mail, to what, and the outcome are written in the thread's journal.
- **A refusal is explained to the session**, which can then answer the person, or make the offer again.

### What the mail shows

The terms are computed from `what` by code, with hostile values made inert, in a block of their own after the session's
text. They cover everything the actuator will do: for a watch, this adds the values of the request (hotel, dates, guests).

### The session can hold back, never grant

Each kind of effect declares, in code, how far it reaches and how it is undone. The form of the approval follows:

| Reach | Undone by | Who must agree | The mail | Today |
|---|---|---|---|---|
| the person alone | a reply | the judge | session's text, then the terms | watch |
| public, on what the person owns | a revert | the judge **and** the session | session's text, then the terms | publication |
| a third party, or money | often nothing | the judge **and** the session | **written by code alone** | none |

The session reads what the judge does not see, such as a photo joined to an "ok", so it may hold an effect back. An effect
that declares nothing is treated as the last line.

### What is not an approval

Stopping a watch and cancelling a change remove an effect. They need no offer, but only a mail can ask for them. A
cancelled change is set aside under a git reference, not deleted.

## Consequences

- A new effect gets these rules by construction. It brings `what`, the terms, a check that the world has not moved, and an
  actuator that can be called twice.
- The rules are tested once, against a fake effect, with the sequences that fooled the former code.
- For the person: mails sent while something awaits their agreement end with a reminder, and the offer of a watch is more
  detailed. "Ok, go ahead" works in reply to any of them, and "thanks" no longer risks anything.
- The session can no longer write the folder behind the preview link: it lies outside the clone, and code copies each
  build there. The session still builds in the clone to check its work.
- `r2-promote` still checks what it can by itself. Its trust in the approval becomes solid only when no session with tools
  runs under the user that writes it ([ADR-0010](0010-one-unix-user-per-trust-zone.md)).

## Alternatives set aside

- **A direct reply to the offer only, without reminders**: as safe, but "ok, go ahead" after a question would be refused,
  and the offer sent again each time.
- **Always ask the judge before the session**: every reply to a preview would cost one more call, and a publication would
  rest on a single reading.
- **Always wait for the session to ask**: starting a watch would need a second start of the research container, to say yes
  to something the person has already said.
- **A link to click, or a code to copy**: solid, but a page to host or a chore at each approval. To reconsider as a
  second factor for effects that cannot be undone.
- **Standing approvals**: set aside for now; every effect is approved by hand.
