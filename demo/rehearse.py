# ruff: noqa: E501
"""Play the HUMAN for the demo's hand-done leads (PLAN_Reconciled_V2 §10 step 3), with real input.

    uv run python -m demo.reset --clean
    uv run python -m demo.rehearse                       # leads.xlsx: L001, L002, end to end
    uv run python -m demo.rehearse --workbook leads-fresh-reordered.xlsx --leads N001 --stop-at-search

Per lead, like a person at the keyboard:
  Excel   select the Name cell (AppleScript) and press Cmd+C (System Events, Excel frontmost)
  Chrome  click the search box, Cmd+V (System Events, demo Chrome frontmost), submit, open the
          profile whose company matches the sheet, Message, type the message, Send
  Excel   type "Sent" into the Status cell (System Events keystrokes + Return)
then a pause, so the pet sees a natural break. Chrome is driven through its own Playwright CDP
connection (clicks over CDP are trusted input events); the demo Chrome is raised by PID, so the
user's normal Chrome is never touched. Needs Accessibility for System Events (granted on the demo Mac).
"""

from __future__ import annotations

import argparse
import asyncio
import subprocess
import time

from playwright.async_api import async_playwright

from sensor.api import ExcelSource

SITE = "http://127.0.0.1:8790"
CDP = "http://127.0.0.1:9222"
MESSAGE = "Hi {first}, I help teams like {company} save time on repetitive outreach. Worth a quick chat?"
SETTLE = 1.6  # s the sensor needs to see a copy / cell edit while Excel is frontmost (400 ms poll + AppleScript)


def say(msg: str) -> None:
    print(f"[rehearse] {time.strftime('%H:%M:%S')} {msg}", flush=True)


def osa(script: str, *args: str, timeout: float = 20) -> str:
    p = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"osascript failed: {p.stderr.strip()}")
    return p.stdout.strip()


def chrome_pid() -> int:
    out = subprocess.run(["pgrep", "-f", "remote-debugging-port=9222"], capture_output=True, text=True).stdout.split()
    pids = [int(x) for x in out]
    for pid in pids:  # the main process, not a helper
        cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
        if "Helper" not in cmd and "Google Chrome" in cmd:
            return pid
    raise RuntimeError("demo Chrome (CDP 9222) is not running: demo/chrome.sh")


def front_pid(pid: int) -> None:
    osa(f'tell application "System Events" to set frontmost of (first process whose unix id is {pid}) to true')


def front_excel(workbook: str) -> None:
    osa(
        'on run argv\n tell application "Microsoft Excel"\n activate\n activate object workbook (item 1 of argv)\n end tell\nend run',
        workbook,
    )


def keystroke(chars: str, command: bool = False) -> None:
    using = " using command down" if command else ""
    osa(f'on run argv\n tell application "System Events" to keystroke (item 1 of argv){using}\nend run', chars)


def key_code(code: int) -> None:
    osa(f'tell application "System Events" to key code {code}')


def col_letter(idx: int) -> str:
    s = ""
    idx += 1
    while idx:
        idx, r = divmod(idx - 1, 26)
        s = chr(65 + r) + s
    return s


def select_cell(workbook: str, sheet: str, address: str) -> None:
    osa(
        'on run argv\n tell application "Microsoft Excel"\n'
        ' activate object worksheet (item 2 of argv) of workbook (item 1 of argv)\n'
        ' select range (item 3 of argv) of worksheet (item 2 of argv) of workbook (item 1 of argv)\n'
        ' end tell\nend run',
        workbook, sheet, address,
    )


def header_index(columns: list[str], name: str) -> int:
    return next(i for i, c in enumerate(columns) if c.strip().lower() == name.lower())


