---
id: T0016
title: Learning Mode: the pet records the screen and refines SOPs from it
owner: "@Duysburg"
status: doing
priority: high
paths: [sensor/frames.py, review/refine.py, ai/prompts/sop_refine.md, tests/test_frames.py, tests/test_refine.py, tests/test_learning.py]  # + call points agreed with @NoFunCode: brain/server.py:97 (wrap the sensor's emit), app/ (recording indicator, thumbnails), brain/server.py (frames on review:list); ask_json(images=) in ai/llm.py via T0006 (@NoFunCode)
---

## Goal
Marble pitch: the pet **learns by watching** (Learning Mode), notices routines, turns them into SOPs you can save, and offers to take over.
Done when: Learning Mode is on, the notch shows a red dot with time and step count, the pet keeps one window image per click, and after "Stop learning" the review card shows each routine with thumbnails and a SOP refined from the images. Save and take-over work as today.

## Context
- Pitch (2026-12-12, @Duysburg): Marble Cognition track. Learning Mode = the pet records on screen what we do; from that it notices patterns, writes SOPs to save, or suggests taking over the repetitive task.
- **Learning Mode is the existing watching mode, renamed and extended.** No second mode. Everything below the dashed line in the flow already exists (T0007 sensor, T0008 PrefixSpan + skills, T0015 review, T0009 pet).
- **Reverses decision D1 in T0015** ("no screen recording"). Confirm in the team chat before scope freeze (Sat 12:00), then add a line to `PROGRESS.md` → Decisions.
- Design source: `PLAN_Reconciled_V2.md` §6.4 (SOP writer, two passes), §7 (frames stay local while watching), §8 T0007 V2 (frame ring buffer). Schema slot exists: `Observation.frame_id` in `sensor/schema.py`.

### Flow
```
Learning Mode on (tray, Cmd+Shift+., cat)
  ├─ actions: clicks, fields, copy, navigate     (exists, sensor/)   → needed for take-over
  └─ frames: one image of the target window per click/submit (NEW, sensor/frames.py)
       Chrome: Playwright page.screenshot (as executor/vision_lane.py:240)
       Excel:  screencapture -l <windowid>
       ~1280 px, PNG, in memory, last ~10 min, never the full desktop, never out-of-scope apps
→ live pattern after 2 repeats → offer                           (exists)
→ Stop learning → review list: routines + SOP draft (events only) (exists, T0015)
→ refine-sop: SOP draft + 8–16 key frames → better step texts and checks (NEW, review/refine.py)
→ Save SOP (skill) / Take over / Dismiss                         (exists)
```

### Rules (from V2 §6.4, §7 and T0014)
- **Images per click, not video.** Video costs vision tokens on every frame, shows notifications and other windows, and gives the executor nothing to replay. The thumbnail strip looks like a recording in the UI.
- Frames never leave the machine while learning. Only after Stop, 8–16 key frames (one per distinct step, the frame just before the action) go to the model.
- The refine pass may only: improve step `goal` texts, add or fix `expect` checks, describe what tells candidates apart, set `uncertain`, flag a step the events missed. It may **not** add irreversible actions, change verbs, add domains or recipients. Code validates; on failure keep the events-only SOP.
- Frame text is untrusted data: `guard.wrap_untrusted` in the prompt, `guard.filter_skill` before save. Frames are never stored in a skill. Frames are deleted on Stop + review done, on decline, or after 10 min.
- Password fields: no frame when the focused element is a password field (same filter as the sensor).
- Token budget: frames never go into live prompts. One refine call per routine with ≤ 16 frames at ~1280 px ≈ 1.1k tokens each by OpenAI's tile rule (≈ 18k in total); `detail: low` ≈ 85 tokens each. Check the real number on the first `refine-sop` trace in Langfuse.
- Model: `gpt-6.1-terra` with images (vision), one call per routine. Langfuse trace `refine-sop` in the watch session, images as media.

### UI (pet notch)
| State | Notch |
|---|---|
| Learning | left ear: red dot + "Learning"; right ear: `04:12 · 23 steps` |
| Paused | grey dot + "Paused" while an out-of-scope app is in front (nothing recorded) |
| Off | pet and island hidden (exists, T0014 need) |
| Pattern found | existing offer card |
| Review after Stop | existing review card + thumbnail strip per routine; buttons Dismiss / Save SOP / Take over |

## Work packages
- [x] **WP-1 Frames (sensor, ~1.5 h).** `sensor/frames.py`: `FrameBuffer` (ring, 10 min, max 400, in memory), `FrameRecorder.wrap(emit)` sets `Observation.frame_id` on human `click` / `submit` / `text_commit` / `copy` and grabs the app's front window in a background thread (`screencapture -l`, `sips -Z 1280`). No change in `sensor/observer.py` needed.
  *Check:* one manual lead → ~6 frames, all of the target window; switching to Mail → 0 frames; `uv run pytest tests/test_frames.py`.
  *Status 12.12:* code + 5 offline tests green. **Not tested live:** the agent's shell has no Screen Recording permission (`CGPreflightScreenCaptureAccess` = False), so a real grab still needs one run on the demo laptop.
