#!/usr/bin/env bash
# SCENARIO=real ./run_cua_replay.sh [--record] [--notch]  -> Marble Cognition + SAP SE via Google/website/LinkedIn (scenario_real.js)
# Runs cua_replay.js through cua-driver. Usage: ./run_cua_replay.sh [--record] [--keep]
#   --record  also record a video with cua-driver        --keep  leave the Chrome windows open (default: close them)
# Needs: cua-driver (or the helper path below) with macOS Accessibility + Screen Recording granted, Google Chrome, jq, python3.
# Takes over mouse/keyboard focus while it runs (copy and paste are real: triple-click to mark, cmd+C, cmd+V). Do not touch the Mac.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CRM="$(cd "$HERE/.." && pwd)"
DRIVER="${CUA_DRIVER:-$(command -v cua-driver || echo "/Applications/Cua Spaces.app/Contents/Helpers/cua-driver")}"
KEEP=0; REC=0
for a in "$@"; do [[ "$a" == "--keep" ]] && KEEP=1; [[ "$a" == "--record" ]] && REC=1; done

# 1. __ROOT__ -> url-encoded "use cases/crm" (contains a space), __PHASE__ -> company | contacts, wrapped as the JSON argument
args_for() {
  python3 - "$HERE" "$CRM" "$1" "${SCENARIO:-fennel}" <<'PY'
import json, sys, urllib.parse
here, crm, phase, scen = sys.argv[1:5]
s = open(here + "/cua_replay.js", encoding="utf-8").read()
if scen in ("marble", "sap"):   # same helpers, other story: helpers (everything before `const got`) + scenario_<name>.js
    s = s[:s.index("const got = {};")] + "const got = {};\n" + open(here + "/scenario_" + scen + ".js", encoding="utf-8").read()
s = s.replace("__ROOT__", urllib.parse.quote(crm)).replace("__PHASE__", phase).replace("__FINDER__", "firma")
print(json.dumps({"session": "gtm-1", "timeout_ms": 120000, "max_calls": 500, "script": s}))
PY
}

"$DRIVER" permissions status        # must show Accessibility + Screen Recording as granted
"$DRIVER" status >/dev/null 2>&1 || { echo "starting daemon..."; ("$DRIVER" serve >/tmp/cua-serve.log 2>&1 &); sleep 3; }

# the script opens one Chrome window per page; close only those (their URL is inside this folder) when done
cleanup() {
  [[ -n "${TILER:-}" ]] && kill "$TILER" 2>/dev/null || true
  osascript -e 'tell application "Google Chrome" to close (every window whose URL of active tab contains "/use%20cases/crm/")' >/dev/null 2>&1 || true
}
osascript -e 'tell application "Google Chrome" to close (every window whose URL of active tab contains "/use%20cases/crm/")' >/dev/null 2>&1 || true   # leftovers
(( KEEP )) || trap cleanup EXIT

# 2. window layout: CRM on the left half, every source page on the right half (Chrome ignores window-size flags,
#    so a watcher tiles each new window as soon as it appears)
SKIP="$("$DRIVER" list_windows '{"app":"Google Chrome"}' | jq -r '[.windows[].window_id]|join(",")')"
FULL="$("$DRIVER" list_windows '{"app":"Google Chrome"}' | jq -c '[.windows[]|select(.bounds.width>1000)][0].bounds // {x:0,y:33,width:1512,height:949}')"
tile() {
  set +e +u +o pipefail                       # a failed poll must not end the watcher
  local half y h; half=$(jq -r '.width/2|floor' <<<"$FULL"); y=$(jq -r '.y|floor' <<<"$FULL"); h=$(jq -r '.height|floor' <<<"$FULL")
  while true; do
    "$DRIVER" list_windows '{"app":"Google Chrome"}' 2>/dev/null | jq -c --arg skip ",$SKIP," '.windows[]|(.window_id|tostring) as $id|select(.title!="" and (($skip|contains(","+$id+","))|not))' 2>/dev/null |
    while read -r w; do
      id=$(jq -r .window_id <<<"$w"); pid=$(jq -r .pid <<<"$w"); wid=$(jq -r .bounds.width <<<"$w"); title=$(jq -r .title <<<"$w")
      x=$half; [[ "$title" == "Ship IT CRM" ]] && x=0
      if [[ "$wid" != "$half" ]]; then
        "$DRIVER" set_window_frame "{\"pid\":$pid,\"window_id\":$id,\"x\":$x,\"y\":$y,\"width\":$half,\"height\":$h}" >/dev/null 2>&1 || true
      fi
    done
    sleep 0.4
  done
}
tile & TILER=$!

