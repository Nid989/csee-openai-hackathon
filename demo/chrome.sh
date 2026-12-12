#!/usr/bin/env bash
# Launch Google Chrome for the demo: CDP on 9222, dedicated profile, mock site open.
# Start the site first:  uv run python -m demo.site
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
URL="${1:-http://127.0.0.1:8790/}"
exec "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port=9222 \
  --user-data-dir="$DIR/.chrome-profile" \
  --no-first-run --no-default-browser-check \
  --window-position=760,60 --window-size=900,820 \
  "$URL"
