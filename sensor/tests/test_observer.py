"""Tests for `sensor/observer.py`: DOM observer -> Observation, clip_hash, scope, Excel & focus."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.async_api import Browser, Playwright, async_playwright

from sensor.excel import ExcelLiveState, build_snapshot_from_grid
from sensor.observer import (
    SensorImpl,
    compute_clip_hash,
    derive_session_key,
    infer_value_shape,
    is_url_in_scope,
    map_dom_payload_to_observation,
    redact_text,
)
from sensor.schema import Observation, Scope

_TEST_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>Mock Networking</title></head>
<body>
  <nav aria-label="Primary">
    <a href="#feed" data-testid="nav-feed">Feed</a>
  </nav>
  <main aria-label="Directory">
    <form id="search-form" data-testid="search-form" aria-label="Lead Search">
      <label for="q">Search leads</label>
      <input id="q" name="q" type="search" data-testid="search-input" placeholder="Search by name">
    </form>

    <section aria-label="Profile Card">
      <h2>Jan Weber</h2>
      <button type="button" data-testid="open-msg"><span>Message</span></button>
    </section>

    <dialog open aria-label="Compose Message">
      <form id="msg-form" data-testid="msg-form">
        <textarea aria-label="Message body" data-testid="msg-body"></textarea>
        <input type="password" aria-label="Account password" data-testid="secret-pwd">
        <button type="submit" data-testid="send-btn">Send</button>
      </form>
      <div id="status-area"></div>
    </dialog>
  </main>
  <script>
    document.getElementById('msg-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const sent = document.createElement('div');
      sent.setAttribute('data-testid', 'msg-sent');
      sent.textContent = 'Message sent to Jan Weber';
      document.getElementById('status-area').appendChild(sent);
    });
  </script>
</body>
</html>
"""


class _HtmlHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = _TEST_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_http_server() -> tuple[ThreadingHTTPServer, int]:
    port = _free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), _HtmlHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


# ---- clip_hash, value_shape, redaction & scope unit tests ----


def test_clip_hash_stability_and_session_isolation() -> None:
    key_a = derive_session_key("session-alpha")
    key_b = derive_session_key("session-beta")

    # Excel single-cell copy appends trailing CR/LF; paste into <input> strips it.
    h1 = compute_clip_hash(key_a, "Jan Weber")
    h2 = compute_clip_hash(key_a, "Jan Weber\r\n")
    h3 = compute_clip_hash(key_a, "  Jan Weber\r")
    assert h1 is not None
    assert h1 == h2 == h3

    assert compute_clip_hash(key_a, "Lena Fischer") != h1
    assert compute_clip_hash(key_b, "Jan Weber") != h1
    assert compute_clip_hash(key_a, "   \r\n ") is None
    assert compute_clip_hash(key_a, None) is None


def test_value_shape_and_redaction() -> None:
    assert infer_value_shape("Jan Weber") == "name"
    assert infer_value_shape("Anna-Maria Müller") == "name"
    assert infer_value_shape("Max von Sydow") == "name"
    assert infer_value_shape("jan.weber@acme.de") == "email"
    assert infer_value_shape("https://127.0.0.1:8790/profile/1") == "url"
    assert infer_value_shape("1,250.50") == "number"
    assert infer_value_shape("Hi Jan, would love to connect!") == "text"
    assert infer_value_shape("Sent") == "text"
    assert infer_value_shape("") is None

    assert redact_text("hunter2", sensitive=True) == "[REDACTED]"
    assert redact_text("Contact jan@acme.de or hr@beta.org now") == "Contact [EMAIL] or [EMAIL] now"
    assert len(redact_text("x" * 350) or "") == 200