if [[ "${SCENARIO:-fennel}" == fennel ]]; then
# 3. stage for the "open it from Finder" side step: a browser window (right half) is the last-used Chrome window, so that Chrome
#    opens the file as a tab there; Finder shows the registry folder on top of it and is frontmost with that window key
"$DRIVER" launch_app '{"bundle_id":"com.google.Chrome","creates_new_application_instance":true,"additional_arguments":["--new-window","https://www.google.com/?hl=de"]}' >/dev/null
sleep 3
osascript -e 'tell application "Google Chrome" to activate' >/dev/null 2>&1
open -a Finder "$CRM/data/sites/registerportal/firma"; sleep 1.5
FPID="$("$DRIVER" list_windows '{"app":"Finder"}' | jq -r '[.windows[]|select(.title=="firma")][0].pid')"
FWID="$("$DRIVER" list_windows '{"app":"Finder"}' | jq -r '[.windows[]|select(.title=="firma")][0].window_id')"
HALF=$(jq -r '.width/2|floor' <<<"$FULL")
"$DRIVER" set_window_frame "{\"pid\":$FPID,\"window_id\":$FWID,\"x\":$((HALF+40)),\"y\":160,\"width\":$((HALF-80)),\"height\":480}" >/dev/null 2>&1 || true
osascript -e 'tell application "Finder" to activate' >/dev/null 2>&1
sleep 1

fi

if (( REC )); then
  OUT="$HERE/video/cua-run-$(date +%H%M%S)"
  REC_T0=$(python3 -c 'import time;print(int(time.time()*1000))')
  "$DRIVER" recording start --video "$OUT"
fi

[[ "${SCENARIO:-fennel}" == marble ]] && DEFAULT_PHASES="marble-company marble-felix marble-christophe"
[[ "${SCENARIO:-fennel}" == sap ]] && DEFAULT_PHASES="sap-company sap-person"
for PHASE in ${PHASES:-${DEFAULT_PHASES:-company company2 contacts}}; do
  echo "== phase: $PHASE"
  "$DRIVER" call run_script "$(args_for "$PHASE")" | tee "/tmp/cua-replay-$PHASE.json" | jq -c "{ok, error, value, console}"
  jq -e .ok "/tmp/cua-replay-$PHASE.json" >/dev/null || { echo "phase $PHASE failed (full output: /tmp/cua-replay-$PHASE.json)"; break; }
done

if (( REC )); then
  "$DRIVER" recording stop
  "$DRIVER" recording status                # look for $OUT/recording.mp4
  if [[ "${SCENARIO:-fennel}" == marble ]]; then   # steps of the first example (Marble Cognition) for the notch offer
    sleep 3; python3 "$HERE/extract_run_steps.py" "$OUT/recording.mp4" "$REC_T0" steps-marble || true
  fi
fi

kill "$TILER" 2>/dev/null || true   # stop the window tiler (also with --keep)

# --notch: after the first example, the notch app pops up an offer with the steps recorded above ("Do for me")
if [[ " $* " == *" --notch "* ]]; then
  APP="$(cd "$HERE/../../.." && pwd)/app"
  pkill -f "scripts/fake-brain.mjs" 2>/dev/null || true
  (cd "$APP" && nohup node scripts/fake-brain.mjs --flow crm --steps "$HERE/steps-marble" >/tmp/fake-brain.log 2>&1 &)
  sleep 1
  (cd "$APP" && nohup npm start >/tmp/notch-app.log 2>&1 &)
  echo "notch app starting; the offer with the recorded steps appears in a few seconds (logs: /tmp/notch-app.log, /tmp/fake-brain.log)"
fi
