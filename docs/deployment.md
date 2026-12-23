# Reference deployment

r2 runs on one server, set up by hand-written scripts that are specific to it (its sites, its web server
configuration, its certificates). They are not part of this repository. This page describes what they set up, so
that the same result can be reached on another server. What matters for security is the ownership and the
permissions below: they are what [ARCHITECTURE.md](../ARCHITECTURE.md) relies on.

The server is a Debian-family Linux with Apache, rootless Docker, systemd user services and Python 3.12 or later with
`dkimpy`, `PyYAML` and `markdown-it-py`.

## 1. Users

- **`r2`**: a dedicated Unix user, with no sudo right but the one given in "The zones" below, and no membership of
  the site owner's group. It gets its own sub-uid range and its own rootless Docker
  (`dockerd-rootless-setuptool.sh install`), started at boot (`loginctl enable-linger r2`).
- **The site owner** (called `r1` on the reference server and in the diagrams): owns the production
  repositories. Its rootless Docker must also start at boot (`loginctl enable-linger`), or every publication
  fails after a reboot.

The owner may act as r2 (`sudo -u r2 …`, to read a thread or the logs, and for its programs to send a notice to the
admin: without a password, since they run unattended). The reverse is never allowed: the owner is the more privileged
of the two.

## 2. Directories

| Path | Owner | Mode | Why |
|---|---|---|---|
| `/opt/r2/` | owner | 755 | The code and configuration in service. r2 reads it and cannot change it. |
| `/home/r2/.r2/` | r2 | 700 | Secrets of r2, one file each, mode 600: mailbox password, Claude credential, keys of the web APIs, one private link key per site. |
| `/srv/r2/` | r2 | 755 | What follows. |
| `/srv/r2/clones/`, `git/`, `memory/` | r2 | 700 | Preprod clones, their git directories, site memories. |
| `/srv/r2/work/` | r2, group of the web server | 750 | What the web server shows of the preprods. |
| `/srv/r2/threads/` | r2 | 700 | Conversations: mails, state, journals. The model's own sessions stay in the zones. |
| `/srv/r2/queue/out/` | r2, group of the owner | 750 | Requests for publication: a JSON file and a git bundle each. |
| `/srv/r2/queue/done/` | owner, group of r2 | 750 | Results. Only the owner's script writes there, and it refuses a folder with another owner or that others can write ([ADR-0031](adr/0031-the-owner-trusts-no-name-in-the-queue.md)). |
| `/srv/r2/log/` | r2, group of the owner | 750 | Log of the agent, readable by the owner. |
| `/var/www/<site>/` | owner | | Production. r2 has no write access. |

A preprod is created by r2 cloning production
(`git -c safe.directory=/var/www/<site> clone /var/www/<site> /srv/r2/clones/<site>`: r2 trusts the owner, never
the other way round), then moving the clone's `.git` to `/srv/r2/git/<site>.git`, out of reach of the sessions, which
get a copy of both. `/srv/r2/work/<site>/` is apart: r2 copies the built site there after each build, and no container of
the model sees it, so that a preview cannot change once it has been sent.

### The zones

Sessions of the model run under users of their own, never under r2 ([ADR-0016](adr/0016-the-online-zone.md),
[ADR-0018](adr/0018-the-offline-zone.md),
[ADR-0019](adr/0019-one-door-per-zone-and-a-way-back-all-or-nothing.md)): `offline` for the sites, `online` for web research (only needed with a `research` section in the configuration). For each, as root, once:

- a user `r2-<zone>` without login, with its own rootless Docker and a memory limit on its systemd slice;
- gVisor, declared in that Docker as the runtime `runsc` with `--host-uds=open --ignore-cgroups`;
- a program `/usr/local/bin/r2-<zone>-docker` that runs `docker` against that Docker with an empty environment, and the sudo
  rule `r2 ALL=(r2-<zone>) NOPASSWD: /usr/local/bin/r2-<zone>-docker`: r2 may run nothing else as this user;
