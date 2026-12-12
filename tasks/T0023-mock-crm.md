---
id: T0023
title: "CRM for Leads → CRM: Erik's Ship IT CRM on :8791, plus Email and CRM columns in leads.xlsx"
owner: "@NoFunCode"
status: doing
priority: high
paths: ["use cases/crm/fake-crm/", demo/crm.py]  # + lines marked T0023 in demo/data.py
---

## Goal
Workflow B (Leads → CRM) runs against Erik's Ship IT CRM (`use cases/crm/fake-crm/`). A lead from `leads.xlsx` is saved there as a contact, the CRM can be reset, and a save can be checked.
Done when: `uv run python -m demo.crm` serves the CRM on :8791, `/?reset=1` has the duplicate lead, and the pet sees the CRM as the site `crm`.

## Context
- Spec: `docs/multi-workflow.md` §3.1, §3.2, §3.6 (aligned to this CRM on 2026-12-12). The ERP is T0028 (@nidhir).
- 2026-12-12 decision (@diersmann): Erik's CRM is the CRM. It replaces the mock CRM this task first described (`/api/contacts`, `crm-*` testids).
- It's a static page; its data is in `localStorage['sprocket-crm-v1']`, with no server API. `/?reset=1` loads the sample data, `/?empty=1` an empty account.
- Contact form (`#kontakte` → `btn-new-contact` → modal `form-contact`): `field-first`, `field-last`, `field-email`, `field-phone`, `field-companyId` (select over the CRM's companies), `field-title`, `field-stage`, `field-source`, `field-owner`; save `btn-save`, error `form-error`, toast `toast`.

## Needs from others
- [ ] @NoFunCode: please review the 2 lines added to `use cases/crm/fake-crm/data.js` (marked T0023): the sample contact Tom Becker `tom.becker@fjord-systems.example` = lead L005, so saving him again gives "existiert bereits" (the parked question).
- [ ] @NoFunCode: company. `field-companyId` is a select over the CRM's own companies, and none of the leads' companies are in it, so B leaves the company empty for now. Options: add the leads' companies (`demo/data.py` LEADS) to the sample data, or make the company a text field with suggestions. Tell T0026 which one.
- [ ] T0010 @NoFunCode: `demo.reset` writes only `Status`; it should also clear the `CRM` column (and set L001–L002 = Added without `--clean`). The shipped `leads.xlsx` is clean (nothing done, CRM empty).
- [ ] @NoFunCode: optional: a reset the demo script can call. localStorage can only be cleared in the browser, so today the reset is opening `http://127.0.0.1:8791/?reset=1` in the demo Chrome (T0026 can do that over CDP).

## For others
- **Start:** `uv run python -m demo.crm` → `http://127.0.0.1:8791/` (`DEMO_CRM_PORT` to change it). `demo/crm.py` serves `use cases/crm/fake-crm/` unchanged. `demo.crm.STORAGE_KEY` = `sprocket-crm-v1`.
- **Pet:** :8791 is in the default `PET_ORIGINS` (`brain/server.py`). Tokens say `browser@crm|…` (`brain/mining.py` SITES).
- **Data:** `demo/leads.xlsx` has two new columns at the end, `Email` and `CRM` (`demo/data.py`: `email()`, `NO_EMAIL`). The shipped file is clean (nothing done); `data.build()` without `clean` gives L001–L002 Status = Sent and CRM = Added. L008 has no e-mail (flagged), and L005 is already in the CRM.
- **Check a save:** `page.evaluate("JSON.parse(localStorage.getItem('sprocket-crm-v1')).contacts")` has the e-mail. Don't use the toast: it stays 3.2 s, so it can belong to the save before.
- **Duplicate:** the save is refused and `[data-testid=form-error]` reads "Ein Kontakt mit dieser E-Mail-Adresse existiert bereits: <Name>."
- Checked headless on 2026-12-12: a new lead → "Kontakt erstellt" and in localStorage; L005 → the duplicate error.

## Log
- 15:00 created from T0022
- 15:20 split: CRM only; the ERP and invoice PDFs moved to T0028 (different owner)
- 2026-12-12 @diersmann: the CRM is Erik's Ship IT CRM (owner @NoFunCode). Added `demo/crm.py` (:8791), :8791 in PET_ORIGINS, `Email`/`CRM` columns in leads.xlsx, duplicate sample contact L005 in data.js. Open: company field, reset hook (see Needs).
