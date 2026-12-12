---
id: T0022
title: Multi-workflow spec: detect and tell apart outreach, Leads → CRM and Invoice → ERP
owner: "@diersmann"
status: doing
priority: high
paths: [docs/multi-workflow.md]
---

## Goal
The team builds against one spec for detecting three workflows (Excel → LinkedIn-style outreach, Leads → CRM, Invoice PDFs → ERP), and the work is split into owned tasks T0023–T0028.
Done when: `docs/multi-workflow.md` is agreed, each of T0023–T0028 has an owner, and the demo storyline (T0017) includes the new flows.

## Context
- Design and acceptance checks: `docs/multi-workflow.md`.
- Decided 2026-12-12 by @diersmann: invoices come from **PDF** files; the demo shows the workflows **one after another**, not mixed; this task delivers the spec and the split only, no code.
- The hard case is outreach vs CRM: same sheet, same first copy, different destination. Site-aware tokens (§3.1) and a status column per workflow (§3.2) are what separate them.

## Needs from others
- [ ] T0017 @Duysburg: add the scenes for Leads → CRM and Invoice → ERP to `docs/demo-video-storyline.md` (sequential: A, B, C, then recall picks B over A).
- [ ] T0016 @nikibecky: `SPEC.md` §1 says "Out: other apps". Point to `docs/multi-workflow.md` for the multi-workflow scope.
- [ ] @team: owner for T0026 (form-fill runs, ready to start). T0023 = @NoFunCode (his CRM), T0028 = @nidhir.

## For others
- Read `docs/multi-workflow.md` §3 before touching tokens, eligibility, preflight or verification.
- Ports: network 8790 (exists), CRM 8791, ERP 8792. Site names in tokens: `network`, `crm`, `erp`.
- Workflow key = source kind + destination site + last consequential token. Group mute, "never" and the Routines tab by this key.

## Log
- 15:00 created: spec `docs/multi-workflow.md`, tasks T0023–T0027 split off
- 15:20 mock CRM and ERP split into T0023 (CRM) and T0028 (ERP + invoice PDFs): two different owners
- 2026-12-12 spec aligned to Erik's Ship IT CRM (`use cases/crm/fake-crm/`, served on :8791 by `demo/crm.py`); T0023 → @NoFunCode, T0028 → @nidhir, T0026 made ready.
