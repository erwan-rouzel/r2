#!/usr/bin/env python3
"""mail-relay: sends the contact forms of the static sites through each site's SMTP account.

Listens on 127.0.0.1 only, behind Apache (ProxyPass /mail-relay/ -> http://127.0.0.1:<port>/). Apache sets the
X-Mail-Relay-Site header: the site is chosen by the server configuration, never by the visitor.

  GET  /challenge   proof-of-work challenge (ALTCHA-like): find n <= maxnumber with sha256(salt + n) == challenge
  POST /send        JSON {request, name, email, subject, message, page, website (honeypot), proof}

Recipients are fixed in the configuration (per request type). Nothing is stored; the log keeps metadata only.
Stdlib only. Run with python3 -I. Config: $MAIL_RELAY_CONFIG (default /etc/mail-relay/config.toml).
Secrets: files in $CREDENTIALS_DIRECTORY (systemd LoadCredential): hmac-key, <site>.password
(prefixed by $MAIL_RELAY_SECRET_PREFIX).
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import smtplib
import ssl
import sys
import threading
import time
import tomllib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 32 * 1024
LIMITS = {"name": 120, "email": 200, "subject": 200, "message": 8000, "page": 500, "request": 40}
EMAIL_RE = re.compile(r"[!-~]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")      # what the mail server takes
EMAIL_NOT_RE = re.compile(r'[<>()\[\],;:"\\]|@.*@')
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]")


def log(**fields):
    print(json.dumps({"ts": int(time.time()), **fields}, ensure_ascii=False), flush=True)


class Relay:
    def __init__(self, config, secrets_dir, sender=None, clock=time.time):
        self.config = config
        self.secrets_dir = secrets_dir
        self.clock = clock
        self.sender = sender or self.smtp_send
        s = config.get("server", {})
        self.maxnumber = int(s.get("maxnumber", 50000))
        self.challenge_ttl = int(s.get("challenge_ttl", 3600))
        self.min_delay = float(s.get("min_delay", 3))
        self.per_ip_hour = int(s.get("per_ip_hour", 5))
        self.challenges_per_ip_hour = int(s.get("challenges_per_ip_hour", 30))
        self.hmac_key = self.secret("hmac-key").encode()
        self.lock = threading.Lock()
        self.used = {}      # challenge -> expiry
        self.hits = {}      # (kind, key) -> [timestamps]

    def secret(self, name):
        prefix = os.environ.get("MAIL_RELAY_SECRET_PREFIX", "")   # "secrets_" with LoadCredential=secrets:<dir>
        with open(os.path.join(self.secrets_dir, prefix + name)) as f:
            return f.read().strip()

    # --- rate limits (in memory: a restart resets them, which is acceptable) ---
    def allow(self, kind, key, limit, window):
        now = self.clock()
        with self.lock:
            lst = [t for t in self.hits.get((kind, key), []) if t > now - window]
            ok = len(lst) < limit
            if ok:
                lst.append(now)
            self.hits[(kind, key)] = lst
            if len(self.hits) > 10000:  # bound memory
                self.hits = {k: v for k, v in self.hits.items() if v and v[-1] > now - 86400}
            return ok

    # --- proof of work ---
    def new_challenge(self):
        now = int(self.clock())
        salt = f"{secrets.token_hex(12)}?issued={now}&expires={now + self.challenge_ttl}"
        number = secrets.randbelow(self.maxnumber + 1)
        challenge = hashlib.sha256(f"{salt}{number}".encode()).hexdigest()
        sig = hmac.new(self.hmac_key, challenge.encode(), hashlib.sha256).hexdigest()
        return {"algorithm": "SHA-256", "challenge": challenge, "salt": salt,
                "maxnumber": self.maxnumber, "signature": sig}

    def check_proof(self, proof):
        if not isinstance(proof, dict):
            return "proof"
        salt, challenge, sig = (str(proof.get(k, "")) for k in ("salt", "challenge", "signature"))
        number = proof.get("number")
        if not isinstance(number, int) or not 0 <= number <= self.maxnumber or len(salt) > 200:
            return "proof"
        good = hmac.new(self.hmac_key, challenge.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, sig):
            return "proof"
        if hashlib.sha256(f"{salt}{number}".encode()).hexdigest() != challenge:
            return "proof"
        m = re.search(r"issued=(\d+)&expires=(\d+)$", salt)
        now = self.clock()
        if not m or now > int(m.group(2)):
            return "expired"
        if now - int(m.group(1)) < self.min_delay:
            return "too_fast"
        with self.lock:
            self.used = {c: e for c, e in self.used.items() if e > now}
            if challenge in self.used:
                return "proof"
            self.used[challenge] = int(m.group(2))
        return None

    # --- the form ---
    def handle_send(self, site_id, origin, ip, data):
        site = self.config.get("sites", {}).get(site_id)
        if not site:
            return 404, "unknown_site"
        if origin != site["origin"]:
            return 403, "origin"
        if not isinstance(data, dict):
            return 400, "bad_request"
        if str(data.get("website", "")).strip():          # honeypot filled: pretend success
            log(site=site_id, result="honeypot")
            return 200, None
        f = {}
        for k, limit in LIMITS.items():
            v = data.get(k, "")
            if not isinstance(v, str):
                return 400, "bad_request"
            v = v.replace("\r\n", "\n").strip()
            if len(v) > limit or CONTROL_RE.search(v):
                return 400, f"invalid_{k}"
            if k != "message" and len(v.splitlines()) > 1:      # U+2028 and others included
                return 400, f"invalid_{k}"
            f[k] = v
        if not f["name"]:
            return 400, "invalid_name"
        if not EMAIL_RE.fullmatch(f["email"]) or EMAIL_NOT_RE.search(f["email"]):
            return 400, "invalid_email"
        if not f["message"]:
            return 400, "invalid_message"
        requests = site.get("requests", {})
        req = requests.get(f["request"]) or requests.get(site.get("default_request", ""), {})
        to = req.get("to", site["default_to"])
        try:                                      # before the proof is spent: the visitor can correct and try again
            msg = self.build_message(site, f, req.get("label", f["request"] or "-"), to)
            bytes(msg)
        except (ValueError, LookupError):         # UnicodeError included
            return 400, "bad_request"
        err = self.check_proof(data.get("proof"))
        if err:
            return 400, err
        if not self.allow("send-ip", (site_id, ip), self.per_ip_hour, 3600):
            return 429, "rate_limited"
        if not self.allow("send-site", site_id, int(site.get("max_per_day", 50)), 86400):
            log(site=site_id, result="site_daily_limit")
            return 429, "rate_limited"
        try:
            self.sender(site_id, site, msg)
        except Exception as e:  # noqa: BLE001 - any SMTP failure is reported the same way
            log(site=site_id, request=f["request"], result="smtp_error", error=type(e).__name__)
            return 502, "unavailable"
        log(site=site_id, request=f["request"], to=to, result="sent")
        return 200, None

    def build_message(self, site, f, label, to):
        msg = EmailMessage()
        msg["From"] = formataddr((site.get("sender_name", ""), site["sender"]))
        msg["To"] = to
        msg["Reply-To"] = formataddr((f["name"], f["email"]))
        subject = f["subject"] or label
        msg["Subject"] = f"{site.get('subject_prefix', '')} {subject}".strip()
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=site["sender"].split("@")[1])
        lines = [f"Name: {f['name']}", f"E-mail: {f['email']}", f"Request: {label}"]
        if f["page"]:
            lines.append(f"Page: {f['page']}")
        lines += ["", f["message"], "", "--",
                  "Sent from the contact form of " + site["origin"] + ". Reply to this e-mail to answer the visitor."]
        msg.set_content("\n".join(lines))
        return msg

    def smtp_send(self, site_id, site, msg):
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(site["smtp_host"], int(site.get("smtp_port", 465)), timeout=30, context=ctx) as s:
            s.login(site["sender"], self.secret(f"{site.get('password_from', site_id)}.password"))
            s.send_message(msg, from_addr=site["sender"], to_addrs=[msg["To"]])


class Handler(BaseHTTPRequestHandler):
    relay = None
    server_version = "mail-relay"
    sys_version = ""

    def log_message(self, *args):  # no access log with IPs; Apache keeps its own
        pass

    def client_ip(self):
        # Apache's mod_proxy appends the real client address last.
        ip = self.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or self.client_address[0]
        try:                       # one IPv6 visitor has a whole /64 to choose addresses from
            ip = ipaddress.ip_address(ip)
            if ip.version == 6 and not ip.ipv4_mapped:
                return str(ipaddress.ip_network(f"{ip}/64", strict=False))
            return str(getattr(ip, "ipv4_mapped", None) or ip)
        except ValueError:
            return ip

    def reply(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/challenge":
            return self.reply(404, {"ok": False, "error": "not_found"})
        site_id = self.headers.get("X-Mail-Relay-Site", "")
        if site_id not in self.relay.config.get("sites", {}):
            return self.reply(404, {"ok": False, "error": "unknown_site"})
        if not self.relay.allow("challenge", (site_id, self.client_ip()), self.relay.challenges_per_ip_hour, 3600):
            return self.reply(429, {"ok": False, "error": "rate_limited"})
        self.reply(200, self.relay.new_challenge())

    def do_POST(self):
        if self.path != "/send":
            return self.reply(404, {"ok": False, "error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            return self.reply(413, {"ok": False, "error": "too_large"})
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError):
            return self.reply(400, {"ok": False, "error": "bad_request"})
        code, err = self.relay.handle_send(self.headers.get("X-Mail-Relay-Site", ""),
                                           self.headers.get("Origin", ""), self.client_ip(), data)
        if err and err != "unavailable":       # refusals are logged too (reason only, no content)
            log(site=self.headers.get("X-Mail-Relay-Site", ""), result="refused", error=err)
        self.reply(code, {"ok": True} if err is None else {"ok": False, "error": err})


def main():
    with open(os.environ.get("MAIL_RELAY_CONFIG", "/etc/mail-relay/config.toml"), "rb") as f:
        config = tomllib.load(f)
    secrets_dir = os.environ.get("CREDENTIALS_DIRECTORY") or config.get("server", {}).get("secrets_dir")
    if not secrets_dir:
        sys.exit("no secrets directory (CREDENTIALS_DIRECTORY or server.secrets_dir)")
    Handler.relay = Relay(config, secrets_dir)
    port = int(config.get("server", {}).get("port", 8025))
    log(result="start", port=port, sites=sorted(config.get("sites", {})))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
