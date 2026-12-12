---
id: T0030
title: "Forecast: predict the recruiter's next steps, several ahead"
owner: "@nikibecky"
status: doing
priority: high
paths: [brain/forecast.py, brain/cv_check.py, ai/prompts/cv_check.md, tests/test_cv_check.py, brain/forecast_live.py, app/src/renderer/components/ForecastCard.tsx, tests/test_forecast_live.py, ai/prompts/forecast.md, ai/prompts/applicant.md, demo/hr/, tests/test_hr_site.py, evals/forecast.py, tests/test_forecast.py]
---

## Goal
HR story: a recruiter handles applicants on LinkedIn, by email and in the team chat. What comes next depends on what the applicant wrote, so a fixed routine is not enough. Marble reads the message and forecasts the next steps.
Done when: the notch shows the forecast live for an applicant on the mock site, and "Yes, take over" runs it, with an OK before anything others can see.

## Context
- Decided 2026-12-12 by @nikibecky: forecast = the AI predicts multiple steps ahead; workflows should be less predictable; recruiting story with mock emails and chats.
- The model reads and predicts. Code counts support in past cases, cuts weak steps, marks what needs an OK.
- Marble never predicts a rejection: that decision belongs to a person.

## Needs from others

## For others
- `from brain.forecast import load, predict`; `predict(case, done_steps) -> Forecast` (`steps[{action, label, app, detail, needs_ok, seen, of}]`, `cut`, `draft`). Blocking, 4-7 s uncached: call it in a worker thread.
- Data: `demo/hr/company.json` (10 employees, 3 roles, free slots), `past_cases.jsonl` (48), `open_cases.jsonl` (16, `steps` = the held-out answer, never sent to the model). All fictional.
- Try: `uv run python -m brain.forecast A01`, then `--done check_calendar`. Measure: `uv run python -m evals.forecast`.
- **Run it:** `uv run python -m demo.hr.site` (:8793), open it in the demo Chrome, brain and pet as usual. Reset: `curl -X POST http://127.0.0.1:8793/__reset`, the brain notices it within a second while it is watching.
- **Live engine** `brain/forecast_live.py`: `LiveForecast.observe(obs)` maps clicks and pages to steps; opening an inbox reads ahead. It forecasts again when the CV opens, when the human goes another way, or at the end of an unsure forecast. A CV goes to the model only after the recruiter opened it.
- **Anyone can apply:** http://127.0.0.1:8793/apply (public page: invented name, message, pasted CV). It lands on top of Lea's mail and the brain reads it ahead. Use a window other than the demo Chrome, else the sensor records the typing.
- **Applicants answer** what Lea sends after 4 s or more (`demo/hr/applicant.py`, one model call, off with `DEMO_HR_REPLIES=off`). An answer starts a new `turn`: steps done before no longer count, and a text still waiting for an OK is withdrawn. Only applicants answer, not the hiring manager.
- **CV check** `brain/cv_check.py`: `check_cv(case) -> [Finding{need, status: met|missing|unclear, evidence}]`, one per must-have in `company.json` (split at commas). Runs only after the recruiter opened the CV, shown on the forecast card (`checks` in `forecast:state`). Code drops evidence that is not literally in the CV; "met" without evidence becomes "unclear". No score, no verdict. Try: `uv run python -m brain.cv_check A13`.
- **Follow-ups:** `waiting_days` on a case = days since Lea wrote without an answer. With an inbox open and no forecast in progress, `forecast:due {people}` names everyone at 5 days or more (`FOLLOW_UP_DAYS`); `forecast:followup {caseId}` drafts the nudge and stops at the OK. Demo people: Malik (A15, 8 days, mail), Hannah (A14, 6 days, LinkedIn), Petra (A16, 2 days: too early). The days are seed data, they do not count up.
- **Live data:** the brain polls `GET /api/cases` once a second while watching; `open_cases.jsonl` is only the start state and the eval set.
- **Wire:** `forecast:state` / `forecast:clear` to the pet, `forecast:finish`, `forecast:ok {askId}`, `forecast:stop` back.
- **Safety in the brain:** a step others can see needs the OK for exactly that open question, sends the text held by the brain, and is refused if the page already shows it as sent.
- The card asks "Shall I do the next N steps for you?"; only "Yes, take over" starts it. It clicks through Chrome with Playwright selectors, not the CUA agent. The marble reaches every element before it is clicked, filled or chosen (`reach()` in `WorkspaceDriver`).
- **Check before recording:** `demo/hr/e2e.py` (usage in its header), own ports, does not disturb a running demo.

## Log
- 2026-12-12 forecaster, HR data, eval and 8 tests built. Held-out: 43/43 one step ahead, 18/19 three ahead, 11/12 whole cases; code-only baseline 32/43, 13/19, 3/12 (before the CVs were added). Past and test cases were written by the same author, so this shows the mechanism, not real-world accuracy.
- 2026-12-12 workspace site, CVs, live engine, notch card and `demo/hr/e2e.py` built; e2e all passed. With CVs: 105 of 105 shown steps right, 10/13 whole cases from the start (the other 3 stop at the unread CV on purpose); baseline 3/13.
- 2026-12-12 /apply page, applicants who answer, forecast per turn, 11 past cases for email follow-ups. Eval: all 102 shown steps right, 9/13 whole cases from the start. Max (A10, reschedule) flips between 1 and 4 steps because only one past case is like his; it was 1 step in 6 of 6 runs before. Prompts changed, so `.llm-cache` must be rehearsed again.
- 2026-12-12 CV check with evidence and follow-ups for quiet applicants. Eval with 16 cases: all 111 shown steps right, 12/15 whole cases from the start (the other 3 stop at the unread CV on purpose), baseline 3/15; same author for past and test cases as before. e2e all passed. Not built: interview scheduling with the hiring manager, interview kit, onboarding handover.
