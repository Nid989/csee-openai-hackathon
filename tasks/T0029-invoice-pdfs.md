---
id: T0029
title: Invoice PDFs in varied layouts and languages (split from T0028)
owner: "@diersmann"
status: doing
priority: high
paths: [demo/make_invoices.py, demo/invoices/, sensor/tests/test_invoices.py]  # + parser labels in sensor/pdf.py (T0024, mine too)
---

## Goal
`uv run python -m demo.make_invoices` writes 6 fictional invoice PDFs to `demo/invoices/`, each in a different layout (labels next to / above values, tables, two columns, a footer) and language or number format (EN, US, DE, FR, UK). `PdfSource("pdf:demo/invoices").snapshot()` reads all 6 with regexes only, no LLM.
Done when: `sensor/tests/test_invoices.py` passes (every field of every invoice, the LLM fallback switched off) and copies from Preview match (M5, live).

## Context
- Split from T0028 (2026-12-12, @diersmann): T0028 keeps the ERP (`demo/erp.py`, its tests, site/reset hooks); the PDFs and `make_invoices.py` move here.
- Spec: `docs/multi-workflow.md` §3.5. T0028's constraints stay: invoice 4 is from "Nordlicht GmbH" (the duplicate name in the ERP vendor picker, told apart by IBAN), invoice 5 has no total (flagged).
- Fictional vendors only. IBANs use check digits `00` (never valid, so never a real account).
- One layout is adapted from sparksuite/simple-html-invoice-template (MIT); the notice is in `demo/invoices/THIRD_PARTY.md`.

## Needs from others
- [ ] T0028 owner: build the ERP vendors and seed from `demo.make_invoices.INVOICES` (canonical values, see "For others"), so the PDFs and the ERP never drift apart.

## For others
_(filled in when built)_

## Log
- 2026-12-12 created, split from T0028
