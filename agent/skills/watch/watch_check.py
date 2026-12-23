#!/usr/bin/python3 -I
"""A watch: one request replayed by code (no model), the items it returns, and a condition on them.

The same file is used three ways:
- in the research container, by Claude: `python3 watch_check.py --test /research/watch.json` checks a proposal
  and runs it once through the gateway, to see what it extracts;
- in a short container started by r2 for each run of an active watch: `--run '<json>'` prints the items found;
- imported by r2 on the host, which checks a proposal again (`problems`) before offering it.

Standard library only. The response read from the web is data: it is parsed here, in a container, and only a small
list of items (label, number) leaves it.
"""
import datetime
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request

PATH = re.compile(r'^[A-Za-z0-9_-]+(\[(\*|\d+)\])*(\.[A-Za-z0-9_-]+(\[(\*|\d+)\])*)*$')
STEP = re.compile(r'([A-Za-z0-9_-]+)|\[(\*|\d+)\]')
OPS = ('==', '!=', '>=', '<=', '>', '<', 'contains')
WHEN = ('available', 'below', 'changed')
MAX_ITEMS, MAX_LABEL, MAX_RESPONSE = 200, 160, 5 << 20


def problems(spec):
    """What is wrong with a watch declaration, independently of r2's config (empty list: fine)."""
    if not isinstance(spec, dict):
        return ['the watch is not a JSON object']
    out = []
    title, src = spec.get('title'), spec.get('source')
    if not isinstance(title, str) or not 3 <= len(title) <= 200:
        out.append('title: a short text (3 to 200 characters)')
    # Only an API of the gateway: a page or an address chosen by the session is not designed yet.
    if not isinstance(src, dict) or set(src) - {'api', 'method', 'path', 'query', 'body'} or 'api' not in src:
        out.append('source: an object with "api" and "path" (an API of the gateway), nothing else')
    else:
        if not isinstance(src.get('path'), str) or not src['path'].startswith('/'):
            out.append('source.path: the path of the API, starting with /')
        if src.get('method', 'GET') not in ('GET', 'POST'):
            out.append('source.method: GET or POST')
        if not isinstance(src.get('query', {}), dict):
            out.append('source.query: an object of parameters')
        body = src.get('body')
        if not isinstance(body, dict) if src.get('method') == 'POST' else body is not None:
            out.append('source.body: an object, with POST only')
        elif len(json.dumps(body)) > 20000:
            out.append('source.body: 20 KB at most')
    for key in ('items', 'value'):
        if key in spec and not (isinstance(spec[key], str) and PATH.match(spec[key])):
            out.append(f'{key}: a path such as data[*].rates[*] or price.total[0].amount')
    if 'items' not in spec:
        out.append('items: the path of the items to watch')
    labels = spec.get('label', [])
    if not isinstance(labels, list) or not labels or not all(isinstance(p, str) and PATH.match(p) for p in labels):
        out.append('label: a list of paths, relative to an item, that name it')
    for w in spec.get('where', []) if isinstance(spec.get('where', []), list) else [None]:
        if not (isinstance(w, dict) and isinstance(w.get('path'), str) and PATH.match(w['path'])
                and w.get('op') in OPS and isinstance(w.get('value'), (str, int, float))):
            out.append(f'where: a list of {{"path", "op" (one of {", ".join(OPS)}), "value"}}')
            break
    alert = spec.get('alert')
    if not isinstance(alert, dict) or alert.get('when') not in WHEN:
        out.append(f'alert.when: one of {", ".join(WHEN)}')
    elif alert['when'] == 'below' and (not isinstance(alert.get('threshold'), (int, float)) or 'value' not in spec):
        out.append('alert: "below" needs a number "threshold" and a "value" path')
    if not isinstance(spec.get('every_minutes'), int) or spec['every_minutes'] < 1:
        out.append('every_minutes: a whole number of minutes')
    try:
        datetime.date.fromisoformat(spec.get('until', ''))
    except (TypeError, ValueError):
        out.append('until: the last day of the watch, YYYY-MM-DD')
    if spec.get('link') is not None and not link_host(spec['link']):
        out.append('link: a plain https:// address (where the person can see or book), or nothing')
    return out


def link_host(link):
    """The host that this link opens, or None if it is not a plain https:// address: it is pasted in the mails, where
    nothing in it may be read as markup, and the person agrees to the host they are shown."""
    if not isinstance(link, str) or len(link) > 2000 or not re.fullmatch(r'https://[^\s\x00-\x1f\\<>()\[\]@`"]+', link):
        return None
    try:
        return urllib.parse.urlsplit(link).hostname
    except ValueError:
        return None


