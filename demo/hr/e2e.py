"""Live check of the recruiting forecast (T0030), beside a running demo: own ports, own Chrome.

    (cd app && npx vite build --outDir /tmp/pet-dist --emptyOutDir)
    LLM_CACHE=on uv run python -m demo.hr.e2e /tmp/pet-dist [screenshot dir]

Real: model, sensor, brain, site, notch UI (in a browser page), clicks in Chrome. Not touched:
Excel, the demo Chrome on 9222, the brain on 8787.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

SITE_PORT, CDP_PORT, WS_PORT = 8893, 9333, 8797
ORIGIN = f"http://127.0.0.1:{SITE_PORT}"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


async def main(dist: Path, shots: Path) -> int:
    os.environ["DEMO_HR_ORIGIN"] = ORIGIN  # before brain.forecast_live is imported
    from openpyxl import load_workbook
    from playwright.async_api import async_playwright
    from websockets.asyncio.server import serve

    from brain.forecast_live import WorkspaceDriver, habit
    from brain.server import Brain, ws_origins
    from brain.skills import SkillStore
    from demo.hr import sheet, site
    from sensor.observer import SensorImpl as Sensor
    from sensor.schema import AppRef, Observation, Scope

    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    server = site.make_server(SITE_PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    chrome = subprocess.Popen(
        [CHROME, "--headless=new", f"--remote-debugging-port={CDP_PORT}",
         f"--user-data-dir={tmp / 'profile'}", "--no-first-run", "--window-size=1200,900",
         f"{ORIGIN}/messages"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cdp = f"http://127.0.0.1:{CDP_PORT}"

    def sensor(scope, emit, session):
        return Sensor(scope, emit, session, cdp_url=cdp, excel_poller=lambda: None,
                      clipboard_reader=lambda: None, pasteboard_count_provider=lambda: 0,
                      frontmost_provider=lambda: ("com.google.Chrome", "Google Chrome"))

    brain = Brain(store=SkillStore(tmp / "skills"), scope=Scope(origins=[ORIGIN]),
                  sensor_factory=sensor, snapshot_fn=lambda _s: None, run_factory=lambda *_: None)
    live = brain.forecast
    live.driver = WorkspaceDriver(cdp, pace_s=0.2)
    live.preview_s = 1.0
    live.excel_wait_s, live.excel_idle_s = 1.0, 3.0
    failed = []

    def check(name: str, ok: bool) -> None:
        print(("ok    " if ok else "FAIL  ") + name)
        if not ok:
            failed.append(name)

    async def until(cond, seconds=30.0) -> bool:
        for _ in range(int(seconds * 20)):
            if cond():
                return True
            await asyncio.sleep(0.05)
        return False

    def steps() -> list[str]:
        return [s.action for s in live.steps]

    def ready(case: str) -> bool:
        return bool(live.case and live.case.id == case and not live.thinking and live.steps)

    try:
        async with serve(brain.handler, "127.0.0.1", WS_PORT, origins=ws_origins()), \
                async_playwright() as pw:
            for _ in range(50):
                try:
                    browser = await pw.chromium.connect_over_cdp(cdp)
                    break
                except Exception:
                    await asyncio.sleep(0.2)
            page = browser.contexts[0].pages[0]
            ui_browser = await pw.chromium.launch(
                executable_path=CHROME, args=["--allow-file-access-from-files"])
            ui = await ui_browser.new_page(viewport={"width": 1100, "height": 640},
                                           device_scale_factor=2, bypass_csp=True)
            # the notch UI talks to 8787; this check must not disturb that brain
            await ui.add_init_script(f"""const W = window.WebSocket;
              window.WebSocket = class extends W {{
                constructor(u) {{ super(u.replace(':8787', ':{WS_PORT}')); }} }};""")
            await ui.goto((dist / "index.html").resolve().as_uri() + "?mode=overlay")
            await ui.add_style_tag(content="html{background:#8fa3b8!important}")
            check("notch connects, watching starts", await until(lambda: brain.watching))
            await asyncio.sleep(2.5)  # the sensor attaches to Chrome

            async def shot(name: str) -> None:
                await asyncio.sleep(0.8)
                await ui.screenshot(path=shots / f"{name}.png")

            async def human(testid: str) -> None:
                await page.get_by_test_id(testid).first.click()
                await page.wait_for_load_state()
                await asyncio.sleep(0.8)

            # 1. Leon: the answer is not in the role facts
            await human("nav-messages")
            await human("open-A04")
            check("Leon: forecast appears", await until(lambda: ready("A04")))
            check("Leon: looks at the role first", steps()[:1] == ["open_role"])
            await shot("1-leon")
            await human("nav-roles")
            await human("role-R1")
            check("Leon: list moves on", await until(lambda: steps()[:1] == ["update_tracker"]))

            # 2. Simon: sounds senior, the CV says otherwise
            await human("nav-mail")
            await human("open-A13")
            check("Simon: forecast appears", await until(lambda: ready("A13")))
            check("Simon: stops at the CV", steps() == ["open_cv", "open_role"])
            await shot("2-simon-before-cv")
            await human("cv-A13")
            check("Simon: CV changes the forecast",
                  await until(lambda: "add_to_tracker" in steps()))
            check("Simon: every must-have is checked, none is met", await until(
                lambda: [c["status"] != "met" for c in live.shown_checks()] == [True] * 3))
            await shot("3-simon-after-cv")

            # 3. One yes: nobody else sees these steps, so nothing is sent
            check("Simon: nothing to send", not live.sends())
            await ui.get_by_text("Yes, go ahead").click()
            check("Simon: finished", await until(lambda: not live.running and not live.steps))
            check("Simon: did the private steps", bool(site.done("A13", "add_to_tracker")))
            await shot("5-simon-done")

            # 4. Robert: the CV holds, so he gets an invitation to a call
            await human("nav-mail")
            await human("open-A06")
            await human("cv-A06")
            check("Robert: CV leads to a reply", await until(lambda: "reply_email" in steps()))
            await ui.get_by_text("Yes, go ahead").click()
            await until(lambda: bool(live.preview))
            await ui.get_by_role("button", name="Stop", exact=True).click()
            check("Robert: stopped in the preview, nothing sent", await until(
                  lambda: not live.running)
                  and not site.done("A06", "reply_email"))

            # 5. Nonsense: Marble says that it does not know
            site.apply({"applicant": "Joe Public", "role": "R1", "message": "pizza pizza pizza"})
            await human("nav-mail")
            await human("open-N01")
            check("Joe: no invented steps", await until(lambda: bool(live.note)) and not steps())
            await shot("7-joe-unknown")
            site.reset()
            await until(lambda: live.case is None)

            # 6. Malik has not answered for 8 days: a nudge, after the OK
            await human("nav-mail")
            nudge = ui.get_by_text("Draft a nudge for Malik")
            await nudge.wait_for()
            await page.screenshot(path=shots / "7-mail-quiet.png")
            await shot("7-quiet")
            await nudge.click()
            check("Malik: waits for an OK", await until(lambda: live.ask is not None))
            check("Malik: nothing sent before the OK", not site.done("A15", "reply_email"))
            print("      nudge:", live.ask and live.ask["text"])
            await shot("7-nudge-ok")
            await ui.get_by_text("OK, send").click()
            check("Malik: nudged", await until(
                lambda: any(e["case"] == "A15" and e["action"] == "reply_email"
                            for e in site._log)))
            check("Malik: answers", await until(lambda: site.BY_ID["A15"]["turn"] == 1))
            print("      Malik:", site.BY_ID["A15"]["message"])
            await until(lambda: not live.running)
            site.reset()
            await until(lambda: live.case is None)

            # 7. Someone applies now, and answers
            public = await browser.contexts[0].new_page()
            await public.goto(f"{ORIGIN}/apply")
            await public.get_by_test_id("apply-name").fill("Mila Sandberg")
            await public.get_by_test_id("apply-message").fill(
                "Hi, I would love to join as a Data Engineer. "
                "Mondays and Tuesdays are hard for me.")
            await public.get_by_test_id("apply-cv").fill(
                "Hafenlicht GmbH, Data Engineer, 2020-now\nBuilt 40 production pipelines in Python "
                "and SQL, Airflow on call\n" + "Various internal reporting projects. " * 12)
            await public.screenshot(path=shots / "7-apply.png")
            await public.get_by_test_id("apply-send").click()
            await public.get_by_text("Thank you!").wait_for()
            await human("nav-mail")
            await page.screenshot(path=shots / "8-inbox.png")
            await human("open-N01")
            check("Mila: a new person is forecast", await until(lambda: ready("N01")))
            await human("cv-N01")
            check("Mila: the CV leads to a reply", await until(lambda: "reply_email" in steps()))
            print("      steps:", steps())

            await shot("8-mila-plan")
            text = live.sends()[0]["text"]
            check("Mila: the card shows the text", await ui.get_by_text(text).count() == 1)
            await ui.get_by_text("Handle the whole chat").click()
            check("Mila: previewed before it is sent", await until(
                lambda: bool(live.preview)) and not site.done("N01", "reply_email"))
            await ui.screenshot(path=shots / "8-mila-preview.png")
            check("Mila: sent once, exactly the shown text", await until(
                lambda: [e["text"] for e in site._log if e["case"] == "N01"
                         and e["action"] == "reply_email"] == [text]))
            check("Mila: first round done", await until(
                lambda: not live.running and not live.steps and not live.note))
            await shot("9-mila-waiting")
            check("Mila: answers", await until(lambda: site.BY_ID["N01"]["turn"] == 1))
            print("      Mila:", site.BY_ID["N01"]["message"])
            check("Mila: invited without another question", await until(
                lambda: any(e["action"] == "create_invite" and e["case"] == "N01"
                            for e in site._log)) and live.ask is None)
            await shot("10-second-round")
            check("Mila: second round done", await until(
                lambda: not live.running and not live.steps and not live.note))
            await asyncio.sleep(12)
            check("Mila: the conversation rests", site.BY_ID["N01"]["turn"] == 1)

            # 8. Lea handles something her own way once: the next one like it is recognised
            site.reset()
            await until(lambda: live.case is None)
            site.REPLIES = False
            for n, (who, msg) in enumerate((
                    ("Mia Lund", "Before we go on: could I bring my dog to the office?"),
                    ("Tom Arden", "Is your office dog friendly? Mine can't stay home alone.")), 1):
                site.BY_ID[f"N0{n}"] = {
                    "id": f"N0{n}", "applicant": who, "current_company": "Nordlicht", "role": "R1",
                    "channel": "linkedin_chat", "message": msg, "cv": "", "turn": 0,
                    "thread": ["Lea: Hi, open to a chat about our Data Engineer role?"],
                    "unread": True, "at": 9e9 - n}
            await human("nav-messages")
            await human("open-N01")
            await until(lambda: not live.thinking)
            print("      before, for Mia:", steps())
            await page.get_by_test_id("reply-input").fill("Yes, dogs are welcome on Fridays!")
            await human("reply-send")
            await human("nav-calendar")
            await page.get_by_test_id("reminder-note").fill("Friday: tell the team about the dog")
            await human("reminder-save")
            await human("nav-applicants")
            await page.get_by_test_id("tracker-note").fill("Asked about a dog, told Fridays")
            await human("tracker-save")
            mine = habit(live.did)
            await human("nav-messages")
            check("Mia: learned how Lea did it", [c.steps for c in live.learned.values()] == [mine])
            await human("open-N02")
            check("Tom: recognised", await until(lambda: ready("N02")))
            check("Tom: done like Mia, not like the old cases",
                  live.forecast.like == "Mia Lund" and steps() == mine)
            print("      Lea did:", mine, "\n      for Tom:", steps())
            await shot("11-tom-like-mia")
            site.REPLIES = True

            # 9. New people in Excel: Lea connects with one by hand, Marble offers the rest when
            # she looks up the next one (the copy in Excel is injected, all else is real)
            site.reset()
            await until(lambda: live.case is None)
            await human("nav-applicants")
            book = sheet.Sync(site, tmp / "applicants.xlsx", prefer_excel=False)
            await book.once()
            wb = load_workbook(book.path)
            new = ["Nina Vogel", "Omar Haddad", "Pia Lohse", "Quentin Maar"]
            notes = [None, "met at the data meetup in Munich", "recommended by Ines", None]
            for name, note in zip(new, notes, strict=True):
                wb.active.append([None, name, "Data Engineer", None, None, None, note])
            wb.save(book.path)

            async def keep_in_step() -> None:
                while True:
                    await book.once()
                    await asyncio.sleep(0.5)

            def excel() -> list[str]:
                rows = load_workbook(book.path).active.iter_rows(min_row=2, values_only=True)
                return [r[4] or "" for r in rows if r[1] in new]

            async def look_up(name: str) -> None:
                brain.ingest(Observation(
                    id=name, ts=1, session_id="s", actor="human", kind="copy", context_id="x",
                    app=AppRef(bundle_id="com.microsoft.Excel", name="Microsoft Excel",
                               app_class="spreadsheet"), text=name, record_ref={"field": "Name"}))
                await human("nav-people")
                await page.get_by_test_id("people-search").fill(name)
                await human("people-search-submit")

            async def connect(name: str, case: str) -> None:
                await look_up(name)
                await human(f"person-{case}")
                await page.get_by_test_id("connect-message").fill(f"Hi {name.split()[0]}! Lea")
                await human("connect-button")

            syncing = asyncio.create_task(keep_in_step())
            await until(lambda: "E04" in site.BY_ID)
            await asyncio.sleep(2)
            check("Excel: silent about new people", not live.offering and live.ask is None)
            await connect("Nina Vogel", "E01")
            question = ui.get_by_text("Shall I update your Excel sheet?")
            await question.wait_for()
            check("Excel: asks before it is touched", excel() == [""] * 4)
            await shot("12-excel-ask")
            await ui.get_by_text("Yes, update it").click()
            check("Excel: updated after the yes, only Nina", await until(
                lambda: excel() == ["Contacted", "", "", ""]))
            await shot("13-excel-done")
            got = next(r for r in load_workbook(book.path).active.iter_rows(
                min_row=2, values_only=True) if r[1] == "Nina Vogel")
            check("Excel: last contact and follow-up are filled in too",
                  bool(got[5]) and str(got[6]).startswith("Follow up on"))
            await look_up("Omar Haddad")
            offer = ui.get_by_text("Same steps as for Nina?")
            await offer.wait_for()
            await shot("14-pattern")
            check("Pattern: the steps Lea did", [s.split(":")[0] for s in live.way()] == ["copy",
                "search_profile", "view_profile", "send_connection"])
            check("Pattern: nothing done before the yes", excel()[1:] == [""] * 3
                  and not site.done("E02", "send_connection"))
            await ui.get_by_text("Yes, draft the messages").click()
            check("Pattern: the messages are shown before the OK", await until(
                lambda: live.ask is not None) and not site.done("E02", "send_connection"))
            texts = [i["text"] for i in live.ask["items"]] if live.ask else []
            print("      " + "\n      ".join(texts))
            await shot("14-pattern-messages")
            await ui.get_by_text("OK, send these").click()
            check("Pattern: all connected, once each", await until(lambda: all(
                len(site.done(c, "send_connection")) == 1 for c in ("E02", "E03", "E04"))))
            check("Pattern: each request carries exactly the shown message", texts == [
                site.done(c, "send_connection")[0]["text"] for c in ("E02", "E03", "E04")])
            check("Pattern: Excel follows for all", await until(
                lambda: excel() == ["Contacted"] * 4))
            await until(lambda: not live.running)
            await shot("15-pattern-done")
            syncing.cancel()
            await ui_browser.close()
            await brain.stop_watching()
    finally:
        chrome.terminate()
        server.shutdown()
    print(f"\n{len(failed)} failed" if failed else "\nall passed", f"(screenshots in {shots})")
    return bool(failed)


if __name__ == "__main__":
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.mkdtemp())
    sys.exit(asyncio.run(main(Path(sys.argv[1]), out)))