- `/srv/r2/bridge-<zone>`, owned by r2, group `r2-<zone>`, mode 750, and in it `sockets`, mode 755, owned by the user
  number that r2's containers run their services under (65534 inside, the 65,534th of r2's range outside).

## 3. Images

- `image/Dockerfile.agent` (Claude Code at a pinned version, Python, git, ImageMagick), for the sites, the services and the
  short calls: built in the Docker of the owner, under the name given by `claude.image`, then given to r2's
  (`docker save | docker load`) and to that of `r2-offline`, never the reverse
  ([ADR-0038](adr/0038-the-owner-builds-the-image-they-run.md)).
- `image/Dockerfile.research`, for web research: built in the Docker of r2, under the name given by `research.image`, then
  copied to that of `r2-online`.

Nothing is downloaded while a site request is handled: whatever a build needs must be in the image or in the site's
`shared_paths`.

## 4. A private preview address per site

Each site gets `preview.<domain>`, with its own certificate, serving `/srv/r2/work/<site>/<output_dir>`. A
preprod must never be indexed and is reachable only through a private link: a key in the query string sets a
cookie, and any request without the key or the cookie is refused. With Apache:

```apache
Header always set X-Robots-Tag "noindex, nofollow"
Header always set Referrer-Policy "no-referrer"
RewriteEngine On
RewriteRule ^/\.well-known/acme-challenge/ - [L]
RewriteCond %{QUERY_STRING} !(?:^|&)k=KEY(?:&|$)
RewriteCond %{HTTP_COOKIE} !(?:^|;\s*)r2k=KEY(?:;|$)
RewriteRule ^ - [F,L]
RewriteCond %{QUERY_STRING} (?:^|&)k=KEY(?:&|$)
RewriteRule ^ - [CO=r2k:KEY:preview.example.org:43200:/:secure:httponly]
```

`KEY` is 32 random characters, stored in the file named by `preview_key_file` (readable by r2 only) and written
in the virtual host file, which is therefore mode 600. The model never sees it: the script adds the links to
the mails. Changing a key means writing a new one in both places together.

On the reference server the rest of each preview virtual host is generated from the production one, so that
redirects and headers behave the same, with the administrative paths removed.

## 5. Timers

`systemd/` holds two user units with their timers, one run a minute each:

- `r2-agent`, in the user session of r2: `python3 -I /opt/r2/agent/r2agent.py`;
- `r2-promote`, in the user session of the owner: `python3 -I /opt/r2/promote/r2promote.py`.

Each takes a lock, so runs never overlap. r2-promote also tells the admin, through `notify.py`, when the agent has been
silent for an hour ([ADR-0034](adr/0034-the-other-half-watches-the-agent.md)). Nightly rebuilds of the sites go through the same container build:
`python3 -I /opt/r2/promote/r2promote.py build <site>` from the owner's crontab.

## 6. Mailbox and senders

r2 needs a mailbox reachable by IMAP and SMTP with an application password, protected by two-step verification.
Before adding a sender, have them send a test mail and check that their provider signs with DKIM for the domain
of their address: r2 verifies the signature itself and ignores anything else. The signature must also cover what r2 reads
of a mail ([ADR-0028](adr/0028-a-mail-counts-for-what-its-signature-covers.md)), which not every provider does. Have them
**reply** to a mail too: some providers sign a new mail entirely, but leave out `In-Reply-To` in a reply. A mail that is
refused is in r2's log, with what its signature lacks; the sender is told nothing.

## 7. Putting code in service

Copy `config/r2.example.yaml` to `config/r2.yaml` and adapt it, before the first deployment.

`./deploy.sh`, run by the owner, runs the tests and the bench and copies `agent/`, `config/` and `promote/` to
`/opt/r2/` while holding the locks of the agent and of `r2-promote`, then runs the probe of the live zones. See [operations.md](operations.md).
