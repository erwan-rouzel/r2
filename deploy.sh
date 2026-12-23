#!/bin/sh
# Puts the code of this repository into service in /opt/r2 (run by the site owner, after committing).
# 1) every check must pass (check.sh); 2) the copy is made while the lock of r2-agent is held:
#    no timer run reads a half-copied version (a run in progress is waited for first), and that of r2-promote too;
# 3) the probe checks on the live system that each zone refuses what it must (docs/adr/0017).
set -eu
cd "$(dirname "$0")"
./check.sh || { echo "Checks failed: nothing is copied."; exit 1; }
mkdir -p ~/.local/state
exec 9>> ~/.local/state/r2-promote.lock
flock -w 900 9 || { echo "A publication or a build is under way: nothing is copied, run this again later."; exit 1; }
sudo -n -u r2 flock /srv/r2/threads/.lock sh -c 'touch /srv/r2/log/alive; echo held; sleep 10' | {
  read -r held
  [ "$held" = held ] || { echo "Lock of r2 not obtained: nothing is copied."; exit 1; }
  cp -r agent config promote ARCHITECTURE.md /opt/r2/
  rm -rf /opt/r2/agent/__pycache__
  echo "Copied to /opt/r2 (lock held). The next timer run picks up this version."
}
exec 9>&-
sudo -n -u r2 python3 -I /opt/r2/agent/probe.py || {
  echo "The new version is in service, but a zone does not hold as it should: see the lines FAILED above."; exit 1; }