def test_scope_filtering_and_dom_payload_mapper() -> None:
    scope = Scope(workbook="leads.xlsx", origins=["http://127.0.0.1:8790/"])
    key = derive_session_key("sess-1")

    assert is_url_in_scope("http://127.0.0.1:8790/profile/jan", scope.origins) is True
    # No allowlist since 2026-12-12: every site is in scope except the vaults in sensor/deny.py.
    assert is_url_in_scope("http://127.0.0.1:9999/profile/jan", scope.origins) is True
    assert is_url_in_scope("http://127.0.0.1:8790/", []) is True
    assert is_url_in_scope("https://vault.bitwarden.com/#/vault", scope.origins) is False
    assert is_url_in_scope("https://my.1password.com/", scope.origins) is False

    # A password-manager vault produces None
    blocked = map_dom_payload_to_observation(
        {
            "kind": "click",
            "url": "https://vault.bitwarden.com/#/vault",
            "target": {"role": "button", "label": "Send", "hints": {"testid": "send"}},
        },
        scope=scope,
        session_id="sess-1",
        session_key=key,
        context_id="tab-1",
    )
    assert blocked is None

    # Paste prefers readable clipboard text, falls back to paste event's clipboardData
    from_clip = map_dom_payload_to_observation(
        {
            "kind": "paste",
            "url": "http://127.0.0.1:8790/search",
            "pastedText": "Fallback Text",
            "target": {"role": "textfield", "label": "Search", "hints": {"testid": "q"}},
        },
        scope=scope,
        session_id="sess-1",
        session_key=key,
        context_id="tab-1",
        clipboard_text="Jan Weber\r",
    )
    assert from_clip is not None
    assert from_clip.clip_hash == compute_clip_hash(key, "Jan Weber")

    from_event = map_dom_payload_to_observation(
        {
            "kind": "paste",
            "url": "http://127.0.0.1:8790/search",
            "pastedText": "Lena Fischer",
            "target": {"role": "textfield", "label": "Search", "hints": {"testid": "q"}},
        },
        scope=scope,
        session_id="sess-1",
        session_key=key,
        context_id="tab-1",
        clipboard_text=None,
    )
    assert from_event is not None
    assert from_event.clip_hash == compute_clip_hash(key, "Lena Fischer")
    assert from_event.value_shape == "name"


def test_focus_excel_copy_diff_and_agent_actor() -> None:
    async def _run() -> None:
        events: list[Observation] = []
        frontmost: list[tuple[str, str]] = [("com.bitwarden.desktop", "Bitwarden")]
        pb_count = [10]
        clip_value = ["Jan Weber\r"]

        def make_state(sel_row: int, sel_col: int, status_val: str) -> ExcelLiveState:
            grid = [
                ["LeadID", "Name", "Status"],
                ["L01", "Jan Weber", status_val],
                ["L02", "Lena Fischer", ""],
            ]
            snap, h_row, col_headers = build_snapshot_from_grid("leads.xlsx", "Leads", 1, 1, grid)
            return ExcelLiveState(
                workbook_name="leads.xlsx",
                sheet_name="Leads",
                is_front_workbook=True,
                sel_row=sel_row,
                sel_col=sel_col,
                header_row=h_row,
                col_headers=col_headers,
                snapshot=snap,
            )

        current_state = [make_state(2, 2, "")]
        scope = Scope(workbook="leads.xlsx", sheet="Leads", origins=["http://127.0.0.1:8790"])
        sensor = SensorImpl(
            scope,
            events.append,
            "sess-excel",
            clipboard_reader=lambda: clip_value[0],
            frontmost_provider=lambda: frontmost[0],
            pasteboard_count_provider=lambda: pb_count[0],
            excel_poller=lambda: current_state[0],
        )
        sensor._running = True
        sensor._baseline_pb_count = pb_count[0]
        sensor._last_pb_count = pb_count[0]

        # 1. Password manager in front + copy in it -> zero events (sensor/deny.py)
        sensor.poll_focus_once()
        pb_count[0] += 1
        await sensor.poll_excel_once()
        assert events == []

        # 2. Switch to Excel -> emits focus, then selection on B2 (Name)
        frontmost[0] = ("com.microsoft.Excel", "Microsoft Excel")
        sensor.poll_focus_once()
        await sensor.poll_excel_once()
        assert [e.kind for e in events] == ["focus", "selection"]
        assert events[1].record_ref == {
            "source_id": "excel:leads.xlsx!Leads",
            "record_id": "L01",
            "field": "Name",
            "row": 2,
        }
        assert events[1].value_shape == "name"

        # 3. Cmd+C while Excel is frontmost -> emits copy with matching clip_hash
        pb_count[0] += 1
        await sensor.poll_excel_once()
        assert events[-1].kind == "copy"
        assert events[-1].clip_hash == compute_clip_hash(sensor.session_key, "Jan Weber")
        assert events[-1].record_ref == events[1].record_ref
        assert events[-1].actor == "human"

        # 4. Switch to 1Password (deny list) -> zero focus events; back to Chrome -> focus
        frontmost[0] = ("com.1password.1password", "1Password")
        sensor.poll_focus_once()
        assert len(events) == 3
        frontmost[0] = ("com.google.Chrome", "Google Chrome")
        sensor.poll_focus_once()
        assert events[-1].kind == "focus"
        assert events[-1].app.bundle_id == "com.google.Chrome"

        # 5. Brain marks agent active; Excel Status cell changes "" -> "Sent"
        sensor.set_agent_active(True)
        frontmost[0] = ("com.microsoft.Excel", "Microsoft Excel")
        sensor.poll_focus_once()
        current_state[0] = make_state(2, 3, "Sent")
        await sensor.poll_excel_once()

        commits = [e for e in events if e.kind == "text_commit"]
        assert len(commits) == 1
        assert commits[0].actor == "agent"
        assert commits[0].text == "Sent"
        assert commits[0].record_ref == {
            "source_id": "excel:leads.xlsx!Leads",
            "record_id": "L01",
            "field": "Status",
            "row": 2,
        }

    asyncio.run(_run())


