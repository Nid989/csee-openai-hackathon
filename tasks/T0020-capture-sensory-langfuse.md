---
id: T0020
title: Sensory capture in Langfuse: screenshots, mouse, learning state, dataset
owner: "@NoFunCode"
status: doing
priority: medium
paths: [brain/capture_trace.py, brain/tests/test_capture_trace.py, brain/server.py, .env.example]  # server.py: call points only (frame hook, mouse sampler, learn pauses); sensor/frames.py is only read
---

## Goal
Everything the pet records while Learning Mode is on is visible in Langfuse and usable as a dataset: window screenshots per click, the mouse position (at every click and as a trail), keyboard events (as the sensor sees them), app focus, and when recording was paused. One Langfuse dataset item per capture batch.

## Context
- Builds on T0007 `brain/capture_trace.py` (capture-stream traces, observations as events). Missing there: screenshots (`frame_id` was only flagged), mouse position, pauses, dataset.
- **Reverses a T0016 rule** ("frames never leave the machine while learning"). Screenshots now go to Langfuse as media on the trace. Same limits as the frames: only the front window of an in-scope app (Chrome, Excel), nothing for agent actions or password fields. Switch: `CAPTURE_SCREENSHOTS=off`.
- **There is no raw keystroke tap** (no CGEventTap). The keyboard data is what the sensor emits: `key_command` (Cmd+C/V/S/Z, Enter, Tab, Esc) and `text_commit` (redacted by the sensor, then masked by `ai.tracing.mask`). Not added on purpose: raw keys would include passwords and other apps.
- Mouse: `CGEventGetLocation` (no permission needed), global screen points, origin top-left. Only sampled while an in-scope app is in front.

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
- 2026-12-12 claimed, see Goal
- 2026-12-12 built: screenshots as Langfuse media, cursor on every human obs + mouse trail, pause marks, dataset item per batch; 16 offline tests, suite 267 passed (+1 known red in executor/tests/test_lanes.py); live check against Langfuse ok. Not run: a real grab with Screen Recording permission on the demo laptop. status stays doing until the team OKs the privacy change (Needs)
