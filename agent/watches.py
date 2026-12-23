"""Watches: a request to a web API that code repeats for a person, once approved, and a mail when there is news.

Claude proposes one in a research, and has no part in its runs (docs/adr/0012, 0014).
"""
import datetime
import json
import os
import time

import containers
import frame
from base import (
    CONF, DATA, GATEWAY_CODE, NAME, ROOT, WATCH_CODE, TimedOut, load_json, log, md_code, now, parse_json_block,
    save_json, shown, tr)

FOLDER = f'{DATA}/watches'
UNREADABLE_AFTER = 3                      # failed runs in a row before the person is told
TEMPLATES = {   # written in advance: the runs and their mails go without Claude
    'offer': {
        'fr': "---\n**Surveillance proposée** : {title}\n- Vérification toutes les {every} min, jusqu'au {until} "
              "inclus.\n- Source interrogée : {source}, avec ces valeurs :\n{request}\n- Alerte par mail "
              "{when}{link}.\n\n"
              "Pour la lancer, répondez à ce mail en le confirmant. Elle s'arrête à la date prévue, ou dès que vous me "
              "demandez de l'arrêter.",
        'en': "---\n**Proposed watch**: {title}\n- Checked every {every} min, until {until} included.\n"
              "- Source queried: {source}, with these values:\n{request}\n- Alert by mail {when}{link}.\n\n"
              "To start it, reply to this mail and confirm. It stops on the date above, "
              "or as soon as you ask me to stop it.",
    },
    'link': {'fr': ', avec un lien vers {host}', 'en': ', with a link to {host}'},
    'reminder': {
        'fr': "**En attente de votre accord** : la surveillance « {title} », toutes les {every} min jusqu'au {until}. "
              "Pour la lancer, dites-le en réponse à ce mail.",
        'en': '**Awaiting your approval**: the watch "{title}", every {every} min until {until}. To start it, say so '
              'in reply to this mail.',
    },
    'refused': {
        'fr': "---\n(La surveillance proposée n'a pas pu être retenue : {why}.)",
        'en': "---\n(The proposed watch could not be accepted: {why}.)",
    },
    'when': {
        'available': {'fr': "dès qu'une offre correspondante apparaît (et quand il n'y en a plus)",
                      'en': "as soon as a matching offer appears (and when none is left)"},
        'below': {'fr': "dès que le prix le plus bas passe sous {threshold:g}",
                  'en': "as soon as the lowest price goes under {threshold:g}"},
        'changed': {'fr': "dès que le résultat change", 'en': "as soon as the result changes"},
    },
    'alert': {
        'fr': "**Surveillance : {title}**\n\n{event}\n\n{items}{link}\n\n_Vérifié le {at}. Surveillance jusqu'au "
              "{until} inclus ; pour l'arrêter, répondez simplement en me le demandant._",
        'en': "**Watch: {title}**\n\n{event}\n\n{items}{link}\n\n_Checked on {at}. Watch until {until} included; to "
              "stop it, just reply and ask me._",
    },
    'event': {
        'new': {'fr': 'Nouvelle offre trouvée :', 'en': 'New offer found:'},
        'gone': {'fr': "Il n'y a plus d'offre correspondante.", 'en': 'No matching offer is left.'},
        'below': {'fr': 'Le prix le plus bas est passé sous {threshold:g} :',
                  'en': 'The lowest price went under {threshold:g}:'},
        'changed': {'fr': 'Le résultat a changé :', 'en': 'The result has changed:'},
        'unreadable': {'fr': "La source ne répond plus correctement depuis {n} vérifications : je continue d'essayer, "
                             "mais je ne peux rien affirmer pour l'instant.",
                       'en': 'The source has not answered properly for {n} checks: I keep trying, but I cannot say '
                             'anything for now.'},
        'ended': {'fr': 'La surveillance est terminée (date de fin atteinte).',
                  'en': 'The watch is over (end date reached).'},
    },
}


def limits():
    w = CONF['research'].get('watches') or {}
    return w.get('min_minutes', 30), w.get('max_days', 90), w.get('max_active', 10)


def all_watches():
    os.makedirs(FOLDER, mode=0o700, exist_ok=True)
    return [load_json(f'{FOLDER}/{n}', {}) for n in sorted(os.listdir(FOLDER)) if n.endswith('.json')]


