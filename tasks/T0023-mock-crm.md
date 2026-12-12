---
id: T0023
title: Mock CRM site plus the CRM column in leads.xlsx
owner: "@unassigned"
status: next
priority: high
paths: [demo/crm.py, demo/tests/test_crm.py]  # + hook lines marked T0023 in demo/site.py, demo/reset.py, demo/data.py
---

## Goal
A fictional CRM on its own port where a lead from `leads.xlsx` is saved as a contact. It can be reset and seeded, and every save can be checked through an API.
Done when: it runs with `uv run python -m demo.crm` (or from the `demo.site` launcher), `__reset?seed=1` pre-fills leads 1–2, and `demo/tests/test_crm.py` passes.

## Context
- Spec: `docs/multi-workflow.md` §3.1, §3.6 (workflow B). The ERP is a separate task, T0028, owned by someone else. Agree on the launcher and reset hooks with them.
- Model to copy: `demo/feed.py` (Flow B). No real brands: fictional name and styling.
- **CRM (8791):** `/contacts` and `/contacts/new` with fields Name, Company, Email, Stage, and a Save button. Saving a duplicate email shows a "contact exists" banner (the parked question in the run).
- **Stable testids:** `crm-name, crm-company, crm-email, crm-stage, crm-save, crm-saved, crm-exists`.
- **API:** `GET /api/contacts`, `POST /api/contacts`, `POST /__reset[?seed=1]`. State is kept in memory plus `demo/.crm-state.json`.
- **Data:** add a `CRM` column to `demo/leads.xlsx` (empty except leads 1–2 = "Added"), with one lead missing an email (flagged), and one lead already in the CRM seed (the duplicate).

## Needs from others
- [ ] T0010 @NoFunCode: FYI, hook lines go into `demo/site.py` / `demo/reset.py`, marked `T0023`.
- [ ] T0028: share the launcher/reset hook pattern, so CRM and ERP plug in the same way.

## For others
_(fill in: port, testids, API shapes once built)_

## Log
- 15:00 created from T0022
- 15:20 split: CRM only; the ERP and invoice PDFs moved to T0028 (different owner)
