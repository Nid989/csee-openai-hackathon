---
id: T0028
title: Mock ERP site plus the invoice PDFs it books
owner: "@nidhir"
status: done
priority: high
paths: [demo/erp/, demo/tests/test_erp.py]  # + hook lines marked T0028 in demo/reset.py
---

## Goal
A fictional ERP on its own port where a vendor invoice is booked, and the 6 invoice PDFs that feed it. It can be reset and seeded, and every booking can be checked through an API.
Done when: it runs with `cd demo/erp && npm run dev`, `uv run python -m demo.make_invoices` writes `demo/invoices/*.pdf`, `__reset?seed=1` pre-fills the 2 invoices booked by hand, and `demo/tests/test_erp.py` passes.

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
- [x] T0010 @NoFunCode: FYI, hook lines go into `demo/site.py` / `demo/reset.py`, marked `T0028`.

## For others
**Run:** a Next.js 16 app in `demo/erp/`: `cd demo/erp && npm install && npm run dev` → http://127.0.0.1:8792 (`PORT=…` to change). It runs on its own, only when the ERP workflow is recorded. Code: `lib/erp.ts` (vendors, rules, German formatting), `lib/store.ts` (state file), `app/api/*` (API), `app/*/page.tsx` + `app/invoices/new/form.tsx` (pages). Pages: `/dashboard`, `/invoices`, `/invoices/new`, `/vendors`; `/` redirects to `/invoices`. Look: "ACME Finanzen", the approved canvas design (light, DM Sans), **all UI text in German** (amounts as `1.038,28 €`). API field names and values stay English.
**State:** `demo/erp/.erp-state.json` (gitignored, `ERP_STATE_FILE` to move it), read on every request, so bookings survive a restart. No file = the seeded start.
**Reset:** `POST /__reset` (empty) or `POST /__reset?seed=1` (01 `INV-2026-001` Hafenblick € 1,038.28 and 03 `RE-24817` Hansen € 999.60 booked by hand). `demo.reset` does `seed=1`, `demo.reset --clean` does empty (when the ERP is not running it deletes or empties the state file instead). There is no reset button in the UI. Left to book after a seeded reset: 02, 04, 06; 05 is refused.
**API:**
- `GET /api/invoices` → `{"invoices": [inv, …]}` newest first. `inv` = `{no, invoice_no, vendor_id, vendor, date, due, description, currency, net, tax_rate, vat, total, method, terms, customer_no, iban, bic, gl, attachment, booked_at}`. Amounts are strings with 2 decimals (`"2951.20"`, same as `make_invoices.Invoice.canonical()`), dates ISO, `tax_rate` an int, `no` our number `INV-2026-00430`, `00431`, ….
- `POST /api/invoices` with the same field names (`vendor_id, invoice_no, date, due, description, currency, net, tax_rate, vat, total, method, terms, customer_no, iban, bic, gl, attachment`, all strings) → `200 {"ok": true, "invoice": inv, "message": "Gebucht als INV-2026-00432 · 2.951,20 € an Nordlicht GmbH.", "count"}`; refused → `422` (or `409` for a duplicate) `{"ok": false, "kind": "warn"|"bad", "field", "error"}` (`error` is German, for the page). Amounts may be typed as copied (`2.480,00 €`, `£ 1,234.50`); dates ISO, `14.11.2026` or `14/11/2026`.
- `GET /api/vendors` → `{"vendors": [{id, name, iban, bic, terms, currency, method, gl}]}`.
**Verify a booking (T0026):** `GET /api/invoices` has the `invoice_no` with the same `total`; in the page, `[data-testid=erp-booked]` holds "Gebucht als …".
**Refusals, in this order (server and page use the same rules):** no vendor; no invoice no; no date; no due date; no net; no tax rate; no tax amount; **no total** (05); net + tax ≠ total; **no IBAN unless the method is ACH** (02 is ACH, books without IBAN); **IBAN ≠ the chosen vendor's** (the two "Nordlicht GmbH": V-104 is invoice 04's, V-105 is the decoy); **invoice no already booked** (409, case-insensitive). Rate × net = tax is only a live hint, not a refusal.
**Vendors:** V-101 Hafenblick Druck GmbH, V-102 Bluebird Web Studio LLC (USD, ACH, no IBAN), V-103 Kaffeerösterei Hansen KG, V-104 / V-105 Nordlicht GmbH, V-106 Thistle & Finch Ltd (GBP), V-107 Atelier Lumière SARL. Picking a vendor fills IBAN, BIC, currency, terms, method and GL account; the person then checks the IBAN against the PDF.
**Testids:** `erp-vendor` (a native `<select>`), `erp-vendor-option-<id>` (its `<option>`s), `erp-invoice-no`, `erp-date`, `erp-due` (`type=date`), `erp-description`, `erp-currency`, `erp-net`, `erp-tax-rate`, `erp-vat`, `erp-total`, `erp-method`, `erp-terms`, `erp-customer-no`, `erp-iban`, `erp-bic`, `erp-gl`, `erp-attach` (file input; only the file name is kept), `erp-book` (submit), `erp-booked` / `erp-error` (the status box after Book), `erp-clear`, `erp-cancel`, `erp-new`, `erp-invoice-row` (with `data-invoice-no`), `erp-vendor-row-<id>`, `nav-dashboard`, `nav-invoices`, `nav-vendors`.
**Gotchas:** labels the CUA sees are German ("Lieferant", "Rechnungsnr. des Lieferanten", "Rechnungsdatum", "Fälligkeitsdatum", "Nettobetrag", "Steuersatz", "Steuerbetrag", "Gesamtbetrag (brutto)", "Zahlungsart", "Sachkonto", button "Rechnung buchen"); terms show as "30 Tage netto" but post as `Net 30`. The vendor picker lists names only (so "Nordlicht GmbH" twice) and is a native `<select>` styled with `appearance: base-select`, so a CUA picks an option rather than clicking a list item (`tests/fixtures/make_multi.py` says `listitem`). The date fields are Chrome date pickers: typing digits fills day/month/year in turn. `form_of(base, i)` in `demo/tests/test_erp.py` builds the correct form fields for `INVOICES[i]`, handy for eval ground truth. The tests start their own `npm run dev` on a free port (build folder `.next-test`), so a running ERP is not touched; they skip until `npm install` was run.

## Log
- 2026-12-12 @diersmann: invoice PDFs + `demo/make_invoices.py` split off to T0029; this task keeps the ERP. Use `demo.make_invoices.INVOICES` for vendors/seed.
- 15:20 created, split off from T0023 (different owner)
- 2026-12-12 @diersmann: owner @nidhir (as agreed in the team).
- 2026-12-12 15:21 built: `demo/erp.py` (:8792, canvas design, server-side validation, state file), hooks in `demo/site.py` (starts the ERP) and `demo/reset.py` (`reset_erp`), `demo/tests/test_erp.py` (15 green). Checked in the browser: IBAN mismatch refused, V-104 books, "Just booked". Real ERPNext dropped (see PROGRESS Decisions).
- 2026-12-12 vendor picker shows names only, white dropdown lists (`appearance: base-select`), Reset demo button removed (reset via `demo.reset` / `/__reset`), whole UI translated to German.
- 2026-12-12 rebuilt as a Next.js 16 app in `demo/erp/` (owner's choice), same design, German texts, API, testids and rules; `demo/erp.py` and the `demo.site` launcher hook removed (apps start per workflow). Tests run against `npm run dev` (15 green).
