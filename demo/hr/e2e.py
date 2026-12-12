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
    from playwright.async_api import async_playwright
    from websockets.asyncio.server import serve

    from brain.forecast_live import WorkspaceDriver
    from brain.server import Brain, ws_origins
    from brain.skills import SkillStore
    from demo.hr import site
    from sensor.observer import SensorImpl as Sensor
    from sensor.schema import Scope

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
            ui = await ui_browser.new_page(viewport={"width": 1100, "height": 460},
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
            check("Leon: asks the manager", "ask_hiring_manager" in steps())
            await shot("1-leon")
            await human("nav-roles")
            await human("role-R1")
            check("Leon: list moves on", await until(lambda: steps()[:1] == ["ask_hiring_manager"]))

            # 2. Simon: sounds senior, the CV says otherwise
            await human("nav-mail")
            await human("open-A13")
            check("Simon: forecast appears", await until(lambda: ready("A13")))
            check("Simon: stops at the CV", steps() == ["open_cv", "open_role"])
            await shot("2-simon-before-cv")
            await human("cv-A13")
            check("Simon: CV changes the forecast",
                  await until(lambda: "ask_hiring_manager" in steps()))
            check("Simon: every must-have is checked, none is met", await until(
                lambda: [c["status"] != "met" for c in live.shown_checks()] == [True] * 3))
            await shot("3-simon-after-cv")

            # 3. Finish this one, from the notch
            await ui.get_by_text("Finish this one").click()
            check("Simon: waits for an OK", await until(lambda: live.ask is not None))
            check("Simon: nothing sent before the OK",
                  not site.done("A13", "ask_hiring_manager"))
            check("Simon: did the private steps", bool(site.done("A13", "add_to_tracker")))
            await shot("4-simon-ok")
            text = live.ask["text"] if live.ask else ""
            await ui.get_by_text("OK, send").click()
            check("Simon: sent once, exactly the shown text", await until(
                lambda: [e["text"] for e in site.done("A13", "ask_hiring_manager")] == [text]))
            check("Simon: finished", await until(lambda: not live.running and not live.steps))
            await shot("5-simon-done")

            # 4. Robert: the CV holds, so he gets an invitation to a call
            await human("nav-mail")
            await human("open-A06")
            await human("cv-A06")
            check("Robert: CV leads to a reply", await until(lambda: "reply_email" in steps()))
            await ui.get_by_text("Finish this one").click()
            await until(lambda: live.ask is not None)
            await shot("6-robert-ok")
            await ui.get_by_text("do it myself").click()
            check("Robert: declined, nothing sent", await until(lambda: not live.running)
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

            async def finish() -> None:
                await ui.get_by_text("Finish this one").click()
                while await until(lambda: live.ask or not live.running, 60) and live.ask:
                    print(f"      OK for {live.ask['action']}: {live.ask['text']}")
                    old = live.ask
                    await ui.get_by_text("OK, send").click()
                    await until(lambda old=old: live.ask is not old)

            await finish()
            check("Mila: first round done", not live.steps and not live.note)
            check("Mila: answers", await until(lambda: site.BY_ID["N01"]["turn"] == 1))
            print("      Mila:", site.BY_ID["N01"]["message"])
            check("Mila: the answer is forecast",
                  await until(lambda: live.case.turn == 1 and ready("N01")))
            print("      steps:", steps())
            check("Mila: an invite is next", "create_invite" in steps())
            await human("nav-mail")
            await human("open-N01")
            await page.screenshot(path=shots / "9-conversation.png")
            await shot("10-second-round")
            await finish()
            check("Mila: invited", any(e["action"] == "create_invite" and e["case"] == "N01"
                                       for e in site._log))
            await asyncio.sleep(12)
            check("Mila: the conversation rests", site.BY_ID["N01"]["turn"] == 1)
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
