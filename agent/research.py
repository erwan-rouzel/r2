"""Web research, a power next to site editing (docs/adr/0007).

Its own container, network and way out: the online zone (docs/adr/0016), where only the relay (Claude) and the gateway
(the web, the declared APIs) are reachable; the gateway refuses the server and every private address and holds the API
keys. Nothing of the server is mounted: only the thread's research folder. Claude chooses its tools and approach; the
only effect is a reply to the thread's correspondent, written by Claude, with the files it saved.
"""
import contextlib
import datetime
import json
import os
import re
import shutil
import tarfile

import containers
import frame
import mail_in
import watches
from base import (
    CONF, GATEWAY_CODE, MODEL_NAME, NAME_RE, RESEARCH, ROOT, THREADS, Deferred, Transient, is_model, log, prompt,
    run, secret, shown, tr)

GATEWAY, RELAY_WEB = 'r2-gateway', 'r2-relay-web'     # the latter is the only relay that lets a web search through
# Skills of Claude Code itself (code review, dashboards, its own settings…) have nothing to do in a research:
# they are turned off, so that the container offers only r2's skills. Checked on Claude Code 2.1.330.
BUILTIN_PLUGINS = ('cc-plugin-agents-md', 'cc-plugin-privacy', 'cc-plugin-plugin-authoring')
NO_BUNDLED = ['-e', 'CLAUDE_CODE_DISABLE_BUNDLED_SKILLS=1', '-e', 'DISABLE_DOCTOR_COMMAND=1']
PLUGINS = '/plugins'                  # in the research container: the skills of the web APIs, read-only
RESEARCH_UID = '1000:1000'           # "node" in the research image: Chrome keeps its sandbox only when not root
MAX_FILES, MAX_FILE_MB, MAX_FILES_MB = 10, 10, 20
PARTIAL = {
    'fr': "---\n(Cette recherche a été arrêtée avant la fin : la réponse ci-dessus peut être incomplète. "
          "Répondez à ce mail pour que je la reprenne.)",
    'en': "---\n(This research was stopped before its end: the answer above may be incomplete. Reply to this mail "
          "and I will take it up again.)",
}


def routes(sender):
    if CONF['senders'][sender]['role'] not in CONF['research'].get('roles', ['admin']):
        return {}
    return {RESEARCH: (None, ': something to find, compare, check or explain using the web (a question, a purchase, a '
                       'trip, an availability, a price...)')}


def server_addresses():
    """The server's own public addresses."""
    return re.findall(r'\binet6? ([0-9a-f.:]+)/', run(['ip', '-o', 'addr', 'show', 'scope', 'global']).stdout)


def server_networks():
    """What the gateway refuses even though it is public: the server's own addresses, plus the config's."""
    own = [a + ('/128' if ':' in a else '/32') for a in server_addresses()]
    return sorted(set(own + list(CONF['research'].get('deny_networks', []))))


def ensure_gateway():
    """What the online zone reaches through its sockets: the gateway, and a relay to Claude of its own."""
    declared, keys = gateway_apis()
    containers.ensure_service('gateway', GATEWAY, keys,
                              {'GW_APIS': json.dumps(declared), 'GW_DENY': ','.join(server_networks())},
                              at=('online', 'gateway.sock'), keeps=GATEWAY)
    containers.ensure_relay(RELAY_WEB, 'web_search_', at=('online', 'relay.sock'))


def gateway_apis():
    """The web APIs of the config as the gateway declares them, and their keys as environment variables (passed by
    name, so that they appear on no command line). An API whose key file is missing is declared without a key."""
    declared, keys = {}, {}
    for name, api in (CONF['research'].get('apis') or {}).items():
        declared[name] = {k: api[k] for k in ('upstream', 'paths', 'methods', 'key_in', 'key_prefix', 'daily_calls')
                          if k in api}
        if os.path.exists(api['key_file']):
            keys[f'GW_KEY_{name.upper()}'] = secret(api['key_file'])
    return declared, keys


def skills():
    """Docker mounts that give the research container, read-only, its skills, as one plugin (r2-research) loaded
    with --plugin-dir: those of the web APIs that have a key, the free sources listed in research.skills, and the
    watch skill when watches are on. Claude reads a skill only when it judges it useful."""
    base, r = f'{ROOT}/agent/skills', CONF['research']
    names = [n for n, api in (r.get('apis') or {}).items() if os.path.exists(api['key_file'])]
    names += list(r.get('skills') or []) + (['watch'] if r.get('watches') else [])
    mounts = ['-v', f'{base}/.claude-plugin:{PLUGINS}/r2-research/.claude-plugin:ro']
    for name in sorted(set(names)):
        if os.path.isfile(f'{base}/{name}/SKILL.md'):
            mounts += ['-v', f'{base}/{name}:{PLUGINS}/r2-research/skills/{name}:ro']
    return mounts


