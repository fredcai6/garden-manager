#!/usr/bin/env bash
# Screenshot the pages of a built site with headless Chromium, for a quick visual check.
#   scripts/screenshot.sh site/demo /tmp/shots [width] [height]
# Set CHROME to a chromium/chrome binary; otherwise it looks in the Playwright cache.
set -euo pipefail
site=$(realpath "$1"); out=$2; w=${3:-1280}; h=${4:-2600}
CHROME=${CHROME:-$(ls ~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell 2>/dev/null | tail -1)}
[ -x "$CHROME" ] || { echo "no chromium found; set CHROME=/path/to/chrome" >&2; exit 1; }
mkdir -p "$out"
for page in "$site"/*.html $(ls "$site"/plants/*.html | head -3); do
  name=$(realpath --relative-to="$site" "$page" | tr / _ | sed "s/.html$/-$w.png/")
  "$CHROME" --headless --no-sandbox --hide-scrollbars --force-device-scale-factor=1 \
    --window-size="$w,$h" --screenshot="$out/$name" "file://$page" >/dev/null 2>&1
  echo "$out/$name"
done
