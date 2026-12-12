---
id: T0023
title: Mock CRM and ERP sites plus demo data (CRM column, invoice PDFs)
owner: "@unassigned"
status: next
priority: high
paths: [demo/crm.py, demo/erp.py, demo/invoices/, demo/make_invoices.py, demo/tests/test_crm_erp.py]  # + hook lines marked T0023 in demo/site.py, demo/reset.py, demo/data.py
---

## Goal
Two fictional web apps on their own ports: a CRM (create contact) and an ERP (book a vendor invoice). Plus the demo data that feeds them. Both can be reset and seeded, and every save can be checked through an API.
Done when: both run with `uv run python -m demo.crm` / `demo.erp` (or from the `demo.site` launcher), `__reset?seed=1` pre-fills the 2 records done by hand, and `demo/tests/test_crm_erp.py` passes.

## Context
- Spec: `docs/multi-workflow.md` §3.1, §3.5, §3.6. Suggested lead: whoever owned Flow B (`demo/feed.py` is the model to copy).
- No real brands: fictional names and styling, as with the network mock.
- **CRM (8791):** `/contacts`, `/contacts/new` with fields Name, Company, Email, Stage, and a Save button. Saving a duplicate email shows a "contact exists" banner (this is the parked question in the run).
- **ERP (8792):** `/invoices/new` with a vendor picker (two vendors named "Nordlicht GmbH" with different IBANs, for the ambiguity), InvoiceNo, Date, Due, Net, VAT, Total, and a Book button.
- **Stable testids:** CRM `crm-name, crm-company, crm-email, crm-stage, crm-save, crm-saved, crm-exists`. ERP `erp-vendor, erp-vendor-option-<id>, erp-invoice-no, erp-date, erp-due, erp-net, erp-vat, erp-total, erp-book, erp-booked`.
- **APIs:** `GET /api/contacts`, `POST /api/contacts`; `GET /api/invoices`, `POST /api/invoices`; `POST /__reset[?seed=1]`. State is kept in memory plus `demo/.crm-state.json` / `.erp-state.json`.
- **Data:** add a `CRM` column to `demo/leads.xlsx` (empty except leads 1–2 = "Added"), with one lead missing an email. Create `demo/make_invoices.py`, which renders 6 HTML invoices to `demo/invoices/*.pdf` with Playwright `page.pdf()`. Invoice 5 has no total (flagged), and invoice 4 comes from the duplicate vendor name.

## Needs from others
- [ ] T0010 @NoFunCode: FYI, hook lines go into `demo/site.py` / `demo/reset.py` (launcher and reset of all three mocks). Marked `T0023`.

## For others
_(fill in: ports, testids, API shapes once built)_

## Log
- 15:00 created from T0022
