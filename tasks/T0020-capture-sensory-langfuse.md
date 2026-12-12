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
- Env: `CAPTURE_SCREENSHOTS` (default on), `CAPTURE_MOUSE` (default on), `CAPTURE_DATASET` (dataset name, default `capture-sessions`, `off` disables).

## Log
- 2026-12-12 claimed, see Goal