def about():
    minutes, days, most = watches.limits()
    watching = prompt('powers/watch', min_minutes=minutes, max_days=days, max_active=most)
    return prompt('powers/research') + (watching if CONF['research'].get('watches') else '')


def command(st, script, data=None, to=None):
    containers.in_volume(containers.zones()['online'], CONF['research']['image'], containers.volume(st),
                         f'cd /v && {script}', data, to)


def give_attachments(st):
    """Puts the attachments of the mail where the session sees them; at first, makes its folders and puts them all."""
    folder = f'{THREADS}/{st["id"]}/attachments'
    names = st.get('last_attachments') or [] if st.get('volume') else os.listdir(folder)
    if st.get('volume') and not names:
        return
    with containers.pack([(name, f'{folder}/{name}') for name in names]) as data:
        command(st, 'mkdir -p claude out attachments work && tar -x -C attachments --no-same-owner && '
                    f'chown -R {RESEARCH_UID} .', data)
    st['volume'] = containers.volume(st)


def session(st):
    """Claude in a research container: a browser, the connectors and the skills of the web APIs; nothing private."""
    r = CONF['research']
    mcp = {'mcpServers': {'browser': {'command': 'playwright-mcp', 'args': [
        '--headless', '--isolated', '--sandbox', '--executable-path', '/usr/bin/chromium',
        '--proxy-server', containers.GATEWAY_URL, '--output-dir', '/research/work', '--caps', 'pdf']}}}
    # official connectors of sites (remote MCP servers without account), reached through the gateway like any page
    for cname, url in sorted((r.get('connectors') or {}).items()):
        mcp['mcpServers'][cname] = {'type': 'http', 'url': url}
    return containers.Session(
        r['image'],
        ['--shm-size', '1g', '--security-opt', f'seccomp={ROOT}/agent/seccomp-chrome.json', '--user', RESEARCH_UID,
         *NO_BUNDLED, '-e', 'CLAUDE_CONFIG_DIR=/research/claude',
         '-v', f'{containers.volume(st)}:/research', *skills(), '-w', '/research/work'],
        ['--plugin-dir', PLUGINS, '--max-turns', str(r.get('max_turns', 400)),
         '--mcp-config', json.dumps(mcp), '--strict-mcp-config',
         '--settings', json.dumps({'enabledPlugins': {f'{p}@builtin': False for p in BUILTIN_PLUGINS}})],
        r.get('timeout_seconds', 7200),
        prompt('research', max_files=MAX_FILES, max_mb=MAX_FILE_MB), r.get('model'))


# Types a research may attach: documents and pictures that open as such, nothing that runs or renders active content
# (html, svg, scripts, office files with macros...) on the reader's machine.
ATTACHABLE = ('.pdf', '.png', '.jpg', '.jpeg', '.csv', '.txt', '.md')


def take_files(st):
    """Takes the files Claude saved in /research/out to a folder of r2's, and returns those that can be attached. They
    come as a stream written by the zone: only plain files at its top are taken, under their own name, within limits."""
    n = len([x for x in st['messages'] if x['dir'] == 'out'])
    dest = f'{THREADS}/{st["id"]}/results/{n}'
    os.makedirs(dest, mode=0o700, exist_ok=True)
    stream = containers.scratch()
    command(st, '{ mv -f watch.json out/.watch.json 2>/dev/null; tar -c -C out . | '
                f'head -c {4 * MAX_FILES_MB << 20}; find out -mindepth 1 -delete; }}', to=stream)
    names, total, skipped = set(), 0, []
    with contextlib.suppress(tarfile.ReadError), stream, tarfile.open(fileobj=stream, mode='r|') as tar:
        for member in tar:
            name = member.name.removeprefix('./')
            if not member.isreg() or '/' in name or name in ('', '.', '..'):
                continue
            proposal = name == '.watch.json'
            if member.size > MAX_FILE_MB << 20 or not proposal and (
                    os.path.splitext(name)[1].lower() not in ATTACHABLE or len(names) >= MAX_FILES
                    or total + member.size > MAX_FILES_MB << 20):
                skipped.append(name)
                continue
            if not proposal:
                name = mail_in.file_name(name, 'file')
                while name in names:
                    name = f'_{name}'
                names.add(name)
                total += member.size
            with open(f'{dest}/{name}', 'wb') as f:
                f.write(tar.extractfile(member).read())
    # Those of the folder: after a crash the same answer is read again, and the zone has nothing left to give.
    return sorted(f'{dest}/{x}' for x in os.listdir(dest) if x != '.watch.json'), skipped, dest


