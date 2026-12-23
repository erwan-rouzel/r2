"""Incoming mail: takes it from the mailbox, authenticates its sender, and reads what they wrote.

Everything here handles what anybody can send. It returns facts about a mail (who vouches for it, their own words, the
files), and decides nothing else.
"""
import email
import email.policy
import email.utils
import html
import imaplib
import mimetypes
import os
import re
import ssl
import time
from email.message import EmailMessage

import dkim

from base import CONF, DRY, INBOX, MAILBOX, NAME, THREADS, load_json, log, mask, preview_keys, save_json, secret

TAKEN = f'{THREADS}/mailbox.json'    # the last mail taken from the mailbox


def verified_tls():
    """For the mailbox: imaplib and smtplib check neither the certificate nor the name of the server by themselves."""
    return ssl.create_default_context()


def fetch_mail():
    """Fetches the mails that arrived since the last one taken, by their number in the mailbox, and stores them in
    _inbox. Their "read" mark means nothing here: someone who opens the mailbox must not make a mail disappear. It only
    serves for a mailbox never seen before, or numbered anew (UIDVALIDITY)."""
    M = imaplib.IMAP4_SSL(MAILBOX['imap_host'], ssl_context=verified_tls(), timeout=60)
    M.login(MAILBOX['address'], secret(MAILBOX['password_file']))
    M.select('INBOX')
    numbering, after = M.response('UIDVALIDITY')[1][0].decode(), int(M.response('UIDNEXT')[1][0])
    taken = load_json(TAKEN, {})
    first_time = taken.get('numbering') != numbering
    if not first_time and after == taken['last'] + 1:
        M.logout()
        return
    unread = uids(M, 'UNSEEN')
    new = [uid for uid in (unread if first_time else uids(M, 'UID', f'{taken["last"] + 1}:{after - 1}')) if uid < after]
    for uid in new:
        _, msg = M.uid('fetch', str(uid), '(BODY.PEEK[])')
        if msg and msg[0]:                    # else: deleted in the meantime
            path = f'{INBOX}/{time.time_ns()}-{uid}.eml'
            with open(path + '.tmp', 'wb') as f:
                f.write(msg[0][1])
            os.replace(path + '.tmp', path)
            log('fetched', os.path.basename(path), '' if uid in unread else '(marked as read, but not by r2)')
            M.uid('store', str(uid), '+FLAGS', '(\\Seen)')
        if not first_time:
            save_json(TAKEN, {'numbering': numbering, 'last': uid})          # once it is stored: never lost
    if first_time or not new:
        save_json(TAKEN, {'numbering': numbering, 'last': after - 1})
    M.logout()


def uids(M, *criteria):
    _, data = M.uid('search', None, *criteria)
    return sorted(int(x) for x in (data[0] or b'').split())


def ambiguous_headers(raw):
    """Headers that dkimpy and Python do not cut in the same way: what one verifies would not be what the other reads. A
    carriage return alone, where only Python ends a line, could hide an unsigned From in front of a signed mail; and a
    line that is no header ("From x: ...", which dkimpy leaves out) starts the text for Python."""
    headers = re.split(rb'\r?\n\r?\n', raw, maxsplit=1)[0]
    return re.search(rb'\r(?!\n)', headers) is not None \
        or not all(re.match(rb'[!-9;-~]+:|[ \t]', line) for line in headers.split(b'\n'))


# The headers that r2 acts on (docs/adr/0028): whoever holds a signed mail can add to it any header that its signature
# does not cover. UNSIGNED may go without: changing it can only garble the text.
SIGNED = ('from', 'to', 'cc', 'subject', 'message-id', 'in-reply-to', 'references', 'content-type')
UNSIGNED = ('content-transfer-encoding',)


def not_vouched(msg, d):
    """Why a signature that dkimpy has verified (d) does not vouch for what r2 reads of this mail, or None."""
    names, tags = [k.lower() for k in msg.keys()], d.signature_fields
    twice = [h for h in SIGNED + UNSIGNED if names.count(h) > 1]
    if twice:
        return f'given twice: {", ".join(twice)}'
    if b'l' in tags:
        return 'only a part of the text is signed (l=)'
    if not tags[b'a'].endswith(b'-sha256'):
        return 'signed with an algorithm that is no longer safe'
    unsigned = [h for h in SIGNED if h in names and h.encode() not in d.include_headers]
    if unsigned:
        return f'not signed: {", ".join(unsigned)}'
    if not (msg.get('Message-ID') or '').strip():          # what tells a mail already handled
        return 'no Message-ID'
    to = email.utils.getaddresses(msg.get_all('To', []) + msg.get_all('Cc', []))
    if MAILBOX['address'].lower() not in [a.lower() for _, a in to]:
        return f'not written to {NAME}'
    return None


