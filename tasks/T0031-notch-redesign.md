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
- **States:** off = only the peek (unchanged, T0020). Watching/muted = island with ears: left the mini mascot (click → home panel; hover no longer opens it while watching, it would fight the stop button; closes 0.7 s after the pointer leaves), right a stop X (`watch:toggle false`). Learning paused = mascot greyed with a z, no longer hidden behind the notch. The pet seat beside the notch is hidden while watching and offering; it comes back for preflight/working.
- **Offer** (`OfferCard.tsx`, island `OFFER_W` = 600): mascot with up to 4 app tiles (from `workflowName` ends + step apps), title/estimate under the notch, steps as scrollable screenshot cards, X = `pet:choice not_now` (snooze picker removed), Do for me = `accept`.
- **Screenshots:** optional `frames?: string[]` on `pet:suggest` (one data URL per step, same index as `steps`). Without frames each card draws a stand-in (sheet / web form / PDF). Brain could fill it from `key_frames` like the review card does.
- **Shots:** `PET_SHOOT_ONLY=watching,offer-crm npm run shoot` limits the screenshot run.

## Log
- created
- watching ears (mascot + stop), offer card with app orbit, step screenshot strip, X / Do for me; typecheck, 31 app tests, build, stage shots green. Not tried live on the notch Mac.
