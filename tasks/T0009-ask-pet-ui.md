---
id: T0009
title: Ask — Electron pet, approval and handback
owner: "@NoFunCode"
status: done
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
- **Run:** `cd app && npm install && npm start` (notch overlay) or `npm run stage` (mock desktop). See `app/README.md`.
- **Brain contract (T0008), per PLAN_Reconciled_V2 §5:** the app connects to `ws://127.0.0.1:8787/pet`; exact TS shapes in `app/src/shared/protocol.ts`. Brain → pet: `watch:state`, `pet:suggest {suggestionId, origin, skillId, sopReady, message, eligibleCount, traceId, choices}`, `run:preflight {runId, draftVersion, drafts[{rowId,name,text}], flagged[{rowId,issue}]}`, `run:progress {runId, done, total, label:"<step> · <name>", target:{fx,fy}, parked, note?}`, `run:question {runId, questionId, rowId, prompt, options[{id,label,evidence[]}]}`, `run:paused`, `run:done {verified, failed, skipped, handedBack, canSave}`, `skill:rule-proposed {runId, ruleId, text}`, `pet:muted`. Pet → brain: `watch:toggle`, `pet:shown`, `pet:choice {accept|not_now|never}`, `run:approve {runId, draftVersion, drafts, skippedIds}`, `run:answer {questionId, pick, scope: this_row|remember}`, `run:pause {reason}` (proposed addition: Stop ✕ and Esc), `run:resume`, `run:cancel` (ends the run), `skill:rule-decision {save|once}`, `skills:decision {save|once}`.
- **Gaps vs V2 to agree with T0008:** `flagged` on `run:preflight`, `parked`/`note` on `run:progress`, `runId`/`ruleId` on the skill messages are additions; the per-launch token is passed with `--token=` or `PET_TOKEN` and sent as `?token=`. Drafts are shown, not edited.
- **No brain running:** after 900 ms the app plays the same script itself (`app/src/shared/engine.js`); `npm run fake-brain` serves it over the socket for testing your side.

## Log
- 02:20 @NoFunCode Fable critique round 2 applied: rule card race fixed, rule lead waits for the presenter, Save as skill waits for a decision, run:pause, glass option rows, cat no longer under the notch; 12 tests
- 01:55 @NoFunCode switched to PLAN_Reconciled_V2 flow: offer → preflight → run with parked question + Remember → rule approval → done + Save as skill; pause/resume; 11 tests
- 01:40 @NoFunCode first runnable app: notch island, Felix + marble cat, liquid-glass ✕/✓ and Stop, marble cursor, stage mode, fake brain, 7 tests
- 00:45 @NoFunCode claimed: build the notch pet from the "Notch pet UI" design as a runnable Electron app in app/, Felix as the default pet, the design cat as an option, scripted fake brain until T0008 is live
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md
- 12.12 done: live `uv run python -m demo.e2e` 31/31 on main 1bf500c (discovery, preflight, parked namesake, learned rule, L007 recovered via vision + Decisions API, recall on reordered sheet); Fable review applied