def accepted(addr, msg):
    """This sender, once msg holds only what r2 acts on (docs/adr/0028). The dry run does it too: what the bench reads
    is what production reads."""
    for name in {k.lower() for k in msg.keys()}.difference(SIGNED, UNSIGNED):
        del msg[name]
    return addr, None


def authenticated_sender(raw, msg):
    """Address of the sender if a valid DKIM signature is aligned with its domain and covers what r2 reads of the mail,
    otherwise None and the reason. Every other header is then removed from msg: what nobody vouches for is not there to
    be read, by r2 or by Python's library."""
    if ambiguous_headers(raw):
        return None, 'headers that can be read in two ways'
    froms = msg.get_all('From') or []
    addrs = email.utils.getaddresses(froms)
    if len(froms) != 1 or len(addrs) != 1 or '@' not in addrs[0][1]:
        return None, 'From missing or multiple'
    addr = addrs[0][1].lower()
    if DRY:
        return accepted(addr, msg)
    domain = addr.rpartition('@')[2]
    nsig, short = len(msg.get_all('DKIM-Signature') or []), []
    for i in range(nsig):
        try:
            d = dkim.DKIM(raw)
            if not d.verify(idx=i):
                continue
            sd = d.domain.decode().lower()
            if domain != sd and not domain.endswith('.' + sd):
                continue
            why = not_vouched(msg, d)
            if why:
                short.append(why)
                continue
            return accepted(addr, msg)
        except Exception as e:      # unreadable signature: try the next one
            log('dkim', i, type(e).__name__, e)
    if short:
        return None, f'the DKIM signature of {domain} is valid, but not enough: {"; ".join(short)}'
    return None, f'no valid DKIM signature for {domain} ({nsig} signature(s))'


# Where a forwarded message begins, as the usual mail programs write it.
FORWARDED = re.compile(r"(?im)^[ \t\xa0]*(-{2,}\s*(forwarded message|message transf[ée]r[ée])\s*-{2,}"
                       r"|(begin forwarded message|d[ée]but du message (transf[ée]r[ée]|r[ée]exp[ée]di[ée]))\s*:)")
FORWARDED_HTML = re.compile(FORWARDED.pattern.replace('^', '(^|>)', 1))


def without_quotes(s):
    """HTML without its quotes, those that hold others included, with a mark in the place of each. Returns it, and what
    follows a quote that nothing ends: None if there is none."""
    out, depth, last = [], 0, 0
    for m in re.finditer(r'(?i)<(/?)blockquote\b[^>]*>', s):
        if not depth:
            out.append(s[last:m.start()])
        if not m[1]:
            out.append('' if depth else '\n> (quoted text)\n')
        elif depth == 1:
            out.append('\n')                      # an empty line: the quote ends here (unquoted)
        depth, last = max(0, depth - 1) if m[1] else depth + 1, m.end()
    if depth:
        return ''.join(out), s[last:]
    return ''.join(out) + s[last:], None


def readable_entities(s):
    """HTML whose entities are decoded, save those that would write markup (<, >, &) and those inside a tag: decoded,
    <&#47;blockquote> would end a quote. Mail on an iPhone writes "transféré&nbsp;:", which hides from FORWARDED_HTML
    where the forwarded message begins."""
    def decoded(m):
        char = html.unescape(m[0])
        return m[0] if m[0][0] == '<' or set(char) & set('<>&') else char
    return re.sub(r'<[^>]*>|&#?\w+;', decoded, s)


def html_to_text(s):
    s = readable_entities(re.sub(r'(?is)<(script|style).*?</\1>', '', s))
    s = re.sub(r'(?i)<br\s*/?>|</p>|</div>|</li>', '\n', s)
    marker = FORWARDED_HTML.search(s)            # below it, a quote is part of what is forwarded
    head, unended = without_quotes(s[:marker.end(1)] if marker else s)
    if marker and unended is None:               # the marker is not in a quote itself
        s = f'{head}\n{s[marker.end(1):]}'       # on its line: own_text finds it
    else:
        s, unended = without_quotes(s)
        if unended is not None:                  # on a line that touches the quote: not taken for the person's word
            s += f'(quote without an end) {unended}'
    return html.unescape(re.sub(r'<[^>]+>', '', s))


