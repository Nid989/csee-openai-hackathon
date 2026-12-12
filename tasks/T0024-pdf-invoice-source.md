---
id: T0024
title: PDF invoices as a record source (sensor, snapshot, source switch, status sidecar)
owner: "@diersmann"
status: doing
priority: high
paths: [sensor/pdf.py, executor/pdf.py, sensor/tests/test_pdf.py]  # + lines marked T0024 in sensor/observer.py, brain/server.py (source switch), executor/run.py (book factory), pyproject.toml (pypdf)
---

## Goal
Copying a field from an invoice PDF links the copy to that invoice, just as a copy from Excel or Notes links to its row. The brain and executor treat the PDF folder as one more table.
Done when: check M5 passes live (Preview, copying vendor, invoice number and total), `PdfSource.snapshot()` returns 6 records from `demo/invoices/`, and `PdfBook.write_field(id, "Status", "Booked")` shows up in the next snapshot.

## Context
- Spec: `docs/multi-workflow.md` §3.5. Model to copy: the Notes source of T0018 (`sensor/notes.py`, `executor/notes.py`, `poll_notes_once` and the Notes enricher in `sensor/observer.py`, the front-app source switch in `brain/server.py`).
- `PdfSource(folder)`: one record per PDF, id = `InvoiceNo`, fields from text extraction (`pypdf`) plus label regexes. A cached `ask_json` extraction (through `ai/llm.py`, keyed by file hash) is the fallback. `status` comes from `<folder>/status.json`.
- **Sensor:** with Preview (`com.apple.Preview`) or Chrome's PDF viewer in front, a pasteboard change whose normalised text matches a field of exactly one invoice becomes `copy` + `record_ref {source_id: "pdf:<folder>", record_id, field}`. Normalise by trimming and collapsing whitespace and line breaks, and compare amounts as numbers (`1.234,50 €` == `1234.50`).
- **Brain:** a PDF viewer in front switches the scope to `pdf:<folder>` (env `PET_INVOICES`, default `demo/invoices`). Add the viewer to the default allowlist (`skills/allowlist.json` seed, T0021).
- **Executor:** `PdfBook` has the same interface as `ExcelBook` / `NotesBook`; it writes only Status, into `status.json`.
- **Risk first:** measure how copying from Preview behaves before building the rest (line breaks, ligatures, the € sign). If Preview is unreliable, use Chrome's PDF viewer.

## Needs from others
- [ ] T0028: `demo/invoices/*.pdf` (or a first sample PDF early, so extraction can start).
- [ ] T0007/T0008 @NoFunCode: FYI, enricher in `sensor/observer.py` and source switch in `brain/server.py`, marked `T0024`.

## For others
- **Source id:** `pdf:<folder>`, e.g. `pdf:demo/invoices`. A relative folder resolves against the repo root. Env `PET_INVOICES` (default `demo/invoices`) sets the folder; `brain/server.py:invoices_source()` builds the id. It is added to the default `PET_WORKBOOKS` list.
- **Records:** `PdfSource("pdf:demo/invoices").snapshot()` gives one `SourceRecord` per `*.pdf` (sorted by file name), `id` = InvoiceNo, `row` = index + 2. Columns: `InvoiceNo, Vendor, Date, Due, Net, VAT, Total, IBAN, Status`. Values are the text as printed (`1.234,50 €`), whitespace collapsed. PDFs without an invoice number are skipped.
- **Layout the regexes read (T0028):** one `Label: value` per line. Labels (case-insensitive): `Invoice No` / `Invoice number` / `Invoice #`, `Vendor` / `From` / `Supplier`, `Date` / `Invoice date`, `Due` / `Due date`, `Net` / `Subtotal`, `VAT` / `VAT (19%)` / `Tax`, `Total` / `Total due` / `Amount due`, `IBAN`. Other layouts go to one cached `ask_json` call (cache: `$TMPDIR/pet-pdf-extract-cache.json`, keyed by the PDF's sha256).
- **Status:** `<folder>/status.json` = `{"INV-2026-001": "Booked"}`. Reset: delete the file or write `{}`. Seed: write the keys you want. `PdfBook(source_id).write_field(id, "Status", "Booked")` writes only that key; any other header raises `ExcelError`. The executor writes "Booked" for `pdf:` sources (`executor/run.py:_done_status`).
- **Sensor:** with Preview in front (or Chrome with a `.pdf` tab open), a pasteboard change becomes `copy` + `record_ref {source_id, record_id, field, row}` (app = Preview, app_class `spreadsheet`) only if the text equals a field of exactly one invoice. Comparison: trimmed, whitespace collapsed, case-insensitive; Net/VAT/Total also as numbers (`1.234,50 €` == `1234.50` == `1,234.50`); IBAN ignoring spaces. A vendor with two invoices is ambiguous and not recorded.
- **Brain:** Preview in front switches the scope to `pdf:<PET_INVOICES>`. Chrome in front does not switch the scope (keeps the current one), so open the PDFs in Preview for the demo.
- **Allowlist:** new app key `preview` (default on) in `brain/home.py`; it gates `pdf:` folders and adds `com.apple.Preview` to the bundle ids. `pdf:` entries may contain `/` (no `..`). The TypeScript `Allowlist` type in `app/` has no `preview` toggle yet; a missing key counts as on.

## Log
- 15:00 created from T0022
- 2026-12-12 sensor/pdf.py, executor/pdf.py, enricher (observer), source switch (server), PdfBook factory + "Booked" (run), `preview` allowlist key (home), tests. Open: live M5 check in Preview, 6 records from demo/invoices (T0028 not landed yet).
