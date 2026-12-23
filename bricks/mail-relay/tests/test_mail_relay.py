"""Tests for mail_relay.py (stdlib unittest). Run: python3 -I -m unittest discover -s tests (from mail-relay/)."""
import hashlib
import http.client
import json
import os
import sys
import tempfile
import threading
import tomllib
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import mail_relay  # noqa: E402

CONFIG = os.path.join(os.path.dirname(__file__), "..", "config.example.toml")
SITE = "garden-club"
ORIGIN = "https://www.garden-club.example"


def solve(ch):
    for n in range(ch["maxnumber"] + 1):
        if hashlib.sha256(f"{ch['salt']}{n}".encode()).hexdigest() == ch["challenge"]:
            return {"salt": ch["salt"], "challenge": ch["challenge"], "signature": ch["signature"], "number": n}
    raise AssertionError("unsolvable")


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


class RelayTest(unittest.TestCase):
    def setUp(self):
        with open(CONFIG, "rb") as f:
            self.config = tomllib.load(f)
        self.config["server"]["maxnumber"] = 2000
        self.tmp = tempfile.TemporaryDirectory()
        with open(os.path.join(self.tmp.name, "hmac-key"), "w") as f:
            f.write("k" * 32)
        self.sent = []
        self.clock = Clock()
        self.relay = mail_relay.Relay(self.config, self.tmp.name,
                                      sender=lambda sid, site, msg: self.sent.append(msg), clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def form(self, **over):
        ch = self.relay.new_challenge()
        self.clock.t += 5
        data = {"request": "course", "name": "Ana Test", "email": "ana@example.org", "subject": "Hello",
                "message": "Line 1\nLine 2", "page": ORIGIN + "/contact/", "website": "", "proof": solve(ch)}
        data.update(over)
        return data

    def send(self, data, origin=ORIGIN, ip="203.0.113.1", site=SITE):
        return self.relay.handle_send(site, origin, ip, data)

    def test_sends_to_default_recipient(self):
        self.assertEqual(self.send(self.form()), (200, None))
        msg = self.sent[0]
        self.assertEqual(msg["To"], "contact@garden-club.example")
        self.assertEqual(msg["From"], "Garden Club website <forms@garden-club.example>")
        self.assertEqual(msg["Reply-To"], "Ana Test <ana@example.org>")
        self.assertIn("Request: Course", msg.get_content())

    def test_donation_goes_to_its_own_recipient(self):
        self.send(self.form(request="donation"))
        self.assertEqual(self.sent[0]["To"], "treasurer@garden-club.example")

    def test_unknown_request_uses_default(self):
        self.send(self.form(request="whatever"))
        self.assertEqual(self.sent[0]["To"], "contact@garden-club.example")
        self.assertIn("Request: Other", self.sent[0].get_content())

    def test_visitor_cannot_choose_recipient(self):
        self.send(self.form(to="evil@example.com", recipient="evil@example.com"))
        self.assertEqual(self.sent[0]["To"], "contact@garden-club.example")

    def test_header_injection_refused(self):
        for field in ("name", "email", "subject"):
            code, err = self.send(self.form(**{field: "x\nBcc: evil@example.com"}))
            self.assertEqual(code, 400, field)
        self.assertEqual(self.sent, [])

    def test_bad_email_refused(self):
        self.assertEqual(self.send(self.form(email="not-an-email")), (400, "invalid_email"))

    def test_text_that_no_mail_can_hold_is_refused_before_the_proof_is_spent(self):
        for field, value in (("subject", "a\u2028b"), ("subject", "a\rb"), ("email", "jérôme@example.org"),
                             ("message", "a\ud800"), ("name", "=?utf-8?q?a=0D=0AX:_y?=")):
            data = self.form(**{field: value})
            self.assertEqual(self.send(data)[0], 400, (field, value))
            data.update(name="Ana", subject="Hello", email="ana@example.org", message="x")
            self.assertEqual(self.send(data, ip=field + value)[0], 200, "the visitor corrects and tries again")

    def test_one_ipv6_visitor_is_one_visitor(self):
        def ip(address):
            h = mock.Mock(headers={"X-Forwarded-For": f"10.0.0.1, {address}"})
            return mail_relay.Handler.client_ip(h)
        self.assertEqual(ip("2001:db8:1:2::1"), ip("2001:db8:1:2:ffff::9"))
        self.assertNotEqual(ip("2001:db8:1:2::1"), ip("2001:db8:1:3::1"))
        self.assertEqual(ip("203.0.113.9"), "203.0.113.9")
        self.assertEqual(ip("::ffff:203.0.113.9"), "203.0.113.9")

    def test_too_long_refused(self):
        self.assertEqual(self.send(self.form(message="x" * 8001)), (400, "invalid_message"))

    def test_honeypot_silently_dropped(self):
        self.assertEqual(self.send(self.form(website="http://spam")), (200, None))
        self.assertEqual(self.sent, [])

    def test_wrong_origin_refused(self):
        self.assertEqual(self.send(self.form(), origin="https://evil.example"), (403, "origin"))

    def test_unknown_site_refused(self):
        self.assertEqual(self.send(self.form(), site="nope"), (404, "unknown_site"))

    def test_proof_required_and_single_use(self):
        self.assertEqual(self.send(self.form(proof=None)), (400, "proof"))
        data = self.form()
        self.assertEqual(self.send(data), (200, None))
        self.assertEqual(self.send(data), (400, "proof"))

    def test_forged_proof_refused(self):
        data = self.form()
        data["proof"]["number"] = (data["proof"]["number"] + 1) % 2000
        self.assertEqual(self.send(data), (400, "proof"))
        data = self.form()
        data["proof"]["signature"] = "0" * 64
        self.assertEqual(self.send(data), (400, "proof"))

    def test_too_fast_and_expired(self):
        ch = self.relay.new_challenge()
        data = self.form(proof=solve(ch))
        self.clock.t -= 5 - 1                       # 1 s after the challenge
        self.assertEqual(self.send(data), (400, "too_fast"))
        ch = self.relay.new_challenge()
        self.clock.t += 3601
        self.assertEqual(self.send(self.form(proof=solve(ch))), (400, "expired"))

    def test_rate_limit_per_ip(self):
        for _ in range(5):
            self.assertEqual(self.send(self.form()), (200, None))
        self.assertEqual(self.send(self.form()), (429, "rate_limited"))
        self.assertEqual(self.send(self.form(), ip="203.0.113.2"), (200, None))

    def test_smtp_failure_reported(self):
        def boom(*a):
            raise OSError("down")
        self.relay.sender = boom
        self.assertEqual(self.send(self.form()), (502, "unavailable"))


class HttpTest(RelayTest):
    def setUp(self):
        super().setUp()
        mail_relay.Handler.relay = self.relay
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), mail_relay.Handler)
        threading.Thread(target=self.httpd.serve_forever, args=(0.02,), daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def request(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def test_http_round_trip(self):
        h = {"X-Mail-Relay-Site": SITE, "X-Forwarded-For": "198.51.100.9"}
        code, ch = self.request("GET", "/challenge", headers=h)
        self.assertEqual(code, 200)
        self.clock.t += 5
        data = {"request": "event", "name": "B", "email": "b@example.org", "subject": "", "message": "hi",
                "page": "", "website": "", "proof": solve(ch)}
        code, res = self.request("POST", "/send", json.dumps(data).encode(),
                                 {**h, "Origin": ORIGIN, "Content-Type": "application/json"})
        self.assertEqual((code, res), (200, {"ok": True}))
        self.assertEqual(self.sent[0]["Subject"], "[garden-club.example] Event")

    def test_http_rejects_big_and_unknown(self):
        h = {"X-Mail-Relay-Site": SITE, "Origin": ORIGIN}
        self.assertEqual(self.request("POST", "/send", b"x" * 40000, h)[0], 413)
        self.assertEqual(self.request("GET", "/challenge", headers={"X-Mail-Relay-Site": "nope"})[0], 404)
        self.assertEqual(self.request("GET", "/other")[0], 404)


if __name__ == "__main__":
    unittest.main()
