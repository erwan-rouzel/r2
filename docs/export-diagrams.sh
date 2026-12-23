#!/bin/sh
# Regenerates docs/diagrams/<name>.light.svg and <name>.dark.svg from the *.drawio sources
# (draw.io on the command line, container without network). Transparent background.
# draw.io exports light-dark(light, dark) colors; two SVGs with fixed colors are derived from them, shown in the
# Markdown with <picture> to follow the theme chosen on GitHub (and not that of the reader's system):
#   <picture>
#     <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/<name>.dark.svg">
#     <img alt="…" src="docs/diagrams/<name>.light.svg">
#   </picture>
# Run after every change to a .drawio, then commit the .drawio and its two .svg together.
# Usage: sh docs/export-diagrams.sh [png]     (png: also writes a preview .png to $PREVIEW_DIR, /tmp by default)
set -eu
D=$(cd "$(dirname "$0")/diagrams" && pwd)
: "${DOCKER_HOST:=unix:///run/user/$(id -u)/docker.sock}"; export DOCKER_HOST
IMG=rlespinasse/drawio-desktop-headless:latest
# A color: rgb(...), #hex or name.
C='([a-z]+\([^)]*\)|[^(),]+)'
for f in "$D"/*.drawio; do
  n=$(basename "$f" .drawio)
  docker run --rm --network none --shm-size=1g -e HOME=/tmp -v "$D:/data" -w /data "$IMG" -x -f svg -t -b 10 -o "$n.auto.svg" "$n.drawio" 2>&1 | grep -E -- 'rror' || true
  sed -E "s/light-dark\($C, *$C\)/\1/g; s/color-scheme: light dark/color-scheme: light/" "$D/$n.auto.svg" > "$D/$n.light.svg"
  sed -E "s/light-dark\($C, *$C\)/\2/g; s/color-scheme: light dark/color-scheme: dark/" "$D/$n.auto.svg" > "$D/$n.dark.svg"
  rm "$D/$n.auto.svg"
  if grep -q 'light-dark' "$D/$n.light.svg" "$D/$n.dark.svg"; then echo "ERROR: light-dark() remaining in $n" >&2; exit 1; fi
  echo "$n.drawio -> $n.light.svg, $n.dark.svg"
  if [ "${1:-}" = png ]; then
    docker run --rm --network none --shm-size=1g -e HOME=/tmp -v "$D:/data" -w /data "$IMG" -x -f png -t -b 10 -s 1.5 -o "$n.preview.png" "$n.drawio" 2>&1 | grep -E -- 'rror' || true
    mv "$D/$n.preview.png" "${PREVIEW_DIR:-/tmp}/" && echo "preview: ${PREVIEW_DIR:-/tmp}/$n.preview.png"
  fi
done
