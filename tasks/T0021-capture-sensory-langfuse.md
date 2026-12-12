---
id: T0021
title: Sensory capture in Langfuse: screenshots, mouse, learning state, dataset
owner: "@NoFunCode"
status: doing
priority: medium
paths: [brain/capture_trace.py, brain/tests/test_capture_trace.py, brain/server.py, .env.example, sensor/ax.py, sensor/tests/test_ax.py, brain/mining_trace.py, brain/tests/test_mining_trace.py, brain/gate.py]  # server.py: call points only (frame hook, mouse sampler, learn pauses); sensor/frames.py is only read
---

## Goal
Everything the pet records while Learning Mode is on is visible in Langfuse and usable as a dataset: window screenshots per click, the mouse position (at every click and as a trail), keyboard events (as the sensor sees them), app focus, and when recording was paused. One Langfuse dataset item per capture batch.

## Context
- Builds on T0007 `brain/capture_trace.py` (capture-stream traces, observations as events). Missing there: screenshots (`frame_id` was only flagged), mouse position, pauses, dataset.
- **Reverses a T0016 rule** ("frames never leave the machine while learning"). Screenshots now go to Langfuse as media on the trace. Same limits as the frames: only the front window of an in-scope app (Chrome, Excel), nothing for agent actions or password fields. Switch: `CAPTURE_SCREENSHOTS=off`.
- **There is no raw keystroke tap** (no CGEventTap). The keyboard data is what the sensor emits: `key_command` (Cmd+C/V/S/Z, Enter, Tab, Esc) and `text_commit` (redacted by the sensor, then masked by `ai.tracing.mask`). Not added on purpose: raw keys would include passwords and other apps.
- Mouse: `CGEventGetLocation` (no permission needed), global screen points, origin top-left. Only sampled while an in-scope app is in front.

## Extension 12.12 (afternoon): Apple Accessibility sensor + mining decisions
- **Sensor** `sensor/ax.py` (`AXSensor`, PyObjC `ApplicationServices`): focus, click (element under the cursor via `AXUIElementCopyElementAtPosition`, press edge from `CGEventSourceButtonState`, no Input Monitoring), value / selection / window / menu notifications (`AXObserver` on the front app, own thread with a CFRunLoop), and a bounded window tree (<= 60 nodes) once per window title. Needs the Accessibility permission for the terminal that runs the brain (`sensor.ax.trusted(prompt=True)` shows the dialog).
- **Privacy:** only apps in `AX_APPS` (default Chrome, Excel, Notes; `all` = every app); any other front app produces nothing, not even its name. Secure fields and labels with password/token/iban words carry no label or value info. Values are never content: shape and length only (`AX_VALUES=on` shows text of non-secure fields). `AX_SENSOR=off` disables it.
- **Langfuse:** `ax:<kind>` events in the same `capture-stream` batch (input = element role/label/path/window/frame/cursor, metadata = app/role/label/window), root output `ax_events`, `ax_by_kind`, `ax_top_roles`; dataset item input gets `ax_events` (no trees).
- **Mining decisions:** `brain/mining_trace.py` writes one `routine-mining` trace per distinct mining result (Watcher hook `on_mined`): `sessions` event, one `pattern:<key>` event per PrefixSpan pattern with `output.decision` = kept | rejected (+ why, from `gate.routine_verdict`) | pruned, scores `mining_patterns`, `mining_routines_kept`. The offer / quiet verdict stays in the `gate` span of `pet-suggestion`.
- **Miner input:** AX events do not reach the miner by default (the Chrome/Excel sensors already cover the demo). `AX_FEED_MINER=on` converts them (`sensor.ax.to_observation`, `via: "ax"`) and feeds the watcher.
- **Method references** (looked up): Robidium and SmartRPA (routine discovery in UI logs via sequential pattern mining), PrefixSpan-py (what `brain/mining.py` implements), pyax (AXObserver patterns in Python).
- **Checked live:** AX events from TextEdit and T3 Code (app, focus, window, tree, value, selection, with typed text never in the payload); synthetic capture + mining traces read back from Langfuse (session `ax-live-check`). Not run: a real Chrome/Excel session with the whole brain.

## Needs from others
- [ ] T0016 @Duysburg: FYI, screenshots from `sensor/frames.py` now also go to Langfuse (via a `FrameBuffer` subclass in `brain/`, your file stays unchanged). Tell me if D1 / the "frames stay local" rule should win.

## For others
- Env (all default on, `off` disables): `CAPTURE_SCREENSHOTS`, `CAPTURE_MOUSE`, `CAPTURE_DATASET` (dataset name, default `capture-sessions`). Also `CAPTURE_MOUSE_HZ` (5), `CAPTURE_MOUSE_FLUSH_S` (2).
- **What one `capture-stream` trace holds:** `obs:<kind>` events (input = the observation, camelCase, + `cursor {x,y}` for human actions; metadata.frame_id), `screenshot` (input.image = Langfuse media JPEG ≤1280 px, metadata.frame_id joins it to its obs), `mouse:trail` (input.points = `[ts_ms, x, y]`, metadata.bbox), `recording:paused` / `recording:resumed` (an out-of-scope app is in front; the app is not named), `source:snapshot`. Root output: counts incl. `screenshots`, `mouse_points`, `pauses`.
- **Coordinates:** global macOS screen points, origin top-left of the main display; with several displays they can be negative.
- **Dataset `capture-sessions`:** one item per closed batch with observations. `id` = `source_trace_id` = the batch's trace id (a retry overwrites). `input = {session, scope, screen, observations: [...]}` (masked), `metadata = {session_id, trace_id, closed, observations, screenshots, mouse_points, by_kind, by_app, origins}`, no `expected_output` yet (add labels in Langfuse or from the mined routines). The screenshots stay on the trace; the item links to it.
- Hooks in `brain/server.py`: `TracedFrameBuffer` replaces `FrameBuffer` (same API, calls `_frame_ready` from the grab thread), `MouseRecorder.run()` is a task while watching (live sensor only; never in replays or tests), `mouse.flush()` before `capture.close()` on stop.
- Check: `uv run pytest brain/tests/test_capture_trace.py`; live: a synthetic batch arrived in Langfuse (media reference, mouse trail, dataset item with `source_trace_id`), then was deleted again.

## Log
- 2026-12-12 PM: AX sensor, `ax:*` events in the capture stream, `routine-mining` decision trace; 24 new offline tests, suite green
- 2026-12-12 claimed, see Goal
- 2026-12-12 built: screenshots as Langfuse media, cursor on every human obs + mouse trail, pause marks, dataset item per batch; 16 offline tests, suite 267 passed (+1 known red in executor/tests/test_lanes.py); live check against Langfuse ok. Not run: a real grab with Screen Recording permission on the demo laptop. status stays doing until the team OKs the privacy change (Needs)
