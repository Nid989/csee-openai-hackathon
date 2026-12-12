# Multi-workflow: detect and tell apart three routines

**Status:** draft, 2026-12-12; CRM aligned to Erik's Ship IT CRM the same day. Owner: T0022 (@diersmann). Extends `SPEC.md`; where they differ, this file wins for the points below.

## 1. What we show

The pet notices three different routines, names each one, offers it on its own, and later recalls the right one from its first steps.

| # | Workflow | Source (record) | Destination | Consequential action | Status written |
|---|---|---|---|---|---|
| A | Cold outreach | `leads.xlsx` row (exists) | mock network site | Send message | `Status` = Sent |
| B | Leads → CRM | `leads.xlsx` row (same sheet as A) | Ship IT CRM (Erik's, `use cases/crm/fake-crm/`) | Kontakt erstellen | `CRM` = Added |
| C | Invoice → ERP | invoice PDF in a folder | mock ERP | Book invoice | sidecar = Booked |

**Demo shape: one workflow after another** (decided 2026-12-12). 2 rounds of A, then the offer for A. Then 2 rounds of B, then an offer that names B. Then 2 invoices, then an offer that names C. Mixing them (A, B, A, B) is out of scope. The watcher keeps resetting when the source changes, as it does today.

**The hard case is A vs B.** They use the same sheet and copy the same `{Name}`. Only the destination and the action differ. If our detection keeps A and B apart, it can tell workflows apart. (With the real CRM, B starts with "Kontakt erstellen" in the CRM before the first copy, so recall already tells them apart at step 1. The gate still handles routines that share their first steps: §3.4.)

## 2. Why the current pipeline needs changes

The miner (`brain/mining.py`) has no knowledge of any specific workflow; Flow B (posts) was found with no code changes. Four things still assume there is only one workflow:

1. **Tokens lack the site.** `event_token` = `app|kind|role:label`. Every mock page is served from `127.0.0.1:8790`, so A, B and C only differ by field labels.
2. **One status column.** `gate.eligible` and `mining._eligible_records` read a column named `status`. Once A marks a lead "Sent", that lead also counts as done for B.
3. **One offer, no name.** The gate offers `ranked[0]`, the highest score. Nothing says *which* workflow it is, so the pet cannot say "Leads → CRM".
4. **Message-shaped runs.** The preflight approves one text per record, and the executor verifies `msg-sent` / `post-item` and writes "Sent" / "Posted". B and C fill **several fields** that are copied, not generated, and each destination proves success differently.

## 3. Rules (what each task builds against)

### 3.1 Workflow identity
- **Site in the token.** Each mock app runs on its own port: network 8790 (exists), CRM 8791 (`uv run python -m demo.crm`, serves Erik's CRM unchanged), ERP 8792. The port → name table is `SITES` in `brain/mining.py`. A browser token becomes `browser@<site>|kind|role:label`, where `<site>` is the allowlist's name for the origin (`network`, `crm`, `erp`), falling back to `host:port`. Spreadsheet, Notes and PDF tokens do not change.
- **Workflow key** = `source kind` + `destination site` + `last consequential token`. The key, not the PrefixSpan hash, is what mute, "never" and the Routines tab group by. Two routines with the same key are the same workflow.
- **Workflow name**: built in code as `"<Source> → <Destination>"` (`Leads → CRM`, `Invoices → ERP`, `Leads → network`). `label-steps` may improve it. The offer shows the name: "You added 2 leads to the CRM. Add the other 6?"

### 3.2 Status per workflow
- A workflow's **status column** is the column written by its final sheet-write token (the `const:` slot). A writes `Status`, B writes `CRM`. A record is eligible for a workflow if **that** column is empty or not done. Every other column is ignored.
- `leads.xlsx` gets `Email` and `CRM` columns at the end (`demo/data.py`). `CRM` is empty except for the 2 leads done by hand. L008 has no e-mail (flagged). L005 already exists in the CRM's sample data (the parked question).
- PDF records have no cells. Their status lives in a sidecar `status.json` in the invoice folder (`{invoice_no: "Booked"}`), written through the same `write_field` interface as `ExcelBook` and `NotesBook`.

### 3.3 Which offer
- Offer only routines that pass `is_routine` (verified outcome, ≥2 records, a parameter bound to a column).
- When several pass, offer the one whose **latest instance is most recent**, not the highest score. Shown one after another, the routine just done twice is the one the user means.
- A Langfuse trace `pet-suggestion` carries `workflow_key` and `workflow_name` as metadata, so dashboards can be split by workflow.

### 3.4 Recall
- `match_prefix` on `trigger_prefix`, as before. With the site in the token, A and B no longer share a prefix. A starts with the sheet copy and then `browser@network|…`. B starts with `browser@crm|click|button:btn-new-contact`. If saved skills share their first steps and differ later, the gate waits for the next live step. The tie-break (an LLM call) runs only when their first steps are identical.

### 3.5 Invoices from PDF
- **Data:** `demo/invoices/*.pdf`, 6 invoices from fictional vendors. They are rendered from HTML with Playwright (`page.pdf()`, already a dependency), so they need no new dependency. Fields: `InvoiceNo, Vendor, Date, Due, Net, VAT, Total, IBAN`.
- **Source:** `PdfSource(folder).snapshot()` turns each PDF into one `SourceRecord` (id = `InvoiceNo`). Text extraction needs one new dependency (`pypdf`). Fields are read with label regexes, since we wrote the layout ourselves. A cached `ask_json` extraction (keyed by file hash, through `ai/llm.py`) is the fallback for unknown layouts. Source id is `pdf:<folder>`.
- **Sensor:** when a PDF viewer is in front (Preview, or Chrome's PDF viewer), a pasteboard change whose text equals a field of exactly one invoice becomes `copy` + `record_ref`. This is the same approach as the Notes enricher (`sensor/observer.py`, T0018). The brain switches the source to `pdf:<folder>` when the viewer is in front.
- **Risk:** copying from a PDF can add line breaks or change spaces (`1.234,50 €` vs `1234.50`). Compare after trimming and collapsing whitespace, and compare amounts as numbers. Test this live **first**. If Preview fails, open the PDFs in Chrome's viewer.

### 3.6 Runs that fill forms (B, C)
- **Preflight** shows a small table per record (field → value), not a message. Pasted values come from the record; nothing is generated. Approval stays binding (SPEC §6.1).
- **Irreversible:** "Save contact" and "Book invoice" are tagged `irreversible`, so they run only after approval.
- **The CRM (B)** is a static page that keeps its data in the browser's `localStorage` (key `sprocket-crm-v1`); there is no server API. On `#kontakte`, `btn-new-contact` ("Kontakt erstellen") opens the modal `form-contact`. Fields: `field-first` (Vorname: gets the whole `Name`, which the CRM shows as the full name), `field-title` (Jobbezeichnung ← `Role`), `field-email` (E-Mail ← `Email`), `field-stage` (select, default `lead`). Saved with `btn-save` ("Erstellen"). `field-companyId` is a select over the CRM's own companies; the leads' companies are not in it, so B leaves it empty for now. `/?reset=1` loads the sample data, `/?empty=1` an empty account.
- **Verified:** CRM: read `localStorage['sprocket-crm-v1']` over CDP (`page.evaluate`); `contacts[]` has the e-mail. Not the toast: "Kontakt erstellt" stays up for 3.2 s, so a failed save right after a good one still shows it. ERP: `GET /api/invoices` has the `InvoiceNo` with the same total, DOM check `erp-booked`. Only then is the status written.
- **Parked questions (one per flow, like Jan Weber):**
  - B: the contact already exists. The CRM refuses the save and shows `form-error` "Ein Kontakt mit dieser E-Mail-Adresse existiert bereits: Tom Becker." The question: "Update or skip?"
  - C: the vendor picker shows two vendors with the same name. The question asks which one, with the IBAN as evidence.
- **Flagged:** one invoice has no total (INV-77031), and one lead has no e-mail (L008 Daniel Okafor). These are skipped up front.

## 4. Acceptance (offline unless marked live)

| # | Check | Task |
|---|---|---|
| M1 | Each workflow's fixture (2 rounds) yields exactly one routine with the right name and status column | T0025 |
| M2 | Fixture with A×2 then B×2 on the same sheet: 2 routines, different keys, never merged; the offer after B names B | T0025 |
| M3 | A lead marked Sent (A) is still eligible for B | T0025 |
| M4 | A and B saved: starting a CRM entry recalls B, starting a search on the network site recalls A, with no tie-break call | T0025 |
| M5 | Copying a vendor name, an invoice number or a total from a PDF in Preview yields a `copy` with the right `record_ref` (live) | T0024 |
| M6 | Each flow runs live: approve, verified actions, status written, the parked question is asked, and the flagged record is skipped | T0026 |
| M7 | The offer card and the Routines tab show the workflow name; the preflight shows the field table for B and C | T0027 |

## 5. Tasks

| Task | What | Depends on |
|---|---|---|
| T0022 | This spec, decisions, coordination | none |
| T0023 | CRM = Erik's Ship IT CRM on :8791, `Email`/`CRM` columns in `leads.xlsx` | T0022 |
| T0028 | Mock ERP, invoice PDFs | T0022 |
| T0024 | PDF invoice source: sensor, snapshot, source switch, sidecar status | T0028 (PDFs) |
| T0025 | Detection: site tokens, workflow key and name, status per column, offer choice, fixtures M1–M4 | T0023, T0028 (testids) |
| T0026 | Form-fill runs: field preflight, verify per destination, status per workflow | T0023, T0028, T0025, T0024 |
| T0027 | Pet and notch: workflow name on offers and in Routines, field table in the preflight | T0025, T0026 |
