---
id: T0026
title: "Form-fill runs: field preflight, verify per destination, status per workflow"
owner: "@unassigned"
status: next
priority: high
paths: [executor/tests/test_form_fill.py]  # + lines marked T0026 in brain/writer.py (plan), brain/plan.py (mark_irreversible), brain/schema.py (Preflight, RunPlan), brain/server.py (_preflight), executor/run.py, executor/drivers.py, executor/cua_lane.py, executor/cua_agent.py (prompt)
---

## Goal
The pet can run Leads → CRM and Invoice → ERP, not only message and post routines. The user approves the field values per record, each save is checked in the destination, and the workflow's own status column gets its value.
Done when: M6 in `docs/multi-workflow.md` §4 passes live for B, and for C once the ERP exists (T0028). That means: verified saves, CRM = "Added" / sidecar = "Booked", the duplicate contact (L005) and the duplicate vendor are asked as questions, and the flagged records are skipped. Outreach (A) and posts still pass.

## Context
- Spec: `docs/multi-workflow.md` §3.6, aligned to Erik's CRM on 2026-12-12. Suggested lead: @NoFunCode (owns `executor/` and the CRM).
- **Ready to start (2026-12-12):** detection (T0025), pet UI (T0027), PDF status (T0024) and the CRM (T0023) are in. Only C's live check waits for the ERP (T0028, @nidhir).
- **Run B by hand first:** `uv run python -m demo.crm` (:8791, open `/?reset=1` once), `demo/leads.xlsx` (new `Email`, `CRM` columns). The recorded routine is in `tests/fixtures/multi/crm.jsonl`: Kontakt erstellen → paste Name, Role, Email → stage → Erstellen → CRM = Added.

### What to build (with the code it touches)
1. **Approval before the save.** `brain/plan.py` `mark_irreversible` tags a submit as irreversible only after a message or post field (`_MESSAGING_TARGET_RE`). In B that never happens, so "Erstellen" would run without approval. Rule: a submit after record values were pasted into a form on a browser site is irreversible. `brain/writer.py` sets `risk="irreversible"` only when there is a GENERATE node: same fix there.
2. **Field preflight.** `writer.plan` builds one text per record (`_pasted_field` finds only one pasted column, for posts). For a routine without a message template and with several pasted fields, build `fields: {label: value}` per record from the paste/input nodes before the irreversible step (`slot.source` = `…header=<Column>`, label = the target's label: Vorname, Jobbezeichnung, E-Mail). Add `fields: dict[str, dict[str, str]]` to `Preflight` and to `RunPlan` in `brain/schema.py`. In `brain/server.py` `_preflight` (≈ line 1025), send `{"rowId", "name", "text": "", "fields": {...}}`: this shape is already agreed with T0027, and the pet renders it. Read the approved `fields` back from `run:approve` and treat them as binding (the executor pastes the approved value, not the cell).
3. **Flagged up front.** A record missing a pasted column is an issue (`writer._issues`). For B that's L008 (no e-mail): it goes to `flagged`, not to the run.
4. **Status per workflow.** `executor/run.py` `_finish_status` always writes `Status` with `_done_status()` ("Sent", "Posted" or "Booked"). The skip on line ≈466 only holds back fields named `status`. For B both are wrong: the recorded `CRM` write would run as an ordinary step, and then "Sent" would land in `Status`. Use `sop.status_field` / `sop.status_value` (T0025: "CRM" / "Added"; None for PDF and notes, which keep `_done_status`). Write it once, after verification.
5. **Verify in the destination.** `executor/drivers.py` `_SENT_SEL` knows only `msg-sent` and `post-item`.
   - CRM: `page.evaluate("JSON.parse(localStorage.getItem('sprocket-crm-v1')).contacts")` contains the e-mail (`demo.crm.STORAGE_KEY`). Don't use the toast: it stays up 3.2 s and can belong to the save before.
   - ERP (T0028): `GET :8792/api/invoices` has the InvoiceNo with the same total, or `[data-testid=erp-booked]`.
6. **Parked question.** CRM: after "Erstellen", `[data-testid=form-error]` "…existiert bereits: Tom Becker." → park the record with the question "Update or skip?" (reason `several_matches` or `unexpected_screen`). Close the modal (`btn-cancel`) before the next record.
7. **CUA lane.** `executor/cua_lane.py` counts a row as verified only if the agent says sent AND the sheet's Status reads "Sent" (lines ≈19, 287, 315). Use the workflow's status column and value.

### Gotchas
- The CRM is a hash-routed static page: the URL stays `/#kontakte` and the form is a modal (`form-contact`), so don't wait for navigation.
- `field-companyId` is a select over the CRM's own companies; the leads' companies are not in it. Leave it empty until T0023 decides (see T0023 Needs).
- Name goes whole into `field-first` (Vorname); the CRM shows first + last, so "Anna Keller" reads correctly.

## Needs from others
- [x] T0023: CRM testids and how to verify (Erik's CRM, see T0023 "For others").
- [ ] T0028 @nidhir: ERP API and testids (spec: `erp-*`, `GET /api/invoices`, port 8792).
- [x] T0024: `PdfBook` writes the invoice status (`executor/pdf.py`, chosen in `executor/run.py` ≈179).
- [x] T0025: `sop.status_field` / `sop.status_value` and `workflow_key` / `workflow_name` on Candidate and Sop.
- [x] T0027: the pet renders `fields` in the preflight and sends edited `fields` back in `run:approve`.
- [ ] T0023 @NoFunCode: which company handling (sample data or text field).

## For others
_(fill in: preflight shape as built, verification rules, how to add another destination)_

## Log
- 15:00 created from T0022
- 2026-12-12 @diersmann: made ready. Context points at Erik's CRM, and the two code gaps are named (no approval before the CRM save, Status hard-wired in `_finish_status`). Needs updated: only the ERP (T0028) and the company handling (T0023) are open.
