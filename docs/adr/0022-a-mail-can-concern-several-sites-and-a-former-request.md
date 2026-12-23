# ADR-0022 — A mail can concern several sites, and refer to a former request

Status: IMPLEMENTED · Date: 2026-12-16 · Completes [ADR-0012](0012-powers-are-code.md) and [ADR-0020](0020-the-router-reads-the-whole-mail.md) ·
Completed by [ADR-0036](0036-r2-reads-the-mail-itself-and-knows-its-powers.md)

## Context

A person had a text with an attached file put on one site. Hours later they forwarded the author's answer: it was meant for
another site, do both. The router saw this mail alone and named the two sites; the code accepts one, took two for "not
clear", and asked which site. Had it chosen well, the session would still have had neither the text nor the file: they were
in the first mail, in another thread.

A thread belongs to one site, and each new mail starts from nothing. People do not write that way.

## Decision

- **The router sees the person's recent requests** on the sites they may change: date, site, subject, first words, and where
  each stands, as the script knows it. It may say which one the mail refers to, by its number in that list.
- **It may name several sites.** The mail then opens a thread for each, with its own preview and its own agreement. Each
  session is told of the others and deals with its own site only. A site that has to wait, or fails, does not hold the others.
- **A new thread receives the former request**: the mails the person sent then, and their files, presented as context. Never
  what another session wrote, nor an agreement, a change or a memory.
- **Only between powers without a way out.** A research gets nothing of a former request, and a mail that names both a site
  and a research is not split: the person is asked, as before. The code checks this, whatever the router answers.

## Consequences

- The bound given by ADR-0020, "the content of that mail alone", becomes for a site: that mail and one former request of the same
  person. For a research it stays as it was.
- The router may name a site where the request is already done: the session sees it and says so. One site too many is
  better than one forgotten without a word.
- A wrong choice can open a thread that nobody wanted, or bring a former request in for nothing. Nothing is published without
  an agreement.
- What a person sent about one site can enter the session of another site of theirs. Both are theirs to change.
- A reply stays in its thread, hence on its site: to have the same done elsewhere, the person writes a new mail.
- With a single site to change, nobody asks the router: a new mail does not bring back a former request.

## Alternatives set aside

- **Asking which site, as before**: the person had said it.
- **One session for several sites**: one copy, one preview and one agreement are for one site; it would mix them.
- **Letting a session hand its request over to another site**: more machinery, and too late when the mail itself says it all.
- **Giving the new thread the whole former conversation**: what a session wrote after reading untrusted text would pass from
  one site to another.
