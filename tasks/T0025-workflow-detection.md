---
id: T0025
title: Detection tells workflows apart: site tokens, workflow key and name, status per column
owner: "@diersmann"
status: done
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
- [x] T0023: CRM testids and port. The fixture uses Erik's CRM (`btn-new-contact`, `field-*`, `btn-save`) on :8791.
- [ ] T0028: ERP testids and port, same reason. (Fixtures use the spec's testids and :8792.)
- [ ] T0008 @NoFunCode: FYI, token format changed in `brain/mining.py` (`browser@<site>|…`), and the closed-pattern filter in `prefixspan` now compares only patterns with the same session set (same result, fast on long form routines). Skills saved before no longer match live tokens on recall; none are checked in.

## For others
- **Token format:** a browser token is `browser@<site>|kind|role:label`. `<site>` comes from `mining.site_of(url)`: `network` (:8790), `crm` (:8791), `erp` (:8792), `hr` (:8793) on 127.0.0.1/localhost, otherwise `host:port`. A browser event without a url keeps the site of the page before it. Spreadsheet, Notes and PDF tokens are unchanged. Use `mining.token_app(tok)` for the app class (`browser`), never `tok.split("|")[0]`; `mining.token_site(tok)` gives the site.
- **Workflow identity** is on `Candidate` and `Sop` (optional, None in old skills): `workflow_key` (`"sheet|crm|submit|button:btn-save"` for Erik's CRM), `workflow_name` (`"Leads → CRM"`, `"Leads → network"`, `"Invoices → ERP"`), `status_field` (`"CRM"`, `"Status"`, None for PDFs) and `status_value` (`"Added"`, `"Sent"`). Computed by `mining.workflow_identity(rc, sessions)`. `writer.template_sop` copies the fields onto the Sop, so a saved skill keeps them.
- **T0026, status column:** read `sop.status_field` / `sop.status_value` to know which column to write and what to write there. If `status_field` is None (PDF, notes), keep the per-source default (`run._done_status`). Eligibility (`gate.eligible(snap, exclude, status_field, status_value)`) reads only that column. `DONE_STATUSES` now also contains `added`, `booked` and `posted`.
- **Offer:** `pet:suggest` carries `workflowName` / `workflowKey` when they are known. `Decision.key` (used by mute and "never") is the workflow key. The review keeps matching live choices by the pattern hash. Among routines that pass, the gate offers the one whose last round is most recent. `pet-suggestion` traces carry `workflow_key` and `workflow_name` as metadata, and the `detect-pattern` span has them in its output.
- **Recall:** when saved skills tie on the first steps but differ later (outreach and CRM both start with the sheet copy), the gate waits for the next live step instead of calling the tie-break. Truly identical prefixes still go to the tie-break.
- **Routines tab:** `home:state.routines[]` has `workflowKey` / `workflowName`.
- **Fixtures:** `tests/fixtures/multi/` (`outreach`, `crm`, `invoices`, `outreach-then-crm`), rebuilt with `uv run python tests/fixtures/make_multi.py`. Tests: `brain/tests/test_multi_workflow.py` (M1–M4, no LLM).

## Log
- 15:00 created from T0022
- 2026-12-12 @diersmann: site tokens, workflow key/name/status column on Candidate+Sop, status per column, latest-routine offer choice, recall waits instead of tie-break on diverging prefixes, prefixspan closed filter by session set (A×2+B×2 took 5–10 s, now instant). M1–M4 pass offline; 395 Python tests green. Live CRM/ERP check waits for T0023/T0028.
- 2026-12-12 @diersmann: CRM fixture switched to Erik's CRM and the real leads; `prefixspan` skips extensions that cannot be closed (identical output on all fixtures and 12,000 random cases; a 17-step CRM pair went from 0.47 s to <1 ms per mine).
