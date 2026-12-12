#!/usr/bin/env bash
# Launch Google Chrome for the demo: CDP on 9222, dedicated profile, mock site open.
# Start the site first:  uv run python -m demo.site
# The --disable-*background* flags keep the page painting while it is behind other windows, so the CUA
# lane's background screenshots (cua-driver) are not blank.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
URL="${1:-http://127.0.0.1:8790/}"
exec "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port=9222 \
  --user-data-dir="$DIR/.chrome-profile" \
  --no-first-run --no-default-browser-check \
  --disable-backgrounding-occluded-windows --disable-renderer-backgrounding \
  --disable-background-timer-throttling \
  --window-position=760,60 --window-size=900,820 \
  "$URL"
