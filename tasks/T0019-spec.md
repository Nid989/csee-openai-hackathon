---
id: T0019
title: "Spec: what the pet promises, acceptance checks and open gaps"
owner: "@nikibecky"
status: doing
priority: high
paths: [SPEC.md]
---

## Goal
`SPEC.md` says how the pet must behave and how we check it before the freeze. Done when S1–S6 are answered and every "Must" gap in §9 is fixed or consciously dropped.

## Context
Was T0016 for a short time; that number belongs to Learning Mode (@Duysburg). Field names stay in code, the spec covers behaviour only. Checked against `main` at `a75dca5` by reading the code.

## Needs from others
- [x] T0010 @NoFunCode: G1 (fixed by @nikibecky 2026-12-12, please review), a `pending` or `unknown` send from an earlier run must block a new send (`executor/ledger.py: sent_elsewhere`)
- [ ] T0009 @NoFunCode: G3, show name and text of every message in the preflight card
- [ ] T0008 @NoFunCode: G4, keep the result visible after a recall run (wait before `watch:state`)
- [ ] T0016 @Duysburg: one live check that Mail gives no events and no images (A11)
- [ ] T0011 @NoFunCode (built it; the task has no owner now): G6, keep names and message texts out of `capture-stream` (`brain/capture_trace.py`), or tell us it is intended

## For others
- Open gaps with the smallest fix: `SPEC.md` §9. Acceptance checks: §8.

## Log
- 2026-12-12 rewritten for the built product, renumbered from T0016 to T0019
- 2026-12-12 created; first version described the plan, not the code