async def do_lead(page, workbook: str, sheet: str, lead_id: str, pid: int, stop_at: str | None) -> None:
    snap = ExcelSource(workbook, sheet).snapshot()
    rec = next(r for r in snap.records if r.id == lead_id)
    get = {k.strip().lower(): v for k, v in rec.fields.items()}
    name, company = get.get("name", ""), get.get("company", "")
    name_cell = f"{col_letter(header_index(snap.columns, 'Name'))}{rec.row}"
    status_cell = f"{col_letter(header_index(snap.columns, 'Status'))}{rec.row}"
    say(f"{lead_id} {name} ({company}): copy {name_cell} in Excel")

    # 1. Excel: select the Name cell and copy it
    front_excel(workbook)
    await asyncio.sleep(0.6)
    select_cell(workbook, sheet, name_cell)
    await asyncio.sleep(0.8)
    keystroke("c", command=True)
    await asyncio.sleep(SETTLE)

    # 2. Chrome: search by pasting, open the right profile
    front_pid(pid)
    await asyncio.sleep(0.5)
    if page.url.rstrip("/") != SITE:  # e.g. a conversation page the pet left open after a send
        await page.goto(f"{SITE}/", wait_until="load")
    await page.bring_to_front()
    box = page.get_by_test_id("search-input")
    await box.click()
    await box.fill("")
    await asyncio.sleep(0.3)
    keystroke("v", command=True)
    await asyncio.sleep(0.7)
    typed = await box.input_value()
    if typed.strip() != name:
        raise RuntimeError(f"paste did not land in the search box: {typed!r} (expected {name!r})")
    if stop_at == "search":
        say(f"{lead_id}: stopped after pasting the name into the search box")
        return
    await page.get_by_test_id("search-submit").click()
    await page.wait_for_load_state("load")
    await page.wait_for_selector('[data-testid^="result-"], [data-testid="no-results"]')
    await asyncio.sleep(0.8)
    results = page.locator('a[data-testid^="result-"]')
    pick = None
    for i in range(await results.count()):
        item = results.nth(i)
        n = (await item.locator('[data-field="name"]').inner_text()).strip()
        c = (await item.locator('[data-field="company"]').inner_text()).strip()
        if n.lower() == name.lower() and (not company or c.lower() == company.lower()):
            pick = item
            break
    if pick is None:
        raise RuntimeError(f"no profile for {name} at {company}")
    await pick.click()
    await page.wait_for_load_state("load")
    await asyncio.sleep(0.8)
    await page.get_by_test_id("message-button").click()
    await asyncio.sleep(0.8)
    if stop_at == "compose":
        say(f"{lead_id}: stopped at the empty compose panel")
        return

    # 3. type and send
    text = MESSAGE.format(first=name.split()[0], company=company or "yours")
    msg = page.get_by_test_id("message-input")
    await msg.click()
    await page.keyboard.type(text, delay=8)
    await asyncio.sleep(0.4)
    await page.get_by_test_id("send-button").click()
    await page.wait_for_selector('[data-testid="msg-sent"]')
    await asyncio.sleep(1.0)
    say(f"{lead_id}: message sent")

    # 4. Excel: type Sent into Status
    front_excel(workbook)
    await asyncio.sleep(0.6)
    select_cell(workbook, sheet, status_cell)
    await asyncio.sleep(0.6)
    keystroke("Sent")
    key_code(36)  # Return commits the cell
    await asyncio.sleep(SETTLE)
    say(f"{lead_id}: Status = Sent ({status_cell})")


async def rehearse(workbook: str, sheet: str, leads: list[str], pause: float, stop_at: str | None) -> None:
    pid = chrome_pid()
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(CDP)
        pages = [p for c in browser.contexts for p in c.pages]
        page = next((p for p in pages if p.url.startswith(SITE)), None) or pages[0]
        for i, lead in enumerate(leads):
            await do_lead(page, workbook, sheet, lead, pid, stop_at if i == len(leads) - 1 else None)
            if i < len(leads) - 1:
                say(f"pause {pause:.1f} s")
                await asyncio.sleep(pause)
        # leave the playwright connection without closing the user's (demo) Chrome
    say("done")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workbook", default="leads.xlsx")
    ap.add_argument("--sheet", default="Leads")
    ap.add_argument("--leads", default="L001,L002", help="comma separated LeadIDs")
    ap.add_argument("--pause", type=float, default=2.5, help="s between leads (natural break)")
    ap.add_argument("--stop-at-compose", action="store_true", help="last lead: stop after clicking Message")
    ap.add_argument("--stop-at-search", action="store_true",
                    help="last lead: stop after pasting the name into the search box (first 3 steps)")
    a = ap.parse_args()
    asyncio.run(rehearse(a.workbook, a.sheet, [x.strip() for x in a.leads.split(",") if x.strip()], a.pause,
                         "search" if a.stop_at_search else "compose" if a.stop_at_compose else None))


if __name__ == "__main__":
    main()
