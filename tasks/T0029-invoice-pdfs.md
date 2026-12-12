---
id: T0029
title: Invoice PDFs in varied layouts and languages (split from T0028)
owner: "@diersmann"
status: done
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
- **Make them:** `uv run python -m demo.make_invoices [out_dir]` (Playwright Chromium) writes `demo/invoices/01-INV-2026-001.pdf` … `06-F-2026-0093.pdf`. The PDFs are committed, so a rebuild is only needed after a change.
- **Canonical values for the ERP (T0028):** `from demo.make_invoices import INVOICES, BUYER`. `inv.canonical()` → `{InvoiceNo, Vendor, Date (ISO), Due (ISO), Net, VAT, Total, IBAN}` as strings, amounts like `"2951.20"`. Invoice 5 has `Total == ""` (flagged). Invoice 2 (US vendor) has `IBAN == ""`.
- | # | InvoiceNo | Vendor | Layout | Printed total |
  |---|---|---|---|---|
  | 1 | INV-2026-001 | Hafenblick Druck GmbH | `Label: value`, EN, `EUR 1,038.28` | 1038.28 |
  | 2 | 2026-0412 | Bluebird Web Studio LLC | US web template (MIT), `$415.80`, no vendor label | 415.80 |
  | 3 | RE-24817 | Kaffeerösterei Hansen KG | DIN 5008 letter, labels without `:`, vendor only in the sender line | 999.60 |
  | 4 | NL-2026-0458 | **Nordlicht GmbH** (duplicate name in the ERP picker; IBAN `DE00 1001 0010 0555 0001 11`) | two columns, IBAN only in the footer | 2951.20 |
  | 5 | INV-77031 | Thistle & Finch Ltd | labels above values, `£`, **no total** | — |
  | 6 | F-2026-0093 | Atelier Lumière SARL | French facture, `1 585,56 €` (narrow no-break space) | 1585.56 |
- **The parser (`sensor/pdf.py`)** now reads EN/DE/FR labels, labels with no colon or on the line above the value, VAT rates in the label (`zzgl. 19 % MwSt.`), the IBAN anywhere in the text, and, when there is no vendor label, the first company name (legal form: GmbH, KG, SARL, LLC, Ltd …) that is not the buyer (env `PET_BUYER`, default `Katzbach Consulting GmbH`). All 6 parse without the LLM (`sensor/tests/test_invoices.py`).
- Every amount is unique across the invoices, so a copied amount always points at one invoice. Keep it that way when adding invoices.
- `demo/invoices/status.json` is git-ignored (run state).

## Log
- 2026-12-12 created, split from T0028
- 2026-12-12 done: 6 invoices, 6 layouts (EN, US/MIT template, DIN 5008, two-column DE, UK stacked, FR facture); parser extended; 18 tests
