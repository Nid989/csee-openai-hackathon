---
id: T0009
title: Ask — Electron pet, approval and handback
owner: "@NoFunCode"
status: doing
priority: high
paths: [app/]
---

## Goal
Demonstrate discovery, decline, reviewed execution, pause, cancellation, optional save and recall with no repeat save prompt.

## Context
Use [PLAN_Gerrit.md](../PLAN_Gerrit.md) §§4–9 and 14–16 for contracts, milestones and checks. PLAN.md is the original reference.

Own Electron, React, tray and watch controls. Start with a fake WebSocket server. Show selected scope and actual recording state. Render verified, failed, unknown and skipped separately. Exercise disconnect, approval edits and stale responses.

## Needs from others
- [ ] T0008: WebSocket stub and sample payloads by M0

## For others
Send pet:shown and pet:choice with traceId via §5. T0008 handles feedback scoring. Provide a scripted dual-flow rehearsal before live integration.

## Log
- 00:45 @NoFunCode claimed: build the notch pet from the "Notch pet UI" design as a runnable Electron app in app/, Felix as the default pet, the design cat as an option, scripted fake brain until T0008 is live
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md
