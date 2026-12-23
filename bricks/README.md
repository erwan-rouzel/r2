# Bricks

A brick is a narrow service, built **once** in a supervised session, then reused by the sites and, where
planned, by r2. r2 can use a brick; it can never modify one or read its secrets. Secrets stay out of the
repository.

| Brick | Role | Secrets |
|---|---|---|
| `mail-relay/` | Relays the contact forms of static sites to each site's SMTP account | `/etc/mail-relay/secrets/` (root, 600) |

## mail-relay: contact forms for static sites

```
visitor ─► www.<site>/mail-relay/ ─► web server (sets the site: X-Mail-Relay-Site) ─► 127.0.0.1:8025
           mail_relay.py (isolated systemd service, throwaway user) ─► SMTP ─► recipient fixed by the config
```

A static site has no server code, so its contact form needs somewhere to post. mail-relay is that place, built
so that it cannot be turned into a spam relay.

- **One relay for every site.** A site is a section of `config.toml` (sender, recipients per kind of request) and
  a `<Location /mail-relay/>` block in its production virtual host. The visitor never chooses the recipient, and
  the site is set by the web server, not by the request.
- **Against abuse.**
  - Self-hosted verification: the browser solves a small signed computation, with no third party and no cookie,
    single use, at least 3 seconds before sending.
  - A honeypot field.
  - 5 messages per hour and per IP address, a daily cap per site, bounded size.
  - Line breaks refused in headers; the visitor's address only ever appears in `Reply-To`.
  - No mail is ever sent to the visitor.
  - Nothing is stored; the log (`journalctl -u mail-relay`) keeps only the site, the kind of request, the
    recipient and the result.
- **On the site.** Copy `client/mail-relay.js` and `client/mail-relay.css` into the site's assets and mark the
  form `<form data-mail-relay>` (markup described at the top of the JS file). Colours come from the `--mr-*`
  variables. The visitor sees an "I am not a robot" box that computes and then ticks; "Send" stays disabled until
  it is verified.
- **Install or update** (code, configuration, secrets, service, proxy modules of Apache): copy
  `config.example.toml` to `config.toml`, adapt it, then
  `sudo sh bricks/mail-relay/install.sh <directory holding one <site>.password file per site>`.
- **Tests**: `cd bricks/mail-relay && python3 -I -m unittest discover -s tests`.
- **A real sending without going through a site**: the `test` entry of the configuration (everything goes to the
  admin), called locally with `curl -H 'X-Mail-Relay-Site: test' http://127.0.0.1:8025/challenge`, then `/send`
  (see the tests).
- Not done: an egress filter for the service, limited to the SMTP host.
