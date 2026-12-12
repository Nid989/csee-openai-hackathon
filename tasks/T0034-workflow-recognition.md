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
- **LATEST DEMO FLOW (this is what we run, 2026-12-12 late evening): `demo/start_both_demo.sh`.** One pet and one brain for both stories: ERP x invoices and HR outreach. It resets the ERP (6 PDFs fresh in `~/Desktop/Invoices`) and recruit.demo (4 people "Not contacted"), opens the demo Chrome with TWO windows (ERP, recruit.demo; one tab each, right half), Finder and `applicants.xlsx` in Excel (left half), then starts the pet and the brain with `PET_RECOGNISER=model PET_FORECAST=0 PET_WORKBOOK=applicants.xlsx`. By hand: invoice = open a PDF, "+ Neue Rechnung", fill fields, the pet offers at 95 %; outreach = click into Excel, People, search, profile, Connect, the pet offers at that Connect. Yes starts the CUA agent (`executor/prototype_cua_invoices.py`, `executor/prototype_cua_hr_outreach.py`). After an agent run or X, recognition starts again from zero; the apps stay open. `demo/start_invoice_demo.sh` and `demo/start_hr_demo.sh` still work for one story alone.
- **`PET_FORECAST=0`** (new, `brain/server.py` `ingest()`): the T0030 forecast gets no observations, so the HR outreach is offered once, by the recogniser, and yes starts the CUA agent, not the forecast's scripted clicks. Unset = everything as before.
- **Several Chrome tabs or windows:** over CDP every tab reports itself visible and focused. The watcher takes the tab whose title equals the front window's title (`front_window_title`), and stays on that site while a page loads.
- **Likely workflows:** the list carries the top 3 with their odds (was 2) and opens by itself when the odds change. The outreach (offered only after one round by hand) is offered from 90 %; live it ended at 94.8 % without a typed message.
- **Not proven live yet:** the HR agent typing Status / Last contact / Notes into Excel at the end of its run (stopped by a restart both times); the top-3 list on screen.
- **Run it:** `PET_RECOGNISER=model demo/start_invoice_demo.sh`. The terminal prints the probability of every stored workflow after each action. `PET_DECIDE=0` turns the decision model off. Without `PET_RECOGNISER=model` the brain uses `brain/recipe_live.py` (invoice only, points).
- **Workflows are data:** `recipes/apps/*.json` (an app and its screens) and `recipes/workflows/*.json` (apps with roles source/target, fields, finish, steps). Add a workflow by adding a file; no code change.
- **How it scores:** `brain/workflow_model.py`. Each window switch, filled field and click updates P(workflow). Candidates are listed once a stored workflow is 50 % likely; one offer at 90 %, and only if a field was filled after the source document was seen.
- **Decision model:** `ai/llm.py` `decide()`, asked once per new window only when patterns fail (document with a meaningless file name, unknown form).
- **Agent:** accept starts the takeover of `recipe_live.py` for `invoice_to_erp` only. The other workflows have no agent.
- **HR case:** `demo/start_hr_demo.sh` (recruit.demo, Chrome, four "Not contacted" people seeded into `applicants.xlsx` by `demo/seed_applicants.py`, Excel, pet, brain with `PET_RECOGNISER=model`). Stored HR workflows: `hr_linkedin_outreach` (name from the applicant sheet -> People search -> profile -> Connect; the T0033 example), `hr_invite_interview`, `hr_set_reminder`, `hr_update_status`, and three look-alikes of the outreach (`hr_lookup_person`, `hr_message_from_sheet`, `hr_add_from_sheet`). Because of the look-alikes the outreach stays at 30-40 % during search and profile and is offered only after the first Connect by hand ("You did one by hand. Shall I do the others the same way?").
- **Scripted check, no pet, no Excel, no model:** `uv run python -m demo.check_hr_recogniser` plays four HR tasks on the real site in a headless Chrome and says which workflow was offered. It also fails if the outreach is offered before the first Connect. Port 8793 must be free; it uses its own Chrome port (9444), so the demo Chrome, pet and brain may keep running.
- **Agents:** `AGENTS` in `brain/workflow_watch.py`: accept starts `executor/prototype_cua_invoices.py` for `invoice_to_erp` and `executor/prototype_cua_hr_outreach.py` for `hr_linkedin_outreach` (same CUA graph, SOP `executor/prototype_cua_hr_outreach_sop.md`, written by Codex). **The HR agent has never run**: it was written and wired, the live test was stopped. In code (not only in the prompt) it refuses a click on Connect when the site's log already has a request for that person, and it refuses typing into Excel. Both `prototype_cua_*.py` files are git-ignored (`executor/.gitignore`), so they exist only on this machine until someone adds them with `git add -f`. T0030's `LiveForecast` runs beside the recogniser and makes its own offers; they are not connected.
- **Watcher:** reads Excel's active workbook name (source of the outreach), keeps button clicks across a page reload (sessionStorage), tells two fields with the same label apart. A finish button may sit on a screen without fields (Connect on the profile).
- **Gotchas:** below 90 % the likely workflows show in T0035's maybe list; the offer has "No, something else" (`pet:options` / `pet:picked`, lookup in `brain/workflow_chat.py`). The CRM field labels and the ERP list "Suchen" label are not verified against the pages. `recipes/background.json` holds rates measured from the organizers' recording, numbers only.

- **HR outreach agent, state 2026-12-12 22:35:** one by hand (search, profile, optional message, Connect), the pet offers only after that Connect (`AFTER_ONE_BY_HAND` in `brain/workflow_watch.py`), yes starts `executor/prototype_cua_hr_outreach.py`. It contacts every "Not contacted" person without questions, then types Status, Last contact and Notes into Excel itself (the values come back as a `hint` on each Connect click; "Update Excel" on the site is refused for the agent). Seen live: offer, accept, one request per person. NOT yet seen live: the typing of the three cells for the agent's own people (the first try looped because the values were dropped; fixed, not rerun). A profile shows a greyed "✓ Sent" after a request (`demo/hr/site.py`). `demo/seed_applicants.py` sets the four demo people back to "Not contacted" on every start. A label ending in "(optional)" does not count against a workflow at its finish click (`brain/workflow_model.py`).

## Log
- 2026-12-12: first live run on the mock ERP: recognised, offered, accepted, agent took over.
- 2026-12-12: HR workflows checked on the real recruit.demo with `demo/check_hr_recogniser.py`: all four offered, the invoice flow still offers. Not yet tried with the real pet, real Excel in front and a human.
- 2026-12-12: look-alike HR workflows, outreach agent wired to accept, sheet seeding; reviewed by a subagent, its five important findings fixed except the double offer with T0030's LiveForecast (needs a decision). Agent not run live yet.
- 2026-12-12: HR outreach: SOP without questions, agent writes the sheet itself, optional message box known to the recogniser, offer only after the first Connect, "Sent" button, both CUA prototypes pass their own system prompt. Scripted check 5/5 ok (before the 22:26 merge), brain tests 111 passed.