# ---- Headless Chromium CDP end-to-end test ----


async def _launch_headless_cdp_browser(pw: Playwright, cdp_port: int) -> Browser | None:
    chromium = pw.chromium
    args = [f"--remote-debugging-port={cdp_port}"]
    try:
        return await chromium.launch(headless=True, args=args)
    except Exception:
        try:
            return await chromium.launch(channel="chrome", headless=True, args=args)
        except Exception:
            return None


def test_dom_observer_end_to_end_over_cdp(monkeypatch) -> None:
    # Every site is in scope now; the out page stands in for a password-manager vault.
    import sensor.deny
    import sensor.observer

    monkeypatch.setattr(sensor.deny, "NEVER_HOSTS", ("localhost",))
    monkeypatch.setattr(sensor.observer, "NEVER_HOSTS", ("localhost",))

    async def _run() -> None:
        in_server, in_port = _start_http_server()
        out_server, out_port = _start_http_server()
        cdp_port = _free_port()

        in_origin = f"http://127.0.0.1:{in_port}"
        out_origin = f"http://localhost:{out_port}"

        try:
            async with async_playwright() as pw:
                launched = await _launch_headless_cdp_browser(pw, cdp_port)
                if launched is None:
                    pytest.skip("Neither Playwright Chromium nor system Chrome available headless")

                try:
                    ctx = await launched.new_context()
                    # Open BOTH pages BEFORE starting SensorImpl to verify existing-page injection!
                    in_page = await ctx.new_page()
                    await in_page.goto(f"{in_origin}/leads")
                    out_page = await ctx.new_page()
                    await out_page.goto(f"{out_origin}/private")

                    events: list[Observation] = []
                    scope = Scope(origins=[in_origin])
                    sensor = SensorImpl(
                        scope,
                        events.append,
                        "sess-cdp",
                        cdp_url=f"http://127.0.0.1:{cdp_port}",
                        frontmost_provider=lambda: None,
                    )
                    await sensor.start()
                    try:
                        # 1. Out-of-scope tab interactions must emit ZERO events
                        await out_page.click('[data-testid="open-msg"]')
                        await out_page.fill('[data-testid="msg-body"]', "Out of scope secret")
                        await out_page.click('[data-testid="send-btn"]')
                        await asyncio.sleep(0.15)
                        assert events == []

                        # 2. Click on nested <span> inside <button data-testid="open-msg">
                        await in_page.click('[data-testid="open-msg"] span')
                        await _wait_for(lambda: any(e.kind == "click" for e in events))
                        click_obs = next(e for e in events if e.kind == "click")
                        assert click_obs.target is not None
                        assert click_obs.target.role == "button"
                        assert click_obs.target.label == "Message"
                        assert click_obs.target.landmark == "section:Profile Card"
                        assert click_obs.target.via == "dom"
                        assert click_obs.target.hints == {
                            "testid": "open-msg",
                            "selector": '[data-testid="open-msg"]',
                        }

                        # 3. Paste into search input -> clip_hash matches session HMAC
                        await in_page.evaluate(
                            """() => {
                              const input = document.querySelector('[data-testid="search-input"]');
                              const dt = new DataTransfer();
                              dt.setData('text/plain', 'Jan Weber');
                              const evt = new ClipboardEvent('paste', {
                                clipboardData: dt,
                                bubbles: true,
                                cancelable: true,
                              });
                              input.dispatchEvent(evt);
                            }"""
                        )
                        await _wait_for(lambda: any(e.kind == "paste" for e in events))
                        paste_obs = next(e for e in events if e.kind == "paste")
                        assert paste_obs.clip_hash == compute_clip_hash(
                            sensor.session_key, "Jan Weber"
                        )
                        assert paste_obs.value_shape == "name"
                        assert paste_obs.target is not None
                        assert paste_obs.target.hints == {
                            "testid": "search-input",
                            "selector": '[data-testid="search-input"]',
                        }

                        # 4. Email redaction + password redaction on text_commit (change/blur)
                        await in_page.fill(
                            '[data-testid="msg-body"]',
                            "Hi Jan, email me at erik@example.com!",
                        )
                        await in_page.dispatch_event('[data-testid="msg-body"]', "blur")

                        await in_page.fill('[data-testid="secret-pwd"]', "SuperSecret123!")
                        await in_page.dispatch_event('[data-testid="secret-pwd"]', "change")

                        await _wait_for(
                            lambda: len([e for e in events if e.kind == "text_commit"]) >= 2
                        )
                        commits = [e for e in events if e.kind == "text_commit"]
                        msg_commit = next(
                            e
                            for e in commits
                            if e.target
                            and e.target.hints
                            and e.target.hints["testid"] == "msg-body"
                        )
                        pwd_commit = next(
                            e
                            for e in commits
                            if e.target
                            and e.target.hints
                            and e.target.hints["testid"] == "secret-pwd"
                        )
                        assert msg_commit.text == "Hi Jan, email me at [EMAIL]!"
                        assert pwd_commit.text == "[REDACTED]"
                        assert pwd_commit.value_shape is None
                        assert "SuperSecret123!" not in pwd_commit.model_dump_json()

                        # 5. SPA navigation -> navigate event
                        await in_page.evaluate(
                            "() => history.pushState({}, '', '/leads/jan-weber')"
                        )
                        await _wait_for(lambda: any(e.kind == "navigate" for e in events))
                        nav_obs = next(e for e in events if e.kind == "navigate")
                        assert nav_obs.url == f"{in_origin}/leads/jan-weber"

                        # 6. Submit form -> msg-sent element appears -> submit + verified outcome
                        await in_page.click('[data-testid="send-btn"]')
                        await _wait_for(lambda: any(e.kind == "outcome" for e in events))

                        kinds = [e.kind for e in events]
                        assert "submit" in kinds
                        assert "outcome" in kinds
                        assert kinds.index("submit") < kinds.index("outcome")

                        outcome_obs = next(e for e in events if e.kind == "outcome")
                        assert outcome_obs.outcome == {
                            "state": "verified",
                            "evidence": 'data-testid="msg-sent": Message sent to Jan Weber',
                        }

                        # Confirm zero events ever came from out_origin
                        assert all(e.url is None or e.url.startswith(in_origin) for e in events)
                    finally:
                        await sensor.stop()
                finally:
                    await launched.close()
        finally:
            partial(in_server.shutdown)()
            partial(out_server.shutdown)()
            in_server.server_close()
            out_server.server_close()

    asyncio.run(_run())


