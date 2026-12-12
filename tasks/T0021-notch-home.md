---
id: T0021
title: Notch home: Start (KPIs, Learning Mode, debug recording), Apps (allowlist), Routines, Settings
owner: "@diersmann"
status: done
priority: high
paths: [brain/home.py, brain/tests/test_home.py, app/src/renderer/components/NotchPanel.tsx, app/src/renderer/notch.css, app/src/shared/kpis.ts, app/tests/kpis.test.mjs]  # + call points marked `T0021` in brain/server.py, sensor/frames.py, app/src/shared/{protocol.ts,settings.ts,engine.js}, app/src/renderer/{App.tsx,components/Overlay.tsx,lib/state.ts,lib/brain.ts,lib/previews.ts}, app/src/main/main.ts
---

## Goal
The notch panel becomes the app's home, with four tabs:
- **Start:** fun KPIs (time saved, coffees, episodes), the Learning Mode switch, and a debug button that records a replayable session.
- **Apps:** the allowlist the user edits. A switch each for Chrome, Excel and Notes, plus the websites, workbooks and Notes folders.
- **Routines:** the saved skills.
- **Settings:** pet, detailed cards, review, restart, quit.

## Context
Plan: `~/.claude/plans/plan-that-we-can-magical-bee.md`. The allowlist was hard-coded (`LEARN_BUNDLE_IDS`, `PET_ORIGINS`, `PET_WORKBOOKS`). Nothing counted the time saved across runs.

## Needs from others
- none

## For others
- **Messages** (`app/src/shared/protocol.ts`):
  - brain → pet `home:state {stats, routines, allowlist, recording}`. It is sent on connect, on `home:get`, after a skill save, after every run (`run:done`), after an allowlist change and on recorder start/stop.
  - pet → brain `home:get`, `allowlist:set {allowlist}` and `record:toggle {recording}`.
- **Allowlist** (`brain/home.py` `Allowlist`):
  - Stored in `skills/allowlist.json`; env (`PET_ORIGINS`, `PET_WORKBOOK(S)`, `PET_NOTES_FOLDER`) only seeds the defaults.
  - Notes folders sit in `workbooks` as `notes:<folder>`.
  - Chrome off → `Scope.origins = []`. Excel off → no `.xlsx` workbooks. Notes off → no `notes:` source. Any app switched off pauses learning while it is in front (`learning_paused(front, allowlist.bundle_ids())`).
  - A bad entry refuses the whole set; the brain then echoes what it has stored.
  - A change while watching (no run) restarts the sensor on the new scope.
  - An explicit `Brain(scope=...)` (tests, replays) wins until the allowlist is edited.
- **Stats** (`skills/stats.json`): `secondsSaved += verified × (by-hand s per row − 6 s)`. The by-hand pace is the routine's `mean_duration_s` from the offer, else 60 s.
- **Debug recording:**
  - Start writes every ingested observation to `recordings/<stamp>.jsonl` (`PET_RECORDINGS_DIR`), with the snapshot as `<stamp>.snapshot.json`. Starting it also turns watching on; Learning Mode off ends it.
  - Replay: `PET_REPLAY=recordings/<stamp>.jsonl uv run python -m brain`.
- **Tabs:** `TABS` and `Setting.tab` in `app/src/shared/settings.ts`. A new setting picks `tab: 'start' | 'settings'`. `NOTCH_PANEL_H` is 278 for every tab; long lists scroll in `.notch-body`.
- **Previews:** `settings`, `settings-start`, `settings-apps`, `settings-routines` and `settings-settings` (stage buttons, `npm run shoot`).

## Log
- created, plan approved by @diersmann (4 tabs, KPIs + recording on Start)
- built: brain/home.py + 7 tests (stats, allowlist, routines, recorder, ws round trip), NotchPanel tabs, KPIs (kpis.ts + tests), demo engine fakes the home. pytest, typecheck, 20 app tests green. Not yet tried live on the notch Mac.