def active_watches(st):
    return [w for w in all_watches() if w.get('thread') == st['id'] and w.get('status') == 'active']


def save_watch(w):
    save_json(f'{FOLDER}/{w["id"]}.json', w)


def problems(st, spec):
    """What prevents r2 from offering this watch: the file's own checks, then r2's limits."""
    wrong = WATCH_CODE.problems(spec)
    if wrong:
        return wrong
    every_min, max_days, max_active = limits()
    src, apis = spec['source'], CONF['research'].get('apis') or {}
    api = apis.get(src['api'])
    if not api or not os.path.exists(api['key_file']):
        return [f'the API {src["api"]} is not available here']
    if src.get('method', 'GET') not in [m.upper() for m in api.get('methods', ['GET'])]:
        return [f'{src.get("method")} is not allowed on {src["api"]}']
    if not GATEWAY_CODE.path_allowed({'paths': api['paths']}, src['path']):
        return [f'the path {src["path"][:80]} is not allowed on {src["api"]}']
    if spec['every_minutes'] < every_min:
        return [f'a check every {every_min} min at most']
    if 1440 / spec['every_minutes'] > api.get('daily_calls', 100) / 4:
        return [f'every {spec["every_minutes"]} min would take more than a quarter of the daily calls of '
                f'{src["api"]}']
    until = datetime.date.fromisoformat(spec['until'])
    if not datetime.date.today() <= until <= datetime.date.today() + datetime.timedelta(days=max_days):
        return [f'the end date must be within {max_days} days']
    active = [w for w in all_watches() if w.get('status') == 'active' and w['sender'] == st['sender']]
    if len(active) >= max_active:
        return [f'{max_active} watches are already active']
    return []


def proposal(st, path):
    """The watch Claude proposes in this answer, checked by the script: (spec, ''), or ('', why it is refused, for the
    mail), or ('', '') if there is none."""
    if not os.path.exists(path):
        return '', ''
    try:
        spec = json.loads(open(path).read(65536))
    except ValueError:
        spec = None
    wrong = problems(st, spec) if CONF['research'].get('watches') else ['watches are not enabled']
    if not wrong and len(request_lines(spec)) > 2000:
        wrong = ['its request is too long to be shown to the person']
    if wrong:
        log('watch refused', st['id'], '; '.join(wrong))
        return '', tr(TEMPLATES['refused'], st['lang']).format(why='; '.join(wrong))
    return spec, ''


def request_lines(spec):
    """Every value the code will send, read or compare, whoever chose them: one line each, as code."""
    def flat(value, path=''):
        if isinstance(value, dict):
            return [x for k, v in value.items() for x in flat(v, f'{path}.{k}' if path else str(k))]
        if isinstance(value, list):
            return [x for n, v in enumerate(value) for x in flat(v, f'{path}[{n}]')]
        return [f'{path} = {json.dumps(value, ensure_ascii=False)}']
    src = spec['source']
    lines = flat(src.get('query') or {}, 'query') + flat(src.get('body') or {}, 'body')
    lines += [f"{w['path']} {w['op']} {json.dumps(w['value'], ensure_ascii=False)}" for w in spec.get('where') or []]
    lines.append(' → '.join([spec['items'], ', '.join(spec.get('label') or []), spec.get('value') or '']).rstrip(' →'))
    lines += [f"link = {spec['link']}"] if spec.get('link') else []
    return '\n'.join(f'  - {md_code(shown(x))}' for x in lines)


def facts(spec):
    return (f"{NAME} offered to the user to watch something for them: the same request to a web service, "
            f"repeated every {spec['every_minutes']} minutes until {spec['until']}, "
            "and a mail when there is something to tell. They are asked whether to start it.")


def terms(st, spec):
    lang, src = st['lang'], spec['source']
    when = tr(TEMPLATES['when'][spec['alert']['when']], lang).format(threshold=spec['alert'].get('threshold', 0))
    source = f"`{src['api']}` {src.get('method', 'GET')} `{md_text(src['path'])[:80]}`"
    host = WATCH_CODE.link_host(spec.get('link'))
    link = tr(TEMPLATES['link'], lang).format(host=f'`{host}`') if host else ''
    return tr(TEMPLATES['offer'], lang).format(
        title=md_text(spec['title']), every=spec['every_minutes'], until=spec['until'], when=when, source=source,
        link=link, request=request_lines(spec))


