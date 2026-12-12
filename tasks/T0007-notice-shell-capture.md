---
id: T0007
title: Notice — scoped Excel and Chrome observations
owner: "@NoFunCode"
status: done
priority: high
paths: [sensor/]
---

## Goal
Capture one complete manual lead with a verified outcome. Switching away from approved contexts must produce no content.

## Context
Use [PLAN_Gerrit.md](../PLAN_Gerrit.md) §§4–9 and 14–16 for contracts, milestones and checks. PLAN.md is the original reference.

Own sensor/schema.py, selected workbook inventory and scoped Chrome events. Bind stable record IDs to source columns. Redact before storage. Probe macOS AX after adapter proof.

## Needs from others
- [ ] T0010: demo profile, mock origin and workbook for M0

## For others
**Constructing & driving `Sensor` (`brain/`):**
```python
from sensor.api import ExcelSource, Sensor
from sensor.schema import Observation, Scope

scope = Scope(workbook="leads.xlsx", sheet="Leads", origins=["http://127.0.0.1:8790"])
sensor = Sensor(scope, emit, session_id)  # emit(obs: Observation) -> None
await sensor.start()                      # attaches CDP 127.0.0.1:9222 + polls frontmost Excel (400 ms) + NSWorkspace focus
sensor.set_agent_active(True)             # tags subsequent events actor="agent" while executor runs (also on SensorImpl)
sensor.set_agent_active(False)            # back to actor="human"
await sensor.stop()                       # mutes bindings & disconnects CDP without closing Chrome

snap = ExcelSource("leads.xlsx", "Leads").snapshot()  # live AppleScript if open in Excel, else openpyxl from path / demo/
```
- If Chrome on `127.0.0.1:9222` launches after `sensor.start()`, the background maintain loop auto-attaches within ~2 s and injects the DOM observer onto both existing and newly opened in-scope tabs. Out-of-scope tabs/apps emit **zero** events.
- Passwords (`type="password"`, `autocomplete="cc-*"`, secret-named inputs) become `"[REDACTED]"` with `clip_hash=None`; email substrings become `"[EMAIL]"` (with `value_shape="email"` preserved).
- `clip_hash` is a 16-hex-char session-keyed HMAC-SHA256 normalized across Excel's trailing `\r`/`\n` single-cell copy and Chrome's `paste` (`NSPasteboard` when copied in-session, else `clipboardData`).

**Event examples (`Observation`, camelCase on wire / snake_case in Python):**
- Excel `copy`: `kind="copy"`, `app.app_class="spreadsheet"`, `context_id="excel:leads.xlsx!Leads"`, `doc_ref="leads.xlsx"`, `clip_hash="a1b2c3d4e5f60718"`, `value_shape="name"`, `key="Cmd+C"`, `record_ref={"source_id": "excel:leads.xlsx!Leads", "record_id": "L001", "field": "Name", "row": 2}`, `target={"role": "cell", "label": "Name", "landmark": "Leads", "hints": {"field": "Name", "row": 2, "col": 2}, "via": "app"}`.
- Chrome `paste`: `kind="paste"`, `app.app_class="browser"`, `url="http://127.0.0.1:8790/"`, `clip_hash="a1b2c3d4e5f60718"`, `value_shape="name"`, `key="Cmd+V"`, `target={"role": "textfield", "label": "Search people", "landmark": "search", "hints": {"testid": "search-input", "selector": "[data-testid=\"search-input\"]"}, "via": "dom"}`.
- Chrome `outcome` (after `submit` or `Send` click when `[data-testid="msg-sent"]` appears): `kind="outcome"`, `outcome={"state": "verified", "evidence": "data-testid=\"msg-sent\": Hi Anna..."}`.
- Excel `text_commit` (snapshot diff): `kind="text_commit"`, `text="Sent"`, `record_ref={"source_id": "excel:leads.xlsx!Leads", "record_id": "L001", "field": "Status", "row": 2}`.

**macOS permissions & runtime requirements (probed on demo Mac):**
- **Automation (AppleEvents → Microsoft Excel):** **Required** for live Excel polling / `ExcelSource` live read (`osascript`). Granted & verified on this Mac against Excel `16.115.3` (~260–430 ms, no focus steal); if denied or Excel closed, `ExcelSource` falls back to `openpyxl`.
- **Chrome CDP (`127.0.0.1:9222`):** **No macOS TCC permission needed**; launch Chrome with `--remote-debugging-port=9222 --user-data-dir=<demo-profile-dir>` (Chrome 136+ requires a non-default `--user-data-dir`).
- **`NSWorkspace` focus & `NSPasteboard` `changeCount`:** **No TCC permission needed.**
- **Accessibility & Screen Recording:** **Not required for P0 `sensor/`** (both already `True` on this Mac if needed later for P1/P2 AX or window-frame capture).

**Tests:** `uv run pytest sensor` (8 passed, incl. headless Chromium CDP end-to-end). Zero extra dependencies beyond `pyproject.toml`.

## Log
- 01:30 @NoFunCode implemented `sensor/observer.py` (`SensorImpl`), `sensor/excel.py` (`ExcelSourceImpl`), and `sensor/tests/` (8/8 green with headless Chromium CDP); verified live AppleScript probe on Excel 16.115.3 (`leads.xlsx`) and TCC permissions
- 02:40 @NoFunCode claimed: build sensor/: Chrome CDP observer + Excel AppleScript SourceAdapter against sensor/schema.py and sensor/api.py
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md
- 12.12 done: live `uv run python -m demo.e2e` 31/31 on main 1bf500c (discovery, preflight, parked namesake, learned rule, L007 recovered via vision + Decisions API, recall on reordered sheet); Fable review applied
