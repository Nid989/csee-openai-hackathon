---
id: T0028
title: Mock ERP site plus the invoice PDFs it books
owner: "@nidhir"
status: next
priority: high
paths: [demo/erp.py, demo/tests/test_erp.py]  # + hook lines marked T0028 in demo/site.py, demo/reset.py
---

## Goal
A fictional ERP on its own port where a vendor invoice is booked, and the 6 invoice PDFs that feed it. It can be reset and seeded, and every booking can be checked through an API.
Done when: it runs with `uv run python -m demo.erp` (or from the `demo.site` launcher), `uv run python -m demo.make_invoices` writes `demo/invoices/*.pdf`, `__reset?seed=1` pre-fills the 2 invoices booked by hand, and `demo/tests/test_erp.py` passes.

## Context
- Spec: `docs/multi-workflow.md` §3.1, §3.5, §3.6 (workflow C). The CRM is T0023: Erik's static Ship IT CRM, served by `demo/crm.py` on :8791. A server like that is the simplest pattern for the ERP as well; the pet already names :8792 `erp` (`brain/mining.py` SITES), so keep that port.
- Fixtures already use the testids below (`tests/fixtures/make_multi.py`, `invoice()`). If you change a testid, update the fixture and run `uv run pytest brain/tests/test_multi_workflow.py`.
- Model to copy: `demo/feed.py` (Flow B). No real brands: fictional vendors and styling.
- **ERP (8792):** `/invoices` and `/invoices/new` with a vendor picker, InvoiceNo, Date, Due, Net, VAT, Total, and a Book button. The vendor picker lists two vendors named "Nordlicht GmbH" with different IBANs (the parked question in the run).
- **Stable testids:** `erp-vendor, erp-vendor-option-<id>, erp-invoice-no, erp-date, erp-due, erp-net, erp-vat, erp-total, erp-book, erp-booked`.
- **API:** `GET /api/invoices`, `POST /api/invoices`, `GET /api/vendors`, `POST /__reset[?seed=1]`. State is kept in memory plus `demo/.erp-state.json`.
- **PDFs moved to T0029 (@diersmann, 2026-12-12).** Original note: `demo/make_invoices.py` renders 6 HTML invoices to `demo/invoices/*.pdf` with Playwright `page.pdf()` (already a dependency). Labels: `Invoice No, Vendor, Date, Due, Net, VAT, Total, IBAN`. Invoice 4 is from the duplicate vendor name, and invoice 5 has no total (flagged). Keep the layout simple, one label per line, so T0024 can parse it with regexes.
- **Ship one sample PDF first.** T0024 needs it to test copying from Preview, the biggest risk.

## Needs from others
- [ ] T0010 @NoFunCode: FYI, hook lines go into `demo/site.py` / `demo/reset.py`, marked `T0028`.

## For others
_(fill in: port, testids, API shapes, PDF field labels once built)_

## Log
- 2026-12-12 @diersmann: invoice PDFs + `demo/make_invoices.py` split off to T0029; this task keeps the ERP. Use `demo.make_invoices.INVOICES` for vendors/seed.
- 15:20 created, split off from T0023 (different owner)
- 2026-12-12 @diersmann: owner @nidhir (as agreed in the team).
