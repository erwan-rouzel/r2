# ADR-0003 — Consent to publish is bound to a commit and read by an isolated judge

Status: IMPLEMENTED · Date: 2026-12-12 ·
Extended by [ADR-0014](0014-one-way-to-approve-an-effect.md) ·
Completed by [ADR-0028](0028-a-mail-counts-for-what-its-signature-covers.md)

## Context

Publication is the one effect of r2 that the outside world sees. The session that prepares a change has read
untrusted content: the mail, a forwarded message, attachments, the site itself. It can be talked into believing
that the person agreed, or into changing the preprod after the person looked at it.

## Decision

The model may *ask* to publish; the script decides, on facts it established itself. All of these must hold:

1. The turn was triggered by a mail from an authenticated sender, never by an event.
2. That mail replies (`In-Reply-To` or `References`) to a preview mail of the commit. An impostor never
   received that mail and cannot cite its Message-ID.
3. The preprod is exactly the commit of that preview: same `HEAD`, nothing uncommitted. What is published is
   what was shown.
4. If the change touches anything outside the content paths, the sender is the admin. r2-promote checks this
   again on its side.
5. An **isolated judge** reads a clear agreement in the text the sender wrote: a model call with no tool, no
   session and no memory, which sees only facts stated by the script and the sender's own words — not the
   forwarded message below them, nor anything the thread session wrote.

If one condition fails, nothing is published and the reason is given to the model, which can ask again or send
a new preview.

Consent is bound to a commit rather than to one mail: when the same preview was sent twice, a reply to either is
valid, and a reply to the failure notice that followed is a valid "try again".

## Consequences

- A "publish now" inside a forwarded mail, an attachment or a web page never publishes.
- Any change after the preview, even a legitimate rebase on a production that moved, needs a new preview and a
  new agreement.
- The judge is a model and can misread an ambiguous reply. It is one condition among five, it only sees text
  written by the authenticated sender, and every publication is a git commit that can be reverted.
- One more model call per publication.

## Alternatives set aside

- **A code word to type** ("OK-4821"): robust, but r2's users write as they would to a person.
- **The thread session decides alone**: it has read the untrusted content.
- **Keyword matching on the reply** ("ok", "yes"): fails on "ok but change the date first".