def reminder(st, spec):
    return tr(TEMPLATES['reminder'], st['lang']).format(title=md_text(spec['title']), every=spec['every_minutes'],
                                                        until=spec['until'])


def md_text(text):
    """A text from the session or the web, shown in a mail without markup or link."""
    return WATCH_CODE.clean(text)


def decisions(st, m):
    """Before Claude reads a mail of a research thread: does it approve the watch offered, or ask to stop those that
    run? Returns the facts to tell Claude."""
    out, running = '', active_watches(st)
    if st['offer']:
        ok, why = frame.approved(st, m)
        if ok:
            w = frame.apply_offer(st)
            out = (f"The script started the watch {w['id']} ({md_text(w['spec']['title'])}): every "
                   f"{w['spec']['every_minutes']} min until {w['spec']['until']}. Confirm it briefly. ")
        else:
            out = f'The watch you offered has not been started: {why} '
    if running and m.sender == st['sender']:
        # Stopping only removes an effect: no offer is needed, but the person's own words are.
        res = frame.judge(m.text,
                          f'{NAME} is running {len(running)} watch(es) for the user: a request repeated for them, '
                          'and a mail when there is something to tell.',
                          'stop = true only if this reply clearly asks to stop them.', '{"stop": true | false}')
        log('judge', st['id'], f'watch stop={res.get("stop")}')
        if res.get('stop') is True:
            for w in running:
                stop(st, w, 'stopped at the request of the person')
            out += 'The script stopped the watches of this thread at their request. Confirm it briefly. '
    return out


def start(st, offer):
    """The actuator: the watch carries the id of its offer, so that starting it twice writes the same one."""
    spec = offer['what']
    w = {'id': f'{st["id"]}-{offer["id"]}', 'thread': st['id'], 'sender': st['sender'], 'spec': spec,
         'status': 'active', 'started': now(),
         'next_at': 0, 'items': None, 'failures': 0, 'runs': 0}
    save_watch(w)
    frame.journal(st, 'event', text=f'watch {w["id"]} started: {spec["title"]}')
    log('watch started', w['id'])
    return w


def stop(st, w, why):
    w['status'], w['ended'] = 'stopped', now()
    save_watch(w)
    frame.journal(st, 'event', text=f'watch {w["id"]} {why}')
    log('watch stopped', w['id'], why)


def summary(st):
    active = active_watches(st)
    if not active:
        return ''
    return (' Watches running in this thread: ' + '; '.join(
        f"{md_text(w['spec']['title'])} (every {w['spec']['every_minutes']} min until {w['spec']['until']}, "
        f"{w['runs']} checks, last {w.get('last_at', 'not yet')})" for w in active) + '.')


def run_once(spec):
    """One run, in a short container of the online zone: no secret, nothing writable, through the gateway.
    Returns {'ok': True, 'items': [...]} or {'ok': False, 'error': ...}."""
    zone = containers.zones()['online']
    try:
        r = containers.run_container('--network', zone.network, *zone.kernel, *containers.SIDECAR, *zone.options,
                                     '-v', f'{ROOT}/agent/skills/watch/watch_check.py:/watch_check.py:ro',
                                     CONF['research']['image'], *zone.before, 'python3', '-I', '/watch_check.py',
                                     '--run', json.dumps(spec), command=zone.docker, timeout=180)
    except TimedOut as e:                     # this watch failed: the others go on
        return {'ok': False, 'error': str(e)}
    out = parse_json_block(r.stdout, 'ok') if r.returncode == 0 else None
    if not isinstance(out, dict) or not isinstance(out.get('items', []), list):
        return {'ok': False, 'error': f'container: code {r.returncode} {r.stderr.strip()[-200:]}'}
    clean = WATCH_CODE.clean
    out['items'] = [{'label': clean(x.get('label', '?')),
                     'value': WATCH_CODE.number(x.get('value'))}
                    for x in out.get('items', [])[:200] if isinstance(x, dict)]
    return out