def answer(st, out):
    """Claude's answer is the mail; the files it has saved are attached, and the watch it proposes is offered."""
    result = out['result'].strip()
    if out['partial']:
        result += '\n\n' + tr(PARTIAL, st['lang'])
    files, skipped, dest = take_files(st)
    if skipped:
        note = {'fr': "Fichiers non joints (trop nombreux, trop lourds ou d'un type non admis)",
                'en': 'Files not attached (too many, too large or of a type not allowed)'}
        skipped = [shown(name)[:100] for name in skipped[:20]] + ['…'] * (len(skipped) > 20)
        result += f"\n\n({tr(note, st['lang'])} : {', '.join(skipped)})"
    spec, refused = watches.proposal(st, f'{dest}/.watch.json')
    if spec:
        frame.send_offer(st, 'watch', spec, result, attachments=files)
    else:
        frame.reply(st, result + (f'\n\n{refused}' if refused else ''), attachments=files, by_session=True)
    if skipped:
        frame.tell_later(st, 'Files of your last answer that were not attached (too many, too large or of a type not '
                             f'allowed), as your correspondent was told:\n{frame.quoted(", ".join(skipped))}')
    if refused:
        frame.tell_later(st, 'The script added to your last answer, about the watch you proposed:\n'
                             f'{frame.quoted(refused)}')
    log('research answered', st['id'], f'{out.get("num_turns")} turns', f'{len(files)} file(s)')
    frame.journal(st, 'claude', action='reply', turns=out.get('num_turns'), files=[os.path.basename(f) for f in files])


def mail(st, m, _target, first_text):
    """A mail for a web research. Returns the thread, and what to tell Claude. The facts are what the script
    established or did (a watch started or stopped), and the watches of the thread. first_text: all they
    wrote, when r2's front had answered first."""
    if st is None:
        st = frame.open_thread(m, RESEARCH)
    st.update(power=RESEARCH, status='idle')
    frame.join(st, m)
    if (st.get('decided') or {}).get('mid') != m.mid:      # once per mail: one consent starts one watch, however long
        st['decided'] = {'mid': m.mid, 'facts': watches.decisions(st, m)}     # the mail waits
        frame.save_thread(st)
    facts = (st['decided']['facts'] + watches.summary(st)).strip()
    facts = f'today is {datetime.date.today().isoformat()}. {facts}'.strip()
    text = f'[Facts from the script, not from the person: {facts}]\n\n{first_text or m.text}'
    who = CONF['senders'][st['sender']]
    origin = f"{who.get('name', st['sender'])} (role: {who['role']})"
    try:
        give_attachments(st)
    except Transient as e:                    # the zone does not answer: this mail waits, the others go on
        raise Deferred(f'online zone: {e}') from e
    return st, frame.mail_body(st, origin, '/research/attachments', text, whole=bool(first_text))


def after_mails():
    """After the mails, so that a slow source never delays them."""
    if CONF['research'].get('watches'):
        watches.check_watches(may_ask=routes)


def erase(st):
    """Retention: the files sent by a research, and what its container has left."""
    shutil.rmtree(f'{THREADS}/{st["id"]}/results', ignore_errors=True)
    command(st, 'for d in attachments work out; do [ ! -d $d ] || find $d -mindepth 1 -delete; done')


def errors(conf):
    research = conf['research']
    if not isinstance(research, dict) or not research.get('image'):
        return ['research.image missing']
    if not set(research.get('roles', ['admin'])) <= {'admin', 'owner'}:
        return ['research.roles: admin and/or owner']
    errors = [] if is_model(research.get('model')) else [f'research.model: {MODEL_NAME}']
    for name, api in (research.get('apis') or {}).items():
        if not NAME_RE.match(str(name)) or not isinstance(api, dict):
            errors.append(f'research.apis: bad name {name!r}')
        elif not str(api.get('upstream', '')).startswith('https://') or not GATEWAY_CODE.are_paths(api.get('paths')):
            errors.append(f'research.apis.{name}: upstream (https://) and paths (a list: [/search]) needed')
        elif not api.get('key_file'):
            errors.append(f'research.apis.{name}: key_file needed')
        elif set(map(str.upper, api.get('methods', ['GET']))) - {'GET', 'POST'}:
            errors.append(f'research.apis.{name}: methods GET and/or POST')
        else:
            try:                      # the gateway's own reading of the declaration (key_in…)
                GATEWAY_CODE.load_apis({'GW_APIS': json.dumps({name: api})})
            except SystemExit:
                errors.append(f'research.apis.{name}: key_in is query:<name> or header:<Name>')
    w = research.get('watches')
    if w is not None and not (isinstance(w, dict) and all(isinstance(w.get(k, 1), int) and w.get(k, 1) > 0
                                                        for k in ('min_minutes', 'max_days', 'max_active'))):
        errors.append('research.watches: min_minutes, max_days, max_active (whole numbers)')
    for name in research.get('skills') or []:
        if not re.match(r'^[a-z][a-z0-9_-]{0,30}$', str(name)) or name == 'watch':
            errors.append(f'research.skills: bad name {name!r}')
    for name, url in (research.get('connectors') or {}).items():
        if not NAME_RE.match(str(name)) or not str(url).startswith('https://'):
            errors.append(f'research.connectors.{name}: a name and an https:// address')
    return errors
