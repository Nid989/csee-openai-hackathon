---
id: T0031
title: Notch redesign: idle peek, watching island (mascot + stop), offer with apps, step screenshots, Do for me
owner: "@NoFunCode"
status: done
priority: high
paths: [app/src/renderer/components/OfferCard.tsx, app/src/renderer/components/Overlay.tsx, app/src/renderer/styles.css]  # + call points marked `T0031` in app/src/shared/protocol.ts, app/src/renderer/lib/{state.ts,previews.ts}, app/src/main/main.ts
---

## Goal
From Erik's sketch (2026-12-12): idle = only the peek as now; watching = the island has the mini mascot in the left ear and a stop (X) in the right ear; a detected workflow = the island grows into a recommendation: mascot top left surrounded by the apps involved, the steps as scrollable screenshot cards under the notch, X (discard) and "Do for me".

## Context
Sketch pages in the T3 thread. Replaces the old watching look (cat beside the notch + "Learning" ear) and the old offer card (chips + Not now / Do it).

## Needs from others
- none

## For others
- **States:** off = only the peek (unchanged, T0020). Watching/muted = island with ears: left the mini mascot (click also opens the home), right a stop X (`watch:toggle false`). Learning paused = mascot greyed with a z, no longer hidden behind the notch. The pet seat beside the notch is hidden while watching and offering; it comes back for preflight/working.
- **Offer** (`OfferCard.tsx`, island `OFFER_W` = 600): mascot with up to 4 app tiles (from `workflowName` ends + step apps), title/estimate under the notch, steps as scrollable screenshot cards, X = `pet:choice not_now` (snooze picker removed), Do for me = `accept`.
- **Screenshots:** optional `frames?: string[]` on `pet:suggest` (one data URL per step, same index as `steps`). Without frames each card draws a stand-in (sheet / web form / PDF). Brain could fill it from `key_frames` like the review card does.
- **Real step screenshots:** `brain/step_shots.py` `offer_shots(chips)` → (steps, frames). Default pack: `use cases/crm/workflow/steps/` (11 JPEGs + `steps.json`, cut from the cua-driver recording by `use cases/crm/workflow/extract_step_shots.py`; re-run it after a new recording). When the pack exists, every offer's steps are the recorded steps with their screenshots. `PET_STEP_SHOTS=<dir>` = another pack, `PET_STEP_SHOTS=off` = mined chips, no frames. Stage preview: `Offer recorded`.
- **Home panel (no tabs):** only the pet picker and Quit. Start/stop lives in the island's right ear: **Assist me** (white pill) while off and the panel is open, the red X while watching. The tray's toggle is labelled "Assist me" too. The old Start/Apps/Routines tabs and their code are gone from `NotchPanel.tsx` (brain `home:state` still arrives, unused by the panel).
- **Hover:** within 14 px of the shut island (`NEAR`, rect 0 is padded) opens the home after 90 ms, off and watching alike; closes 300 ms after leaving. "Assist me" closes it at once and blocks hover until the pointer has left the island.
- **Shots:** `PET_SHOOT_ONLY=watching,offer-crm npm run shoot` limits the screenshot run.

## Log
- created
- watching ears (mascot + stop), offer card with app orbit, step screenshot strip, X / Do for me; typecheck, 31 app tests, build, stage shots green. Not tried live on the notch Mac.
- offers carry the 11 recorded step screenshots (brain/step_shots.py + pack); home panel cut to pet picker + Quit, start = Assist me in the right ear; 261 pytest, 31 app tests, build green.
- Assist me closes the home and lands in watching; hover near the notch opens the home while watching too (checked in the stage with a scripted hover/click).
- X ("Stop Assist me") in the right ear whenever Assist me is on, also while a card is up (not on the offer); shown at once after the click (local `starting`, 4 s fallback) instead of waiting for watch:state.