def news(w, items):
    """What to tell the person after a successful run: [(event, items to list)]. The first run counts too: an
    offer already there is news."""
    when, before = w['spec']['alert'], w.get('items')
    if when['when'] == 'available':
        known = {x['label'] for x in before or []}
        new = [x for x in items if x['label'] not in known]
        if new:
            return [('new', new)]
        return [('gone', [])] if before and not items else []
    if when['when'] == 'below':
        values = [x for x in items if x['value'] is not None]
        low = min(values, key=lambda x: x['value']) if values else None
        if low and low['value'] < when['threshold']:
            last = w.get('alerted_low')
            if last is None or low['value'] < last:
                w['alerted_low'] = low['value']
                under = [x for x in values if x['value'] < when['threshold']]
                return [('below', sorted(under, key=lambda x: x['value'])[:10])]
        else:
            w['alerted_low'] = None           # back above: the next fall is news again
        return []
    key = lambda xs: sorted((x['label'], x['value'] if x['value'] is not None else -1) for x in xs)  # noqa: E731
    return [('changed', items[:20])] if before is not None and key(before) != key(items) else []


def write_mail(st, w, event, items):
    lang = st['lang']
    spec = w['spec']
    def amount(v):
        text = f'{v:,.2f}'.removesuffix('.00')
        return text.replace(',', '\u202f').replace('.', ',') if lang == 'fr' else text
    lines = '\n'.join(f"- {x['label']}" + ('' if x['value'] is None else f" — {amount(x['value'])}") for x in items)
    link = f"\n\n{spec['link']}" if spec.get('link') else ''
    body = tr(TEMPLATES['alert'], lang).format(
        title=md_text(spec['title']), at=datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), until=spec['until'],
        event=tr(TEMPLATES['event'][event], lang).format(threshold=spec['alert'].get('threshold', 0),
                                                         n=w.get('failures', 0)),
        items=lines, link=link)
    frame.reply(st, body)
    frame.journal(st, 'event', text=f'watch {w["id"]}: {event}')
    log('watch alert', w['id'], event, f'{len(items)} item(s)')


def check_watches(may_ask):
    """Runs the active watches that are due; mails the person when there is something to tell. may_ask(sender): whether
    they still have the right to a research."""
    for w in all_watches():
        if w.get('status') != 'active' or time.time() < w.get('next_at', 0):
            continue
        try:
            check_watch(w, may_ask)
        except Exception as e:                # a mail that does not leave, for instance: the others go on
            log('watch failed', w['id'], type(e).__name__, e)
            frame.alert_admin('watch failed', f'Watch {w["id"]}:\n\n{type(e).__name__}: {e}', key=f'watch-{w["id"]}')


def check_watch(w, may_ask):
    spec = w['spec']
    if w['sender'] not in CONF['senders'] or not may_ask(w['sender']):
        stop(frame.load_thread(w['thread']), w, 'stopped: this person may no longer ask for a research')
        return
    if datetime.date.today() > datetime.date.fromisoformat(spec['until']):
        w['next_at'] = time.time() + spec['every_minutes'] * 60
        save_watch(w)                         # first, as below
        tell(w, [('ended', [])])
        w['status'], w['ended'] = 'ended', now()
        save_watch(w)
        return
    result = run_once(spec)
    ok = bool(result.get('ok'))
    w.update(next_at=time.time() + spec['every_minutes'] * 60, runs=w.get('runs', 0) + 1, last_at=now(),
             failures=0 if ok else w.get('failures', 0) + 1)
    save_watch(w)                             # first: a mail that does not leave must not make it run each minute
    if not ok:
        log('watch run failed', w['id'], result.get('error'))
        if w['failures'] >= UNREADABLE_AFTER and not w.get('told_unreadable'):
            tell(w, [('unreadable', [])])
            w['told_unreadable'] = True
            save_watch(w)
        return
    w.pop('told_unreadable', None)
    tell(w, news(w, result['items']))
    w['items'] = result['items']              # after them: what could not be told is still news at the next run
    save_watch(w)


def tell(w, events):
    """The mails of a run, in the watch's thread: the thread is read and written only when there is one."""
    if events:
        st = frame.load_thread(w['thread'])
        for event, items in events:
            write_mail(st, w, event, items)
        frame.save_thread(st)
