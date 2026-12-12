---
id: T0030
title: "Forecast: predict the recruiter's next steps, several ahead"
owner: "@nikibecky"
status: doing
priority: high
paths: [brain/forecast.py, brain/cv_check.py, ai/prompts/cv_check.md, tests/test_cv_check.py, brain/forecast_live.py, app/src/renderer/components/ForecastCard.tsx, tests/test_forecast_live.py, ai/prompts/forecast.md, ai/prompts/applicant.md, demo/hr/, tests/test_hr_site.py, tests/test_hr_sheet.py, brain/first_contact.py, ai/prompts/first_contact.md, evals/forecast.py, tests/test_forecast.py]
---

## Goal
HR story: a recruiter handles applicants on LinkedIn and by email. What comes next depends on what the applicant wrote, so a fixed routine is not enough. Marble reads the message and forecasts the next steps.
Done when: the notch shows the forecast live for an applicant on the mock site, and "Yes, go ahead" runs it, after one OK for the texts on the card.

## Context
- Decided 2026-12-12 by @nikibecky: forecast = the AI predicts multiple steps ahead; workflows should be less predictable; recruiting story with mock emails and chats.
- The model reads and predicts. Code counts support in past cases, cuts weak steps, marks what needs an OK.
- Marble never predicts a rejection: that decision belongs to a person.

## Needs from others
- [ ] T0017 @Duysburg: please confirm the new story, one person for both demos: Lea Brandt, Office Manager at ACME, does recruiting and invoices ("Who we follow" in docs/demo-video-storyline.md). New on main: HR site in the ACME look, booked calendar slots, no Team chat. Everyone: pull, restart HR site and brain, rebuild the app
- [ ] T0028 @nidhirbhavsar: please change the ERP badge from Klaus Weber to "Lea Brandt, Office Manager", and agree on one language (HR site is English, ERP is German)

## For others
- `from brain.forecast import load, predict`; `predict(case, done_steps) -> Forecast` (`steps[{action, label, app, detail, needs_ok, seen, of}]`, `cut`, `draft`). Blocking, 4-7 s uncached: call it in a worker thread.
- Data: `demo/hr/company.json` (10 employees, 3 roles, free slots), `past_cases.jsonl` (48), `open_cases.jsonl` (15, `steps` = the held-out answer, never sent to the model). All fictional.
- Try: `uv run python -m brain.forecast A01`, then `--done check_calendar`. Measure: `uv run python -m evals.forecast`.
- **Run it:** `uv run python -m demo.hr.site` (:8793), open it in the demo Chrome, brain and pet as usual. Reset: `curl -X POST http://127.0.0.1:8793/__reset`, the brain notices it within a second while it is watching.
- **Applicant sheet = real Excel** `demo/hr/sheet.py`: the site creates `demo/applicants.xlsx` (gitignored) and keeps it in step both ways, about once a second, open in Excel or not. Start the site first, then open the file. The site wins if both changed; a site restart keeps the sheet, `/__reset` sets it back. Columns may be moved and rows sorted; a line break inside a cell pauses the sync (the Applicants page says so). Off: `DEMO_HR_SHEET=off`. Tests and e2e never touch it.
- **New people from Excel:** a row with a name and an open role but no ID becomes an applicant (`E01`...), "Not contacted". Marble offers after one round when the next one starts with the same steps (T0033), or else once the recruiter contacted 2 of them the same way (`REPEATS`); it offers the rest with the steps it saw (`forecast:due` with `pattern`). Yes = `forecast:contact {caseIds}`: connection requests go to exactly the people on the card; messages are drafted (`brain/first_contact.py`) and shown word for word first. "Not now" = `forecast:dismiss`, quiet until she does it by hand again. After one yes, later rows are offered right away.
- **Excel is never written without an OK:** a change waits in `excel.pending` (`GET /api/cases`), the notch asks once per change, or use "Update Excel" on the Applicants page (`POST /api/excel`). A yes to the routine switches on automatic updates ("Ask me first" on that page switches them off); an approved plan with the sheet step covers its applicant. Reset and the first fill of a new file are written without asking.
- **Live engine** `brain/forecast_live.py`: `LiveForecast.observe(obs)` maps clicks and pages to steps; opening an inbox reads ahead. It forecasts again when the CV opens, when the human goes another way, or at the end of an unsure forecast. A CV goes to the model only after the recruiter opened it.
- **Anyone can apply:** http://127.0.0.1:8793/apply (public page: invented name, message, pasted CV). It lands on top of Lea's mail and the brain reads it ahead. Use a window other than the demo Chrome, else the sensor records the typing.
- **Applicants answer** what Lea sends after 4 s or more (`demo/hr/applicant.py`, one model call, off with `DEMO_HR_REPLIES=off`). An answer starts a new `turn`: steps done before no longer count, and a text still waiting for an OK is withdrawn.
- **CV check** `brain/cv_check.py`: `check_cv(case) -> [Finding{need, status: met|missing|unclear, evidence}]`, one per must-have in `company.json` (split at commas). Runs only after the recruiter opened the CV, shown on the forecast card (`checks` in `forecast:state`). Code drops evidence that is not literally in the CV; "met" without evidence becomes "unclear". No score, no verdict. Try: `uv run python -m brain.cv_check A13`.
- **Follow-ups:** `waiting_days` on a case = days since Lea wrote without an answer. With an inbox open and no forecast in progress, `forecast:due {people}` names everyone at 5 days or more (`FOLLOW_UP_DAYS`); `forecast:followup {caseId}` drafts the nudge and stops at the OK. Demo people: Malik (A15, 8 days, mail), Hannah (A14, 6 days, LinkedIn), Petra (A16, 2 days: too early). The days are seed data, they do not count up.
- **Live data:** the brain polls `GET /api/cases` once a second while watching; `open_cases.jsonl` is only the start state and the eval set.
- **Wire:** `forecast:state` / `forecast:clear` to the pet, `forecast:finish`, `forecast:ok {askId}`, `forecast:stop` back.
- **Voice:** `opening` (model: the news in one spoken sentence) and `offer` (code: what Marble offers, from the steps really left) in `forecast:state`. Keep `opening` the last field of `RawForecast`: written first, it made the choice of similar cases worse. A tracker step's `detail` is the status text itself.
- **Movement:** `WorkspaceDriver` works in the visible recruiting tab, skips clicks it does not need (reloads instead, so "already sent" is checked on a fresh page), types, and varies its pace. The typed text is compared with the approved one before sending.
- **One approval (safety in the brain):** the card shows every text the steps will send (`sends`, `planId`). `forecast:finish {planId, scope}` approves exactly those texts; a text that was not on the card asks once (`ask.items`, everything left). `scope: "conversation"` also covers later answers and invites to this one applicant (max 5 rounds), never a connection request; it ends on Stop, on an error, or when another applicant is opened. Every text is shown for `PET_PREVIEW_S` (1.5 s) before it goes out, Stop works until the click on Send, and nothing the page shows as sent is sent again.
- **Learning:** a case the recruiter did differently than forecast becomes a past case (`L01`...) once they leave it, in memory only, gone on a site reset or brain restart. The next similar case follows it ("like you did for Mia?").
- "Yes, go ahead" clicks through Chrome with Playwright selectors, not the CUA agent.
- **Check before recording:** `demo/hr/e2e.py` (usage in its header), own ports, does not disturb a running demo.

