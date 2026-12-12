---
id: T0030
title: "Forecast: predict the recruiter's next steps, several ahead"
owner: "@nikibecky"
status: doing
priority: high
paths: [brain/forecast.py, brain/forecast_live.py, app/src/renderer/components/ForecastCard.tsx, tests/test_forecast_live.py, ai/prompts/forecast.md, demo/hr/, evals/forecast.py, tests/test_forecast.py]
---

## Goal
HR story: a recruiter handles applicants on LinkedIn, by email and in the team chat. What comes next depends on what the applicant wrote, so a fixed routine is not enough. Marble reads the message and forecasts the next steps.
Done when: the notch shows the forecast live for an applicant on the mock site, and "Finish this one" runs it, with an OK before anything others can see.

## Context
- Decided 2026-12-12 by @nikibecky: forecast = the AI predicts multiple steps ahead; workflows should be less predictable; recruiting story with mock emails and chats.
- The model reads and predicts. Code counts support in past cases, cuts weak steps, marks what needs an OK.
- Marble never predicts a rejection: that decision belongs to a person.

## Needs from others

## For others
- `from brain.forecast import load, predict`; `predict(case, done_steps) -> Forecast` (`steps[{action, label, app, detail, needs_ok, seen, of}]`, `cut`, `draft`). Blocking, 4-7 s uncached: call it in a worker thread.
- Data: `demo/hr/company.json` (10 employees, 3 roles, free slots), `past_cases.jsonl` (27), `open_cases.jsonl` (12, `steps` = the held-out answer, never sent to the model). All fictional.
- Try: `uv run python -m brain.forecast A01`, then `--done check_calendar`. Measure: `uv run python -m evals.forecast`.
- **Run it:** `uv run python -m demo.hr.site` (:8793), open it in the demo Chrome, brain and pet as usual. Reset: `curl -X POST http://127.0.0.1:8793/__reset`, then restart the brain (it remembers the steps done per applicant).
- **Live engine** `brain/forecast_live.py`: `LiveForecast.observe(obs)` maps clicks and pages to steps; opening an inbox reads ahead. It forecasts again when the CV opens, when the human goes another way, or at the end of an unsure forecast. A CV goes to the model only after the recruiter opened it.
- **Wire:** `forecast:state` / `forecast:clear` to the pet, `forecast:finish`, `forecast:ok {askId}`, `forecast:stop` back.
- **Safety in the brain:** a step others can see needs the OK for exactly that open question, sends the text held by the brain, and is refused if the page already shows it as sent.
- "Finish this one" clicks through Chrome with Playwright selectors, not the CUA agent.
- **Check before recording:** `demo/hr/e2e.py` (usage in its header), own ports, does not disturb a running demo.

## Log
- 2026-12-12 forecaster, HR data, eval and 8 tests built. Held-out: 43/43 one step ahead, 18/19 three ahead, 11/12 whole cases; code-only baseline 32/43, 13/19, 3/12 (before the CVs were added). Past and test cases were written by the same author, so this shows the mechanism, not real-world accuracy.
- 2026-12-12 workspace site, CVs, live engine, notch card and `demo/hr/e2e.py` built; e2e all passed. With CVs: 105 of 105 shown steps right, 10/13 whole cases from the start (the other 3 stop at the unread CV on purpose); baseline 3/13.
