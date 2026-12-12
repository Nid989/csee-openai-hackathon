---
id: T0016
title: One build spec for interfaces, trigger and acceptance
owner: "@nikibecky"
status: doing
priority: high
paths: [SPEC.md]
---

## Goal
`SPEC.md` settles how the pieces behave: the pet messages, the trigger and the P0 checks, so T0007–T0010 can build in parallel. Done when the team has answered S1–S4 in §10.

## Context
Merges `PLAN_Reconciled_V1.md`, `PLAN_Reconciled_V2.md`, the contracts in code (`protocol.ts`, `sensor/schema.py`, `brain/schema.py`, `executor/api.py`) and the routine-detection research.

## Needs from others
- [ ] T0009 @NoFunCode: the three "Must" app changes in `SPEC.md` §10 (no scripted demo after a live connection, show drafts in preflight, show all counts after recall)
- [ ] T0010 @NoFunCode: key the send ledger by `source_id + record_id`, not `run_id` (`SPEC.md` §6.4), so a restart cannot message someone twice
- [ ] T0012 @diersmann: agree that `SPEC.md` is the reference (S1) and offers come after 2 leads (S4)
- [ ] T0015 @Duysburg: agree that screenshots for the SOP writer are P1 and off by default (S3)
- [ ] T0006 @Duysburg: add `runs/` to `.gitignore` (it will hold names and messages)

## For others
- T0007: `SPEC.md` §3 (what the types do not say), §8.
- T0008: §4 trigger, §5 messages with the app's quirks, §7 LLM calls.
- T0009: §5 and the change list in §10.
- T0010: §3, §6 run and safety, §10.

## Log
- 2026-12-12 created; trigger thresholds tried on hand-written token sequences only
