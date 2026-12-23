#!/bin/sh
# Every check of the repository, at the same time (4 at once): lint, each test file, the bench of the frame, the
# mail-relay brick. No Docker, no network, no model. Run by the CI, by deploy.sh and before each push.
set -u
cd "$(dirname "$0")"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
{
  echo "ruff check agent promote bench tests bricks/mail-relay"
  echo "python3 bench/scenarios.py"
  echo "cd bricks/mail-relay && python3 -I -m unittest discover -s tests"
  for t in tests/test_*.py; do echo "python3 -W ignore -m unittest discover -s tests -p $(basename "$t")"; done
} | OUT=$out xargs -P 4 -d '\n' -I{} sh -c '
  f=$(mktemp "$OUT/XXXXXX")
  sh -c "$1" > "$f" 2>&1 && exit 0
  { echo "FAILED: $1"; tail -40 "$f"; } >> "$OUT/failed"; exit 1' _ {} || { cat "$out/failed"; exit 1; }
echo "$(cat "$out"/* | awk '/^Ran /{n += $2} END {print n}') tests, the bench and the lint pass."
