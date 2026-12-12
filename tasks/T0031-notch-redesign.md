---
id: T0031
title: Notch redesign: idle peek, watching island (mascot + stop), offer with apps, step screenshots, Do for me
owner: "@NoFunCode"
status: doing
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

## Log
- created
