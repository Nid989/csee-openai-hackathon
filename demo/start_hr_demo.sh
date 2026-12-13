#!/usr/bin/env bash
# T0034: start the HR demo for the workflow recogniser (same idea as demo/start_invoice_demo.sh).
#   demo/start_hr_demo.sh
# 1. stops an old brain / pet, 2. starts recruit.demo (:8793) if it is not up and resets it (the applicant
# sheet too), 3. leaves the demo Chrome with ONE tab (recruit.demo, right half), 4. opens demo/applicants.xlsx
# in Excel, 5. starts the pet (background, log in recordings/pet.log) and the brain (here) with
# PET_RECOGNISER=model and PET_FORECAST=0 (one offer per task, as in start_both_demo.sh), so the terminal prints the probability of every stored workflow.
# Ctrl-C stops the brain; the pet is stopped on exit too. The HR site is restarted on every start and keeps running (log: recordings/hr-site.log).
set -uo pipefail
cd "$(dirname "$0")/.."
source demo/lib.sh
HR="http://127.0.0.1:8793"
mkdir -p recordings

echo "1/5 stopping an old brain, pet and agent"
pkill -f "python -m brain" 2>/dev/null
pkill -f "executor.prototype_cua_" 2>/dev/null
pkill -f "electron . --mode=overlay" 2>/dev/null
sleep 1

echo "2/5 recruit.demo"
restart_hr_site
curl -s -m 5 -X POST "$HR/__reset" >/dev/null && echo "    reset"

echo "3/5 Chrome: one tab, recruit.demo, right half"
if ! curl -s -m 2 http://127.0.0.1:9222/json/version >/dev/null; then
  nohup demo/chrome.sh "$HR/messages" > recordings/chrome.log 2>&1 &
  wait_up http://127.0.0.1:9222/json/version recordings/chrome.log
fi
uv run python - <<'EOF'
import Quartz
from playwright.sync_api import sync_playwright
HR = "http://127.0.0.1:8793"
b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
w, h = int(b.size.width), int(b.size.height)
with sync_playwright() as pw:
    browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
    pages = [p for c in browser.contexts for p in c.pages]
    keep = next((p for p in pages if p.url.startswith(HR)), None) or browser.contexts[0].new_page()
    for p in pages:
        if p is not keep:
            p.close()
    keep.goto(HR + "/messages")
    cdp = keep.context.new_cdp_session(keep)
    win = cdp.send("Browser.getWindowForTarget")["windowId"]
    cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "normal"}})
    cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"left": w // 2, "top": 33, "width": w - w // 2, "height": h - 33}})
    print(f"    {len(pages) - 1} other tab(s) closed")
EOF

echo "4/5 the applicant sheet: four new people (Not contacted), then open it in Excel"
osascript -e 'tell application "Microsoft Excel" to close workbook "applicants.xlsx" saving no' >/dev/null 2>&1
for _ in $(seq 1 30); do [ -f demo/applicants.xlsx ] && break; sleep 1; done
[ -f demo/applicants.xlsx ] || { echo "    demo/applicants.xlsx is missing (DEMO_HR_SHEET=off?): see recordings/hr-site.log"; exit 1; }
sleep 3  # the reset writes the sheet first
uv run python -m demo.seed_applicants
for _ in $(seq 1 15); do
  NEW=$(curl -s -m 2 "$HR/api/cases" | grep -o '"new": true' | wc -l | tr -d ' ')
  [ "$NEW" -ge 4 ] && break
  sleep 1
done
echo "    $NEW people are 'Not contacted'"
open -a "Microsoft Excel" demo/applicants.xlsx

echo "5/5 pet (log: recordings/pet.log) and brain"
(cd app && nohup npm start > ../recordings/pet.log 2>&1) &
PET=$!
trap 'pkill -f "electron . --mode=overlay" 2>/dev/null; kill $PET 2>/dev/null' EXIT
echo
echo "Ready. Try one of the stored HR tasks by hand:"
echo "  outreach: take a 'Not contacted' name from Excel, then People -> search the name -> open the profile -> Connect."
echo "            The pet offers after that first Connect; on yes the agent does the other people."
echo "  invite:   open a LinkedIn message, then Calendar -> pick a slot -> Send invite"
echo "  reminder: open a mail, then Calendar -> type a reminder -> Set reminder"
echo "  status:   open a message, then Applicants -> type a status -> Save"
echo "Recognition log below. Ctrl-C stops the brain and the pet."
echo
PET_RECOGNISER=model PET_FORECAST=0 PET_WORKBOOK=applicants.xlsx uv run python -m brain 2>&1 | grep --line-buffered -v "^\[langfuse\]"
