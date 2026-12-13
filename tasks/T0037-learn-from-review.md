---
id: T0037
title: After review, keep what the user taught (new step sequences or new skills)
owner: "@unassigned"
status: next
priority: low
paths: []
---

## Goal
After a run or a session, the user can keep what Marble learned: save a changed step sequence into an existing skill, or save a new skill from what they did or said. After a restart, Marble recalls it.

## Context
- Parked idea from @Duysburg (Sat 12.12, 21:47). Not committed to the demo. Build only if time is left after feature freeze, or tell it as "next" in the pitch.
- Most of the backend exists from T0015 (`review/`): mine routines across a session, draft an SOP, `review:list` / `review:decision {save|edit|dismiss}`, save via `brain.skills.SkillStore.save`, guard filter (T0014). T0016 `review/refine.py` improves step texts from key frames.
- Gaps:
  1. No entry in the UI: T0021 (15:40) removed "Review routines" from the notch. The brain still answers `review:list`; `state.ts` still reduces it.
  2. The recruiting flow learns only in memory: `brain/forecast_live.py` (past cases) and `brain/routines.py` (rounds) forget everything on restart.
  3. "Completely new skill from user input" (the user describes or corrects a step in words) does not exist. It needs an LLM step plus the same guard filter as every SOP.
- Cheapest demoable slice: gap 1 only. Show the review card after "Stop learning" or after a done run, with Save / Dismiss.

## Needs from others

## For others

## Log
- 21:47 created as a parked idea, no owner
