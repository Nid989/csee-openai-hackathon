#!/usr/bin/env bash
# T0032: start the invoice demo from scratch.
#   demo/start_invoice_demo.sh
# 1. stops an old brain / pet / takeover, 2. empties the ERP and copies the 6 PDFs fresh to ~/Desktop/Invoices, 3. closes every PDF and
# Finder window, 4. leaves the demo Chrome with ONE tab (ERP invoice list, right half), 5. opens Finder on
# ~/Desktop/Invoices (left half), 6. starts the pet (background, log in recordings/pet.log) and the brain (here) with
# PET_RECOGNISER=model: the notch lists the top 3 workflows with their odds, the terminal prints every probability.
# Ctrl-C stops the brain; the pet is stopped on exit too.
set -uo pipefail
cd "$(dirname "$0")/.."
source demo/lib.sh
ROOT="$(pwd)"
ERP="http://127.0.0.1:8792"
mkdir -p recordings

echo "1/6 stopping an old brain, pet and takeover"
pkill -f "python -m brain" 2>/dev/null
pkill -f "executor.prototype_scripted_invoices" 2>/dev/null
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

echo "3/6 closing PDFs and Finder windows"
osascript -e 'tell application "Preview" to close every window' 2>/dev/null
osascript -e 'tell application "Finder" to close every window' 2>/dev/null

echo "4/6 Chrome: one tab, the ERP, right half"
if ! curl -s -m 2 http://127.0.0.1:9222/json/version >/dev/null; then
  nohup demo/chrome.sh "$ERP/invoices" > recordings/chrome.log 2>&1 &
  wait_up http://127.0.0.1:9222/json/version recordings/chrome.log
fi
uv run python - <<'EOF'
import Quartz
from playwright.sync_api import sync_playwright
ERP = "http://127.0.0.1:8792"
b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
w, h = int(b.size.width), int(b.size.height)
with sync_playwright() as pw:
    browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
    pages = [p for c in browser.contexts for p in c.pages]
    keep = next((p for p in pages if p.url.startswith(ERP)), None) or browser.contexts[0].new_page()
    for p in pages:
        if p is not keep:
            p.close()
    keep.goto(ERP + "/invoices")
    cdp = keep.context.new_cdp_session(keep)
    win = cdp.send("Browser.getWindowForTarget")["windowId"]
    cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "normal"}})
    cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"left": w // 2, "top": 33, "width": w - w // 2, "height": h - 33}})
    print(f"    {len(pages) - 1} other tab(s) closed")
EOF

echo "5/6 Finder on $INV, left half"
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
echo "Ready: open a PDF from Finder, click '+ Neue Rechnung' and start typing. The pet offers once it knows the invoice."
echo "Recognition log below. Ctrl-C stops the brain and the pet."
echo
PET_RECOGNISER=model uv run python -m brain 2>&1 | grep --line-buffered -v "^\[langfuse\]"