def walk(data, path):
    """The values a path designates in data: [*] goes through every element of a list."""
    found = [data]
    for name, index in STEP.findall(path):
        nxt = []
        for x in found:
            if name:
                if isinstance(x, dict) and name in x:
                    nxt.append(x[name])
            elif index == '*':
                if isinstance(x, list):
                    nxt.extend(x)
            elif isinstance(x, list) and int(index) < len(x):
                nxt.append(x[int(index)])
        found = nxt
    return found


def number(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, str):
        x = re.sub(r'\s', '', x)
        if ',' in x and '.' in x:             # the last one is the decimal mark
            x = x.replace(*(('.', '') if x.rindex(',') > x.rindex('.') else (',', '')))
        elif re.fullmatch(r'-?[1-9]\d{0,2},\d{3}', x):        # a thousand or a decimal? Not guessed: --test shows it
            return None
        if re.fullmatch(r'-?[1-9]\d{0,2}(,\d{3})+(\.\d+)?', x):              # 1,234,567: thousands
            x = x.replace(',', '')
        x = x.replace(',', '.')
    try:
        value = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def kept(item, where):
    for w in where:
        values = walk(item, w['path'])
        if not values:
            return False
        v, ref = values[0], w['value']
        if w['op'] == 'contains':
            if str(ref).lower() not in str(v).lower():
                return False
            continue
        a, b = number(v), number(ref)
        if a is None and b is not None and w['op'] in ('>=', '<=', '>', '<'):
            return False                      # not a number that can be read: neither above nor below one
        if a is None or b is None:
            a, b = str(v), str(ref)
        if not {'==': a == b, '!=': a != b, '>=': a >= b, '<=': a <= b, '>': a > b, '<': a < b}[w['op']]:
            return False
    return True


def clean(text):
    """A label read from the web, made inert for the alert mail (no markup, no link, one short line)."""
    text = re.sub(r'[\x00-\x1f\[\]<>*_`#|\\]', ' ', str(text))
    found = 1
    while found:                              # no address for a mail to make a link of, nor one that a removal makes
        text, found = re.subn(r'(?i)\b[a-z][a-z0-9+.-]*:/+|\bwww\.', '', text)
    return re.sub(r'\s+', ' ', text).strip()[:MAX_LABEL]


def extract(spec, data):
    items = [x for x in walk(data, spec['items']) if kept(x, spec.get('where', []))]
    out = []
    for x in items[:MAX_ITEMS]:
        label = ' · '.join(clean(v) for p in spec['label'] for v in walk(x, p)[:1] if clean(v))
        value = number((walk(x, spec['value']) or [None])[0]) if spec.get('value') else None
        out.append({'label': label or '?', 'value': value})
    return out


def fetch(spec):
    src = spec['source']
    query = urllib.parse.urlencode({k: v for k, v in (src.get('query') or {}).items()})
    url = f"{os.environ['R2_GATEWAY']}/{src['api']}{src['path']}" + (f'?{query}' if query else '')
    body = json.dumps(src['body']).encode() if src.get('method') == 'POST' else None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))        # the gateway is reached directly
    request = urllib.request.Request(url, data=body, method=src.get('method', 'GET'), headers={
        'Accept': 'application/json', 'Content-Type': 'application/json', 'User-Agent': 'r2-watch/1.0'})
    with opener.open(request, timeout=90) as r:
        raw = r.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError('response larger than 5 MB')
    return json.loads(raw)


def run(spec):
    try:
        return {'ok': True, 'items': extract(spec, fetch(spec))}
    except Exception as e:                     # any failure is "unknown", never "nothing found"
        return {'ok': False, 'error': f'{type(e).__name__}: {str(e)[:200]}'}


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--run':
        print(json.dumps(run(json.loads(sys.argv[2]))))
    elif len(sys.argv) == 3 and sys.argv[1] == '--test':
        spec = json.load(open(sys.argv[2]))
        wrong = problems(spec)
        if wrong:
            sys.exit('Not valid:\n- ' + '\n- '.join(wrong))
        result = run(spec)
        if not result['ok']:
            sys.exit(f'The request failed: {result["error"]}')
        items = result['items']
        print(f'{len(items)} item(s) now' + (':' if items else ' (nothing matches now).'))
        for x in items[:20]:
            print(f'- {x["label"]}' + ('' if x['value'] is None else f' — {x["value"]:g}'))
        print('Valid. r2 checks it again (its limits) before offering it.')
    else:
        sys.exit('usage: watch_check.py --test <file> | --run <json>')
