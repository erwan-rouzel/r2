# ADR-0002 — A solid frame, to give the model as much freedom as possible

Status: IMPLEMENTED · Date: 2026-12-12

## Context

The first version drove each thread from the script: states, four kinds of answers expected from the model,
ready-made mails. The model only knew what happened inside its own session.

One day a publication failed for an infrastructure reason. The script sent a ready-made mail, alerted the admin
and reset the thread, without telling the model. To the following replies the model answered, correctly from
where it stood, that there was nothing left to do: the change was made and approved. No reply could publish it
any more. The fix of the day was one more rule in the script. Every unforeseen situation called for one.

## Decision

Split the work by what must be guaranteed and what must be judged.

- **The frame is code and does not depend on the model's judgement**: who is writing, what a container can see
  and reach, what may be published and on whose consent, which files are reserved, where mails go. The frame
  never counts on the model refusing something: an instruction is not a guard.
- **Everything else is the model's**, in the session of the thread. It is told what happens to the thread
  (events, a read-only state file), it chooses an action (`reply`, `propose`, `publish`, `cancel`) and it writes
  the mails, failures included. The script does not judge whether an action is a good idea. It checks that the
  action is allowed and, if not, says why; the model decides what to do next.
- **The instructions describe a goal**, not a list of cases. A wrong behaviour is corrected first by giving the
  model the information it lacked, not by adding a rule.

> The more constraints one imposes, the more one frees one's self of the chains that shackle the spirit.
> — Igor Stravinsky, *Poetics of Music*

## Consequences

- Better models make r2 better without a code change; the frame does not move.
- The frame is small enough to be tested exhaustively without a model: `bench/scenarios.py` scripts the model's
  decisions, including wrong and manipulated ones, and checks what the frame lets through.
- Behaviour is no longer fully predictable from the code. A change of instructions or of model is a change of
  behaviour, checked by replaying threads with the real model (`bench/live.py`).
- Loops are possible in principle (event, action, event): the frame bounds the model's turns per mail and per
  thread without a new mail from a person.

## Alternatives set aside

- **Keep the conduct in the script and add rules**: each rule fixed one situation and left the next one open.
- **Let the model call tools that publish**: the consent to publish would then rest on the session that read
  the untrusted content (see [ADR-0003](0003-consent-bound-to-a-commit.md)).
