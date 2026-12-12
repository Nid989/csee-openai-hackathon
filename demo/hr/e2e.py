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