## Log
- 2026-12-12 forecaster, HR data, eval and 8 tests built. Held-out: 43/43 one step ahead, 18/19 three ahead, 11/12 whole cases; code-only baseline 32/43, 13/19, 3/12 (before the CVs were added). Past and test cases were written by the same author, so this shows the mechanism, not real-world accuracy.
- 2026-12-12 workspace site, CVs, live engine, notch card and `demo/hr/e2e.py` built; e2e all passed. With CVs: 105 of 105 shown steps right, 10/13 whole cases from the start (the other 3 stop at the unread CV on purpose); baseline 3/13.
- 2026-12-12 /apply page, applicants who answer, forecast per turn, 11 past cases for email follow-ups. Eval: all 102 shown steps right, 9/13 whole cases from the start. Max (A10, reschedule) flips between 1 and 4 steps because only one past case is like his; it was 1 step in 6 of 6 runs before. Prompts changed, so `.llm-cache` must be rehearsed again.
- 2026-12-12 CV check with evidence and follow-ups for quiet applicants. Eval with 16 cases: all 111 shown steps right, 12/15 whole cases from the start (the other 3 stop at the unread CV on purpose), baseline 3/15; same author for past and test cases as before. e2e all passed. Not built: interview scheduling with the hiring manager, interview kit, onboarding handover.
- 2026-12-12 natural voice and calmer movement; a step already sent is skipped, not called failed. e2e all passed. Eval (uncached, twice): all 106 shown steps right, 11/15 whole cases from the start (3 stop at the unread CV on purpose). Emre (A11) often gets no forecast now, so do not demo him.
- 2026-12-12 (decision @nikibecky) one approval per plan or per conversation instead of one per message, short preview with Stop, learning from one example. e2e extended (stop in the preview, whole conversation, learning) and all passed.
- 2026-12-12 the applicant sheet is a real Excel file, synced both ways; checked against real Excel (site to Excel, Excel to site, reset) and 9 offline tests.
- 2026-12-12 people typed into Excel are contacted after one OK and their rows follow; e2e extended (section 9), all passed with the real model.
- 2026-12-12 (decision @nikibecky) Marble asks before it writes to Excel and offers to automate only after two repeats. e2e section 9 replays it (search, profile, connect), all passed.
- 2026-12-12 (decision @nikibecky) Team chat removed, and with it the step "Ask the hiring manager" and the applicant Theo (A08), who only existed there. An invite books its calendar slot. e2e all passed; forecast eval not repeated.
- 2026-12-12 Marble offers and books only free slots: `/api/cases` gives each case `busy` (slots others have), the forecast leaves them out, the site refuses a second booking. If the picked slot is gone, it offers the others. Company removed from the sheet and next to the names (`current_company` stays in the data for the model). Tried with the real model on 7 clash situations, twice each; e2e all passed.
