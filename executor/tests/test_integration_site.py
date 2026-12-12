# ruff: noqa: E501
"""End to end against the mock site in a real (headless) Chromium, attached over CDP like Chrome:9222.

Skipped when Playwright's Chromium is not installed (`uv run playwright install chromium`).
"""

import asyncio
import json
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request

import pytest

from brain.schema import Rule
from demo import site
from executor.drivers import BrowserDriver
from executor.ledger import Ledger
from executor.run import RunImpl
from executor.tests.helpers import Recorder, excel_driver, make_plan, workbook_copy
from executor.tests.test_run_parking import status_by_id

RULE = Rule(id="r-company", field="company", op="equals", value_from="lead.company", added_by="user")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def chromium_path() -> str | None:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            path = p.chromium.executable_path
        return path if path and __import__("os").path.exists(path) else None
    except Exception:
        return None


@pytest.fixture
def stack(tmp_path, monkeypatch):
    exe = chromium_path()
    if not exe:
        pytest.skip("Playwright Chromium not installed")
    monkeypatch.setattr(site, "STATE_FILE", tmp_path / "site-state.json")
    site._state.clear()
    site_port, cdp_port = free_port(), free_port()
    srv = site.make_server(site_port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="pet-chromium-")
    proc = subprocess.Popen(
        [exe, "--headless=new", f"--remote-debugging-port={cdp_port}", f"--user-data-dir={profile}",
         "--no-first-run", "--no-sandbox", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/version", timeout=0.5)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.skip("Chromium did not open its debugging port")
    yield site_port, cdp_port, tmp_path
    proc.kill()
    srv.shutdown()


def test_full_run_on_the_mock_site(stack):
    site_port, cdp_port, tmp_path = stack
    xlsx = workbook_copy(tmp_path)
    ids = ("L003", "L004", "L006", "L007")  # Jan (2 profiles), Priya, Lena (2 profiles), Sofia (altered button)
    plan = make_plan(*ids, run_id="it-1")
    plan.sop.subgoals[0].nodes[1].domain = f"127.0.0.1:{site_port}"
    rec = Recorder()
    browser = BrowserDriver(cdp_url=f"http://127.0.0.1:{cdp_port}", timeout=3.0)
    run = RunImpl(plan, rec, drivers=[browser, excel_driver(xlsx)], ledger=Ledger(tmp_path / "ledger.json"),
                  pace=0)

    def on_q(q):
        if q.reason == "unexpected_screen":  # Sofia: no lane finds her button, the user is asked
            run.answer(q.id, "self")
            return
        right = next(o for o in q.options if "Brightwave" in o["title"])
        run.answer(q.id, right["id"])
        run.add_rule(q.node_id, RULE)

    rec.on_q = on_q
    report = asyncio.run(asyncio.wait_for(run.execute(), 90))

    state = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{site_port}/api/state").read())["conversations"]
    assert report.verified_ids == ["L003", "L004", "L006"], report.results[-6:]
    # altered selector: the structured lane cannot press the button, so the user is asked, never a silent fail
    assert report.handed_back_ids == ["L007"] and not report.failed_ids
    assert set(state) == {"p-jan-weber-brightwave", "p-priya-nair", "p-lena-fischer-lumen"}
    assert all(len(v) == 1 for v in state.values())  # one message each, never a duplicate
    assert state["p-lena-fischer-lumen"][0]["text"] == "Hi Lena, quick hello."
    assert report.questions_asked == 2 and report.rules_used == 1
    st = status_by_id(xlsx)
    assert (st["L003"], st["L004"], st["L006"]) == ("Sent", "Sent", "Sent") and st["L007"] in (None, "")
    points = [p.screen_point for p in rec.progress if p.screen_point]
    assert points and all(isinstance(x, float) for pt in points for x in pt)
    assert any(p.verified for p in rec.progress)


def test_a_search_recorded_as_a_form_submit_runs_without_its_button(stack):
    """The person pressed Enter instead of clicking Search: the step is the form submit itself
    (no button target). The run submits the form, on any site with a <form>."""
    from brain.schema import Target

    site_port, cdp_port, tmp_path = stack
    xlsx = workbook_copy(tmp_path)
    plan = make_plan("L004", run_id="it-2")
    nodes = plan.sop.subgoals[0].nodes
    nodes[1].domain = f"127.0.0.1:{site_port}"
    search = next(n for n in nodes if n.verb == "submit")
    search.target = Target(role="search", hints={"selector": "form[role=search]"}, via="dom")
    rec = Recorder()
    browser = BrowserDriver(cdp_url=f"http://127.0.0.1:{cdp_port}", timeout=3.0)
    run = RunImpl(plan, rec, drivers=[browser, excel_driver(xlsx)], ledger=Ledger(tmp_path / "ledger.json"),
                  pace=0)
    report = asyncio.run(asyncio.wait_for(run.execute(), 60))
    assert report.verified_ids == ["L004"], report.results[-6:]
    assert status_by_id(xlsx)["L004"] == "Sent"
