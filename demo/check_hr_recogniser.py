# ruff: noqa: E501
"""Scripted check of the workflow recogniser on the real HR site (T0034). No pet, no brain, no model, no Excel.

    uv run python -m demo.check_hr_recogniser            # all scenarios
    uv run python -m demo.check_hr_recogniser outreach   # one of: outreach invite reminder status

It starts recruit.demo in this process (:8793, Excel sync and applicant answers off) and a headless Google Chrome
with CDP on :9444, runs brain/workflow_watch.py on them and plays each stored HR task by hand-like clicks.
The frontmost app is faked through WATCH_FRONT_FILE. Port 8793 must be free (stop the HR site first); the pet, the brain and the demo Chrome may keep running.
Prints the recogniser's log and, per scenario, which workflow was offered. Exit code 1 if one is wrong.
"""

import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
from pathlib import Path

FRONT = Path(tempfile.mkdtemp()) / "front.json"
CDP_PORT = 9444  # not the demo Chrome's 9222, so this check can run beside a running demo
os.environ.update(WATCH_FRONT_FILE=str(FRONT), PET_DECIDE="0", DEMO_HR_REPLIES="off", DEMO_HR_SHEET="off", PET_CDP_URL=f"http://127.0.0.1:{CDP_PORT}")
SITE = "http://127.0.0.1:8793"
CHROME, EXCEL = "com.google.Chrome", "com.microsoft.Excel"
PAUSE = 1.8  # longer than the watcher's poll and settle time


def front(bundle: str, title: str = "") -> None:
    FRONT.write_text(json.dumps({"bundle": bundle, "title": title}))


async def outreach(page, offers: list[str], message: bool = False) -> str:
    front(EXCEL, "applicants.xlsx")  # the name is read in the sheet
    await asyncio.sleep(PAUSE)
    front(CHROME)
    await page.goto(SITE + "/people")
    await asyncio.sleep(PAUSE)
    await page.get_by_test_id("people-search").fill("Clara Winter")
    await page.get_by_test_id("people-search-submit").click()
    await asyncio.sleep(PAUSE)
    await page.get_by_test_id("person-A01").click()
    await asyncio.sleep(PAUSE)
    early = list(offers)  # the look-alike workflows must hold the offer back until the first Connect
    if message:  # the optional message box on the profile must not hold the offer back
        await page.get_by_test_id("connect-message").fill("Hello Clara, I would like to connect about our Data Engineer role.")
        await asyncio.sleep(PAUSE)
    await page.get_by_test_id("connect-button").click()
    return f"offered before Connect: {early}" if early else ""


async def outreach_message(page, offers: list[str]) -> str:
    return await outreach(page, offers, message=True)


async def invite(page, offers: list[str]) -> str:
    front(CHROME)
    await page.goto(SITE + "/messages/A02")  # Jonas: "Dienstag um zehn passt super"
    await asyncio.sleep(PAUSE)
    await page.goto(SITE + "/calendar")
    await asyncio.sleep(PAUSE)
    await page.get_by_test_id("invite-slot").select_option(index=1)
    await asyncio.sleep(PAUSE)
    await page.get_by_test_id("invite-send").click()
    return ""


async def reminder(page, offers: list[str]) -> str:
    front(CHROME)
    await page.goto(SITE + "/mail/A15")  # Malik: no reply for 8 days
    await asyncio.sleep(PAUSE)
    await page.goto(SITE + "/calendar")
    await asyncio.sleep(PAUSE)
    await page.get_by_test_id("reminder-note").fill("Friday: ask Malik again")
    await asyncio.sleep(PAUSE * 1.5)
    await page.get_by_test_id("reminder-save").click()
    return ""


async def status(page, offers: list[str]) -> str:
    front(CHROME)
    await page.goto(SITE + "/messages/A01")
    await asyncio.sleep(PAUSE)
    await page.goto(SITE + "/applicants")
    await asyncio.sleep(PAUSE)
    await page.get_by_test_id("tracker-note").fill("Call planned")
    await asyncio.sleep(PAUSE * 1.5)
    await page.get_by_test_id("tracker-save").click()
    return ""


SCENARIOS = {"outreach": (outreach, "hr_linkedin_outreach"), "outreach_message": (outreach_message, "hr_linkedin_outreach"),
             "invite": (invite, "hr_invite_interview"),
             "reminder": (reminder, "hr_set_reminder"), "status": (status, "hr_update_status")}


async def main(names: list[str]) -> int:
    for port in (8793, CDP_PORT):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                print(f"port {port} is in use: stop the running demo first")
                return 2
    from playwright.async_api import async_playwright

    from brain.workflow_watch import WorkflowWatch
    from demo.hr import site

    threading.Thread(target=site.make_server(8793).serve_forever, daemon=True).start()
    offers: list[str] = []

    async def send(msg: dict) -> None:
        if msg.get("type") == "pet:suggest":
            offers.append(msg["workflowKey"])

    results = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", args=[f"--remote-debugging-port={CDP_PORT}"])  # the installed Google Chrome, headless, own temporary profile
        page = await browser.new_page()
        for name in names:
            play, want = SCENARIOS[name]
            print(f"\n================ {name}: expecting an offer for {want}")
            site.reset()
            offers.clear()
            front("com.apple.finder", "Finder")
            await page.goto(SITE + "/roles")  # a page no stored workflow uses
            watch = WorkflowWatch(send)
            watch.start()
            await asyncio.sleep(PAUSE)
            problem = await play(page, offers)
            await asyncio.sleep(PAUSE)
            await watch.stop()
            results[name] = (want, list(offers), problem)
        await browser.close()
    print("\n================ result")
    bad = 0
    for name, (want, got, problem) in results.items():
        ok = got == [want] and not problem
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name:9} offered: {', '.join(got) or 'nothing'}{' · ' + problem if problem else ''}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:] or list(SCENARIOS))))
