---
id: T0024
title: PDF invoices as a record source (sensor, snapshot, source switch, status sidecar)
owner: "@unassigned"
status: next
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
- [ ] T0023: `demo/invoices/*.pdf` (or a first sample PDF early, so extraction can start).
- [ ] T0007/T0008 @NoFunCode: FYI, enricher in `sensor/observer.py` and source switch in `brain/server.py`, marked `T0024`.

## For others
_(fill in: source id format, field names, how to seed/reset status.json)_

## Log
- 15:00 created from T0022