# The mail that Outlook puts under an answer, or forwards: nothing marks it but its first lines.
OUTLOOK = re.compile(r"(?im)^(?:(?:_{5,}|-{3,}[ \t]*(?:Original Message|Message d'origine)[ \t]*-*)[ \t]*\n"
                     r"(?:[ \t]*\n){0,3})?[ \t\xa0*]*(?:De|From)[ \t\xa0*]*:.*\n"
                     r"(?:.*\n){0,3}?[ \t\xa0*]*(?:Envoy[ée]|Sent|Date)[ \t\xa0*]*:.*\n"
                     r"(?:.*\n){0,40}?[ \t\xa0*]*(?:Objet|Subject)[ \t\xa0*]*:")
ORIGINAL = re.compile(r"(?i)-{3,}\s*(Original Message|Message d'origine)")
ATTRIBUTION = re.compile(r'(?i)(écrit|wrote|<[^<>@\s]+@[^<>\s]+>)\s*:?\s*$')
BELOW = '[written below the quoted mail:]'
CUT = '[the quoted mail that follows is cut, with anything they wrote inside it]'


def unquoted(text):
    """A reply without the mail that it quotes nor the signature: what the person wrote above, or else wholly below;
    then, marked, the rest: between the quoted lines, or below too. A bad mail program can leave there a piece of what
    it quotes, on a line that touches a quoted one: it is read, but gives no consent (judge_consent). Returns the text,
    whether something was quoted, and whether the reading stopped at a quote that nothing marks."""
    parts, quoting, end = [[]], False, None
    for line in text.split('\n'):
        quote, end = line.lstrip().startswith('>'), ORIGINAL.match(line)
        if not quote and not end:
            parts[-1].append(line)
        elif not quoting:
            while parts[-1] and (not parts[-1][-1].strip() or ATTRIBUTION.search(parts[-1][-1])):
                parts[-1].pop()
            parts.append([])
        quoting = quote
        if end:
            break
    apart = parts[-1][:1] and not parts[-1][0].strip()          # an empty line after the quote
    own, *rest = ['\n'.join(p[:p.index('-- ')] if '-- ' in p else p).strip() for p in parts]
    if not own and rest and apart:
        own = rest.pop()
    return below(own, *rest), len(parts) > 1, bool(end)


def below(own, *texts):
    """The person's own text, then, marked, what gives no consent (BELOW)."""
    texts = '\n'.join(filter(None, texts))
    return f'{own}\n\n{BELOW}\n{texts}'.strip() if texts else own


def content(part):
    """The text of a part, whatever the encoding it claims."""
    try:
        return part.get_content()
    except LookupError:
        return (part.get_payload(decode=True) or b'').decode('utf-8', 'replace')


def part_text(part):
    text = content(part)
    if part.get_content_type() == 'text/html':
        text = html_to_text(text)
    return mask(text.replace('\r\n', '\n'))


def new_text(msg):
    """What the user sends: their own text, without the quote of the previous mail or their signature, and the whole of
    the message they forward, whose quotes tell what it is about. No key of a private preprod link, even quoted."""
    text, *more = texts_of(msg) or ['']
    marker = FORWARDED.search(text)
    own, forwarded = (text[:marker.start()], text[marker.start():]) if marker else (text, '')
    answer, outlook_reply = bool(references(msg)), False
    if outlook := OUTLOOK.search(own):
        own = text[:outlook.start()]
        outlook_reply = answer and not re.match(r'(?i)\s*(tr|fwd?|wg|rv)\s*:', str(msg.get('Subject') or ''))
        forwarded = '' if outlook_reply else f'---------- Forwarded message ----------\n{text[outlook.start():]}'
    own, quoted_, cut = unquoted(own)
    if quoted_:
        forwarded = ''                            # a message forwarded earlier in the conversation
    if more:
        if forwarded:
            forwarded = '\n'.join([forwarded, *more])
        else:
            more = [unquoted(x)[0] for x in more]
            own = below(own, *more) if answer else '\n\n'.join(filter(None, [own, *more]))
    if cut or outlook_reply:
        own = f'{own}\n\n{CUT}'
    return f'{own}\n{forwarded.strip()}'.strip()


def texts_of(msg):
    """The texts of a mail, in order: one, or several when files stand between them (multipart/mixed)."""
    found = []
    for part in msg.get_payload() if msg.get_content_type() == 'multipart/mixed' and msg.is_multipart() else [msg]:
        if part.get_content_maintype() == 'multipart' or part is msg:
            part = part.get_body(preferencelist=('plain', 'html'))
        elif is_file(part):
            part = None
        if part is not None and (text := part_text(part)).strip():
            found.append(text)
    return found


