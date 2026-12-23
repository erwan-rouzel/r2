#!/bin/sh
# Install or update mail-relay (run as root): code in /opt, config and secrets in /etc, systemd service,
# Apache proxy modules. Idempotent. Site vhosts are changed separately (deploy/ of each site).
# Usage: sudo sh bricks/mail-relay/install.sh [directory holding the SMTP passwords, one <site>.password per site]
# Needs config.toml next to this script (copy config.example.toml and adapt it).
set -eu
[ "$(id -u)" = 0 ] || { echo "Run with sudo." >&2; exit 1; }
src=$(cd "$(dirname "$0")" && pwd)
passwords=${1:-}
[ -f "$src/config.toml" ] || { echo "config.toml not found next to this script (copy config.example.toml)." >&2; exit 1; }

install -d -o root -g root -m 755 /opt/mail-relay
install -o root -g root -m 644 "$src/mail_relay.py" /opt/mail-relay/mail_relay.py
install -d -o root -g root -m 700 /etc/mail-relay /etc/mail-relay/secrets
install -o root -g root -m 600 "$src/config.toml" /etc/mail-relay/config.toml

# Secrets: HMAC key generated once; SMTP passwords copied from the directory given as argument, if any.
[ -s /etc/mail-relay/secrets/hmac-key ] || { head -c 32 /dev/urandom | base64 > /etc/mail-relay/secrets/hmac-key; }
if [ -n "$passwords" ]; then
  for f in "$passwords"/*.password; do
    [ -f "$f" ] && install -o root -g root -m 600 "$f" "/etc/mail-relay/secrets/$(basename "$f")"
  done
fi
chmod 600 /etc/mail-relay/secrets/*

install -o root -g root -m 644 "$src/mail-relay.service" /etc/systemd/system/mail-relay.service
systemctl daemon-reload
systemctl enable mail-relay.service >/dev/null 2>&1
systemctl restart mail-relay.service

a2enmod -q proxy proxy_http headers
apache2ctl configtest
systemctl reload apache2

sleep 1
systemctl --no-pager --lines=5 status mail-relay.service | sed -n '1,12p'
echo "mail-relay installed."
