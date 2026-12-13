#!/usr/bin/env bash
# LATEST DEMO FLOW (2026-12-12): this is the script we run for the demo.
# T0034: start BOTH demos for the workflow recogniser with one pet and one brain: the ERP x invoices
# (demo/start_invoice_demo.sh) and the HR outreach (demo/start_hr_demo.sh).
#   demo/start_both_demo.sh
# 1. stops an old brain / pet, 2. ERP (:8792) up and emptied, 6 PDFs fresh in ~/Desktop/Invoices,
# 3. recruit.demo (:8793) up and reset, 4. the demo Chrome with TWO windows (ERP invoice list, recruit.demo), right half,
# 5. Finder on the invoices (left half) and the applicant sheet in Excel, 6. pet (log: recordings/pet.log) and the
# brain (here) with PET_RECOGNISER=model and PET_FORECAST=0 (the T0030 forecast stays quiet: one offer per task, ours). Ctrl-C stops the brain; the pet is stopped on exit too.
set -uo pipefail
cd "$(dirname "$0")/.."
source demo/lib.sh
ERP="http://127.0.0.1:8792"
HR="http://127.0.0.1:8793"
mkdir -p recordings

echo "1/6 stopping an old brain, pet and agent"
pkill -f "python -m brain" 2>/dev/null
pkill -f "executor.prototype_cua_" 2>/dev/null
pkill -f "electron . --mode=overlay" 2>/dev/null
sleep 1

echo "2/6 ERP and the invoices folder on the Desktop"
if ! curl -s -m 2 "$ERP/api/invoices" >/dev/null; then
  nohup npm --prefix demo/erp run dev > recordings/erp-dev.log 2>&1 &
  wait_up "$ERP/api/invoices" recordings/erp-dev.log
fi
curl -s -m 5 -X POST "$ERP/__reset" >/dev/null && echo "    emptied"
INV="${INVOICES_DIR:-$HOME/Desktop/Invoices}"
mkdir -p "$INV" && rm -f "$INV"/*.pdf "$INV"/status.json && cp demo/invoices/0*.pdf "$INV"/
echo "    $(ls "$INV"/*.pdf | wc -l | tr -d ' ') invoice PDFs fresh in $INV"

echo "3/6 recruit.demo"
restart_hr_site
curl -s -m 5 -X POST "$HR/__reset" >/dev/null && echo "    reset"

echo "4/6 Chrome: two windows (ERP, recruit.demo), right half"
if ! curl -s -m 2 http://127.0.0.1:9222/json/version >/dev/null; then
  nohup demo/chrome.sh "$ERP/invoices" > recordings/chrome.log 2>&1 &
  wait_up http://127.0.0.1:9222/json/version recordings/chrome.log
fi
if ! curl -s -m 2 http://127.0.0.1:9222/json | grep -q '"type": "page"'; then  # Chrome runs without a window: open one
  curl -s -m 5 -X PUT "http://127.0.0.1:9222/json/new?$ERP/invoices" >/dev/null; sleep 1
fi
uv run python - <<'EOF'
import Quartz
from playwright.sync_api import sync_playwright
ERP, HR = "http://127.0.0.1:8792", "http://127.0.0.1:8793"
b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
w, h = int(b.size.width), int(b.size.height)
with sync_playwright() as pw:
    browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = browser.contexts[0]
    pages = [p for c in browser.contexts for p in c.pages]
    erp = next((p for p in pages if p.url.startswith(ERP)), None) or ctx.new_page()
    for p in pages:
        if p is not erp:
            p.close()
    erp.goto(ERP + "/invoices")
    root = browser.new_browser_cdp_session()
    root.send("Target.createTarget", {"url": HR + "/messages", "newWindow": True})  # its own window: one tab per window
    hr = None
    for _ in range(50):
        hr = next((p for c in browser.contexts for p in c.pages if p.url.startswith(HR)), None)
        if hr:
            break
        erp.wait_for_timeout(200)
    # both on the right half; the outreach window sits a little lower, so the ERP window's title bar stays reachable
    if not hr:
        print("    the recruit.demo window did not open: open http://127.0.0.1:8793/messages by hand")
    for page, top in ((erp, 33), (hr, 93)):
        if not page:
            continue
        cdp = page.context.new_cdp_session(page)
        win = cdp.send("Browser.getWindowForTarget")["windowId"]
        cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "normal"}})
        cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"left": w // 2, "top": top, "width": w - w // 2, "height": h - top}})
    erp.bring_to_front()
    print("    two windows: ERP invoice list (in front), recruit.demo behind it")
EOF

echo "5/6 Finder on $INV (left half) and the applicant sheet in Excel"
osascript -e 'tell application "Preview" to close every window' 2>/dev/null
osascript -e 'tell application "Finder" to close every window' 2>/dev/null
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
open -g -a "Microsoft Excel" demo/applicants.xlsx
W=$(uv run python -c "import Quartz; b=Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()); print(int(b.size.width)//2, int(b.size.height))")
HALF=${W% *}; H=${W#* }
osascript <<EOF
tell application "Finder"
  set w to make new Finder window to (POSIX file "$INV" as alias)
  set current view of w to list view
  set bounds of w to {0, 33, $HALF, $H}
end tell
EOF

echo "6/6 pet (log: recordings/pet.log) and brain"
(cd app && nohup npm start > ../recordings/pet.log 2>&1) &
PET=$!
trap 'pkill -f "electron . --mode=overlay" 2>/dev/null; kill $PET 2>/dev/null' EXIT
echo
echo "Ready. Two things to try by hand:"
echo "  invoice:  open a PDF from Finder, in the ERP window click '+ Neue Rechnung' and start typing."
echo "  outreach: take a 'Not contacted' name from Excel, in the recruit.demo window People -> search -> profile -> Connect."
echo "The pet offers once it is sure; after an answer or a run, recognition starts again from zero."
echo "Recognition log below. Ctrl-C stops the brain and the pet."
echo
PET_RECOGNISER=model PET_FORECAST=0 PET_WORKBOOK=applicants.xlsx uv run python -m brain 2>&1 | grep --line-buffered -v "^\[langfuse\]"