def is_file(part):
    return bool(part.get_content_maintype() != 'text' or part.get_filename()
                or part.get_content_disposition() == 'attachment')


def own_text(text):
    """What the sender wrote themselves: without the forwarded message that follows (text of a third party), nor what r2
    says of the quote it cut."""
    m = FORWARDED.search(text)
    return (text[:m.start()] if m else text).strip().removesuffix(CUT).strip()


def store_mail(raw, dest):
    """Stores the received mail in the folder of the thread."""
    with open(dest, 'wb') as f:
        f.write(without_keys(raw))


def without_keys(raw):
    """A mail without any key of a private preprod link (a reply often quotes the preview mail, hence its link). If its
    encoding still hides a key after the replacement, only its useful headers and its masked text are kept."""
    masked, keys = raw, preview_keys()
    for k in keys:
        masked = masked.replace(k.encode(), '…'.encode())
    msg = email.message_from_bytes(masked, policy=email.policy.default)
    texts = []
    for part in msg.walk():
        if part.get_content_maintype() == 'text':
            try:
                texts.append(part.get_content())
            except Exception:
                texts.append('')
    if any(k in t for k in keys for t in texts):
        slim = EmailMessage()
        for h in ('From', 'To', 'Cc', 'Subject', 'Date', 'Message-ID', 'In-Reply-To', 'References'):
            if msg.get(h):
                slim[h] = str(msg[h])
        slim.set_content("[r2: mail reduced to its text, a preprod key was quoted in it]\n\n"
                         + mask('\n\n'.join(texts)))
        masked = bytes(slim)
    return masked


def file_name(name, default):
    """A name that any file system and any mail can hold."""
    base, ext = os.path.splitext(re.sub(r'[\x00-\x1f\x7f\ud800-\udfff/]', '_', name).strip(' .'))
    cut = lambda text, n: text.encode()[:n].decode(errors='ignore')                                 # noqa: E731
    return cut(base, 180) + cut(ext, 20) or default


def attached(msg):
    """The parts of a mail that are files, wherever its program has put them: a picture in the text is one."""
    if msg.get_content_type() == 'message/rfc822' or not msg.is_multipart():
        if is_file(msg):
            yield msg
    else:
        for part in msg.iter_parts():
            yield from attached(part)


def attachments_of(msg):
    """The attached files: (name, data), without data for one that is too large, or a mail that cannot be read."""
    limit = CONF['limits']['max_attachment_mb'] * 1024 * 1024
    for part in attached(msg):
        if part.get_content_type() == 'message/rfc822':
            default = 'message.eml'
            try:                                  # as it came: its headers may be of any kind
                data = without_keys(part.get_payload(0).as_bytes(policy=email.policy.compat32))
            except Exception as e:
                log('attached mail not read', type(e).__name__, e)
                data = None
        else:
            data = part.get_payload(decode=True) or b''
            default = 'attachment' + (mimetypes.guess_extension(part.get_content_type()) or '')
        name = file_name(re.sub(r'[^\w.\- ]', '_', part.get_filename() or ''), default)
        yield name, data if data is not None and len(data) <= limit else None


def keep_attachment(st, name, data):
    """Returns its name in the thread, which may already have a file of that name."""
    path = f'{THREADS}/{st["id"]}/attachments/{name}'
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = f'{base}-{n}{ext}'
        n += 1
    with open(path, 'wb') as f:
        f.write(data)
    return os.path.basename(path)


def references(msg, headers=('In-Reply-To', 'References')):
    ids = []
    for h in headers:
        ids += re.findall(r'<[^<>]+>', msg.get(h, '') or '')
    return ids


def rate_limited(sender, name):
    """Limit of requests per hour. A mail is counted only once, even when read again on several runs (waiting
    mail, transient failure): `name` is its file."""
    path = f'{THREADS}/ratelimit.json'
    rl = load_json(path, {})
    cut = time.time() - 3600
    counted = {n: t for n, t in rl.get('_counted', {}).items() if t > cut - 15 * 86400}
    if name in counted:
        return False
    hits = [t for t in rl.get(sender, []) if t > cut]
    if len(hits) >= CONF['limits']['requests_per_hour']:
        return True
    rl[sender] = hits + [time.time()]
    rl['_counted'] = {**counted, name: time.time()}
    save_json(path, rl)
    return False