async def _wait_for(predicate: object, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    fn = predicate  # type: ignore[assignment]
    while time.monotonic() < deadline:
        if fn():  # type: ignore[operator]
            return
        await asyncio.sleep(0.03)
    raise AssertionError("Timed out waiting for expected Observation")


def test_excel_copy_seen_after_switching_to_chrome_still_counts() -> None:
    """Cmd+C in Excel, then straight to Chrome before the next ~0.85 s poll: still an Excel copy
    of the selected cell. A different clipboard text after leaving Excel is not."""

    async def _run() -> None:
        events: list[Observation] = []
        front = [("com.microsoft.Excel", "Microsoft Excel")]
        pb = [10]
        clip = ["Jan Weber"]
        snap, h_row, headers = build_snapshot_from_grid(
            "leads.xlsx", "Leads", 1, 1, [["LeadID", "Name"], ["L01", "Jan Weber"]]
        )
        state = ExcelLiveState(
            workbook_name="leads.xlsx",
            sheet_name="Leads",
            is_front_workbook=True,
            sel_row=2,
            sel_col=2,
            header_row=h_row,
            col_headers=headers,
            snapshot=snap,
        )
        sensor = SensorImpl(
            Scope(workbook="leads.xlsx", sheet="Leads", origins=[]),
            events.append,
            "sess-late",
            clipboard_reader=lambda: clip[0],
            frontmost_provider=lambda: front[0],
            pasteboard_count_provider=lambda: pb[0],
            excel_poller=lambda: state,
        )
        sensor._running = True
        sensor._baseline_pb_count = sensor._last_pb_count = pb[0]
        await sensor.poll_excel_once()  # selection of B2
        front[0] = ("com.google.Chrome", "Google Chrome")
        pb[0] += 1
        await sensor.poll_excel_once()
        assert [e.kind for e in events] == ["selection", "copy"]
        assert events[-1].record_ref == events[0].record_ref
        # stamped when Excel was last seen in front, so it sorts before the first click in Chrome
        assert events[-1].ts <= events[0].ts + 1
        clip[0] = "text copied on the page"
        pb[0] += 1
        await sensor.poll_excel_once()
        assert [e.kind for e in events] == ["selection", "copy"]

    asyncio.run(_run())


def test_excel_copy_is_stamped_when_seen_not_after_the_sheet_read() -> None:
    """The sheet read takes ~0.45 s; a Chrome click in that time must still sort after the copy."""

    async def _run() -> None:
        events: list[Observation] = []
        pb = [10]
        snap, h_row, headers = build_snapshot_from_grid(
            "leads.xlsx", "Leads", 1, 1, [["LeadID", "Name"], ["L01", "Jan Weber"]]
        )
        state = ExcelLiveState(
            workbook_name="leads.xlsx",
            sheet_name="Leads",
            is_front_workbook=True,
            sel_row=2,
            sel_col=2,
            header_row=h_row,
            col_headers=headers,
            snapshot=snap,
        )
        seen: list[int] = []

        def slow_poll() -> ExcelLiveState:
            time.sleep(0.05)
            seen.append(int(time.time() * 1000))  # a Chrome click would land about here
            return state

        sensor = SensorImpl(
            Scope(workbook="leads.xlsx", sheet="Leads", origins=[]),
            events.append,
            "sess-ts",
            clipboard_reader=lambda: "Jan Weber",
            frontmost_provider=lambda: ("com.microsoft.Excel", "Microsoft Excel"),
            pasteboard_count_provider=lambda: pb[0],
            excel_poller=slow_poll,
        )
        sensor._running = True
        sensor._baseline_pb_count = sensor._last_pb_count = pb[0]
        pb[0] += 1
        await sensor.poll_excel_once()
        copy = next(e for e in events if e.kind == "copy")
        assert copy.ts < seen[-1]

    asyncio.run(_run())
