---
id: T0033
title: "Marble finds a repeated workflow by itself and offers help when it starts again"
owner: "@nikibecky"
status: doing
priority: high
paths: [docs/workflow-pattern-recognition.md, brain/routines.py]
---

## Goal
After one round of any steps for a person, the pet recognises when the recruiter starts the same steps for the next one and offers to take over. It also offers to fill in what is missing in Excel. No workflow is predefined.

## Context
- Spec: `docs/workflow-pattern-recognition.md`. Pages and sheet are the existing ones of T0030, unchanged.
- Out of scope (@nikibecky): starting the workflow. A yes on the card uses what T0030 already does.

## Needs from others

## For others
- `brain/routines.py`: `Routines.begin(step)`, `.add(step)`, `.match() -> Round | None`. Fed by `LiveForecast.watch` (`brain/forecast_live.py`).
- Offer: `forecast:due` with `pattern.like` (done before) and `pattern.now` (next one). `pattern.action` is empty if Marble knows the steps but cannot do them; then the card has no Yes.
- For whom: same channel and same status as the first person had before. `/api/cases` has `status` for that.
- Excel: each entry in `excel.pending` has `fields` {column: value}: Status, Last contact and "Follow up on <day> if no reply" behind the Notes. Asked once the recruiter has gone on to the next person, or after 60 s without activity (`PET_EXCEL_IDLE_S`): 8 s after the contact was too early in the live test.
- While `applicants.xlsx` is the active workbook the general miner gets nothing, so there are not two offers.
- For the HR demo start the brain with `PET_WORKBOOK=applicants.xlsx`; else it switches to the sheet up to 3 s after Excel comes to the front and can miss a quick first copy.

## Log
- 2026-12-12 created; definition file and matcher with tests. No database (decision @nikibecky).
- 2026-12-12 connected to sensor, pet and Excel sync; `demo/hr/e2e.py` section 9 covers it and all passed (the copy in Excel is injected there). Not yet checked with real Excel.
- 2026-12-12 (decision @nikibecky) the given workflow was only an example: removed `workflows.json` and its matcher, rounds are learned now. e2e all passed.
