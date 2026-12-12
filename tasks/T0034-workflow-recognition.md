---
id: T0034
title: "Recognise a stored workflow while the person works and offer to finish it"
owner: "@nidhirbhavsar"
status: doing
priority: high
paths: [brain/recipe_live.py, brain/workflow_model.py, brain/workflow_watch.py, recipes/, demo/start_invoice_demo.sh, executor/prototype_cua_invoices_sop.md, executor/prototype_scripted_invoices.py, docs/research/]
---

## Goal
The pet recognises which stored workflow the person has started (invoice PDF into the mock ERP), offers to finish it, and on accept the CUA agent takes over.

## Context
- Recipe mode: workflows are stored, nothing is learned live. Code comments that say "T0032: recipe mode" belong to this task (T0032 was taken by the judge handoff).
- Design notes and the simulation: branch `t0032-recipe-recording`, `docs/handoff/2026-12-12-workflow-recognition-handoff.md`.

## Needs from others

## For others
- **Run it:** `PET_RECOGNISER=model demo/start_invoice_demo.sh`. The terminal prints the probability of every stored workflow after each action. `PET_DECIDE=0` turns the decision model off. Without `PET_RECOGNISER=model` the brain uses `brain/recipe_live.py` (invoice only, points).
- **Workflows are data:** `recipes/apps/*.json` (an app and its screens) and `recipes/workflows/*.json` (apps with roles source/target, fields, finish, steps). Add a workflow by adding a file; no code change.
- **How it scores:** `brain/workflow_model.py`. Each window switch, filled field and click updates P(workflow). Candidates are listed once a stored workflow is 50 % likely; one offer at 90 %, and only if a field was filled after the source document was seen.
- **Decision model:** `ai/llm.py` `decide()`, asked once per new window only when patterns fail (document with a meaningless file name, unknown form).
- **Agent:** accept starts the takeover of `recipe_live.py` for `invoice_to_erp` only. The other workflows have no agent.
- **Gotchas:** the pet has no view for several candidates (terminal only). The CRM field labels and the ERP list "Suchen" label are not verified against the pages. `recipes/background.json` holds rates measured from the organizers' recording, numbers only.

## Log
- 2026-12-12: first live run on the mock ERP: recognised, offered, accepted, agent took over.
