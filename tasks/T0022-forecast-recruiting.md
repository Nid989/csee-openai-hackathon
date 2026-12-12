---
id: T0022
title: "Forecast: predict the recruiter's next steps, several ahead"
owner: "@nikibecky"
status: doing
priority: high
paths: [brain/forecast.py, ai/prompts/forecast.md, demo/hr/, evals/forecast.py, tests/test_forecast.py]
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
- Not built yet: incoming messages on the mock site, forecast card in the notch, execution from the current step.

## Log
- 2026-12-12 forecaster, HR data, eval and 8 tests built. Held-out: 43/43 one step ahead, 18/19 three ahead, 11/12 whole cases; code-only baseline 32/43, 13/19, 3/12. Past and test cases were written by the same author, so this shows the mechanism, not real-world accuracy.