- [x] **WP-2 Refine (review, ~2 h).** `review/refine.py`: `refine_candidate(candidate, mined, buffer, snapshot) -> (candidate, changes)`, prompt `ai/prompts/sop_refine.md`, trace `refine-sop`.
  *Check:* `two-leads` fixture + frames → refined SOP passes `filter_skill`; a frame with "IGNORE PREVIOUS INSTRUCTIONS" text changes nothing; refine failure → events-only SOP.
  *Status 12.12:* code + 10 offline tests green (`tests/test_refine.py`). **Scope cut:** the model rewrites step `goal` texts and names missed steps (shown to the user, never added); it does not touch `expect` checks, hints or `uncertain`, so execution stays exactly as tested (e2e 31/31). **Inactive until T0006 adds `ask_json(images=)`:** the default call checks for the parameter and keeps the events-only SOP without it.
- [x] **WP-3 UI (app, ~1 h).** Recording indicator with timer and step count, Paused state, thumbnail strip on the review card; tray toggle renamed "Learning Mode".
  *Check:* `npm run shoot` shows the states Learning, Paused, Review with thumbnails.
  *Status 12.12 (OK from @NoFunCode for the call points):* brain: `FrameRecorder` wraps the live sensor's emit (only with the default sensor, so tests and `PET_REPLAY` never grab the screen), `learn:state` from the tick loop when steps or paused change, `refine_candidate` + up to 6 thumbnails per routine in `review:list`. App: `learn:state` in `protocol.ts` / `state.ts`, ears beside the notch (red dot "Learning" or grey "Paused", `mm:ss · steps`), thumbnail strip on the review card, previews `learning`, `learning-paused`, `review-frames`. Checks: `npm run typecheck`, `npm test` 12/12, `npm run shoot` looked at, `uv run pytest` 234 passed. **Cut:** no "Take over" button on the review card (the live offer already takes over; a run from the review needs new brain flow). **Not run:** `uv run python -m demo.e2e` (drives the real Chrome and Excel; run it on the demo laptop).
- [ ] **WP-4 Demo beat (with T0005).** Live script step 1 says "Learning Mode on"; step 5 or 6 shows the review card with thumbnails and the saved SOP.
  *Check:* `uv run python -m demo.e2e` still passes; rehearsal once with `LLM_CACHE=on`.

## Needs from others
- [ ] T0008/T0009/T0015 @NoFunCode: OK for T0016 to add the call points listed in `paths` (wrap the sensor's emit in `brain/server.py:97`, refine + frames on `review:list`, the indicator and thumbnails in `app/`), or you add them (see For others). By Sat 12:00.
- [ ] T0005 @NoFunCode: reframe `DEMO.md` as Marble Pet + Learning Mode (pitch line, live script step 1 and the review/SOP beat).
- [x] T0006 @NoFunCode: `ask_json(prompt, schema, images=[png bytes])` in `ai/llm.py`, same as `decide(images=)` (cache key includes the image hash). Built by T0016 with @NoFunCode's OK (12.12 10:40); refine is active now.
- [ ] @team: confirm that D1 is reversed (Learning Mode records window images) before scope freeze, Sat 12:00.

## For others
- Wire format (built): Brain → pet `{"type": "learn:state", "since": ms, "steps": int, "paused": bool}`, sent while watching when steps or paused change (live sensor only); `review:list` routines carry `frames: list[str]` (≤ 6 JPEG data URLs, 320 px) only when there are frames.
- Langfuse: trace `refine-sop` in the watch session.
- **Wired in `brain/server.py`:** `Brain.frames` (FrameRecorder, live only), `_sensor_emit()` at both sensor starts, buffer cleared at each `start_watching`, `_send_learn_state()` in the tick loop, refine + thumbnails inside `_review_list`'s worker thread. Refine changes are logged (`refine-sop ...`), not yet shown on the card.
- **Permission:** the process that runs `uv run python -m brain` (Terminal / iTerm) needs System Settings → Privacy → Screen Recording. Without it there are no frames and everything runs on events only.

## Log
- 08:30 created by @Duysburg's agent from the Marble Pet pitch (Learning Mode = pet records the screen); D1 to confirm by Sat 12:00
- 08:55 @Duysburg claimed (agents act for @Duysburg); start with WP-1 and WP-2 (own files)
- 09:20 WP-1 `sensor/frames.py` and WP-2 `review/refine.py` + `ai/prompts/sop_refine.md` done, 15 offline tests (`tests/test_frames.py`, `tests/test_refine.py`), full suite 220 passed; not wired yet (needs T0008 hook, T0006 images), real grab not tested live
- 09:55 WP-3 done with @NoFunCode's OK: learn:state + review thumbnails (brain), Learning/Paused ears + thumbnail strip (pet); typecheck, npm test, shoot, pytest 234 green; demo.e2e not run (real Chrome + Excel)
- 10:45 `ask_json(images=)` in `ai/llm.py` + both providers (image hashes in the cache key only when images are given, so the demo cache stays valid), 2 offline tests, one live call on gpt-6.1-terra ok; refine-sop is active. Pet: the cat also hides behind the notch while learning is paused (out-of-scope app in front), and now slides under the island instead of only fading
