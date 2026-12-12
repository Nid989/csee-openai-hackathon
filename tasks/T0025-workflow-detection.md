---
id: T0025
title: Detection tells workflows apart: site tokens, workflow key and name, status per column
owner: "@diersmann"
status: doing
priority: high
paths: [brain/tests/test_multi_workflow.py, tests/fixtures/multi/]  # + lines marked T0025 in brain/mining.py, brain/gate.py, brain/server.py (offer text, trace metadata), brain/schema.py (Candidate.workflow_key/name)
---

## Goal
The brain finds outreach, Leads → CRM and Invoice → ERP as three separate routines, names each one, checks eligibility against each routine's own status column, and recalls the right saved routine from its first steps.
Done when: M1–M4 in `docs/multi-workflow.md` §4 pass as unit tests with no LLM call, and the existing 240+ tests stay green.

## Context
- Spec: `docs/multi-workflow.md` §3.1–3.4. Suggested lead: @NoFunCode (owns `brain/`), or anyone with a heads-up to them.
- **Site in token:** `event_token` emits `browser@<site>|…`. `<site>` = allowlist name of the origin, fallback `host:port`. `canon_tokens` must still read skills saved before this change (it already handles the older format).
- **Status column:** taken from the routine's final sheet-write token (`const:` slot field). `gate.eligible` and `mining._eligible_records` take that column instead of the literal `status`. If there is no sheet write, the old behaviour stays.
- **Workflow key and name:** added to `Candidate` (`workflow_key`, `workflow_name`). Mute and "never" use the key. The offer text uses the name.
- **Offer choice:** among routines that pass `is_routine`, prefer the one with the most recent last instance.
- **Fixtures:** record one live capture per flow with the debug recorder (T0021, Start tab) once T0023 and T0028 are up, or build them by hand like `tests/fixtures/make_two_posts.py`. M2 needs A×2 then B×2 on the same sheet in one file.

## Needs from others
- [ ] T0023: CRM testids and port, so fixtures and tokens match the real pages.
- [ ] T0028: ERP testids and port, same reason.
- [ ] T0008 @NoFunCode: OK for the token format change in `brain/mining.py`? It changes every saved skill's `trigger_prefix` (none are checked in).

## For others
_(fill in: Candidate fields, token format, how to get a workflow's status column)_

## Log
- 15:00 created from T0022
