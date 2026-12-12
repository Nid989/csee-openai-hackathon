---
id: T0026
title: Form-fill runs: field preflight, verify per destination, status per workflow
owner: "@unassigned"
status: next
priority: high
paths: [executor/tests/test_form_fill.py]  # + lines marked T0026 in brain/writer.py (plan), brain/plan.py (mark_irreversible), executor/cua_lane.py, executor/cua_agent.py (prompt), executor/run.py, executor/drivers.py, app/src/shared/protocol.ts (preflight fields)
---

## Goal
The pet can run Leads → CRM and Invoice → ERP, not only message and post routines. The user approves the field values per record, each save is verified in the destination's API, and that workflow's own status value is written.
Done when: M6 in `docs/multi-workflow.md` §4 passes live for B and C. That means verified saves, CRM = "Added" / sidecar = "Booked", the duplicate contact and the duplicate vendor are parked as questions, and the flagged records are skipped. Outreach (A) and posts still pass.

## Context
- Spec: `docs/multi-workflow.md` §3.6. Suggested lead: @NoFunCode (owns `executor/`).
- **Preflight:** `writer.plan` builds one text per record today. For routines with several pasted fields and no message template, it should instead build `fields: {name: value}` per record. Extend `run:preflight` / `run:approve` in `protocol.ts` with an optional `fields` per draft (agree on this with T0027).
- **Irreversible:** `mark_irreversible` tags "Save" after CRM inputs and "Book" after ERP inputs (a submit after record values were written into a form).
- **Verify:** CRM checks `GET :8791/api/contacts` for the email, or `[data-testid=crm-saved]`. ERP checks `GET :8792/api/invoices` for the InvoiceNo and total, or `[data-testid=erp-booked]`. Do not hard-code "Sent": the status value comes from the routine's recorded write-back (as T0018 did for "Posted").
- **CUA lane:** `cua_lane.py` counts a row as verified only if the agent says sent AND the sheet Status reads "Sent". Make it check the workflow's status column and value instead.

## Needs from others
- [ ] T0023: CRM API and testids.
- [ ] T0028: ERP API and testids.
- [ ] T0024: `PdfBook` for writing the invoice status.
- [ ] T0025: the workflow's status column and value on the Candidate / Sop.
- [ ] T0027: render `fields` in the preflight.

## For others
_(fill in: preflight shape, verification rules, how to add another destination)_

## Log
- 15:00 created from T0022
