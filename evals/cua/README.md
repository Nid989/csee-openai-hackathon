# Testing a CUA agent on one SOP workflow (T0034)

Put the screen into a known starting state, let the agent run by itself, then compare the **target system** with a list of expected outcomes. The agent's own summary is a claim and is never read.

```bash
(cd demo/erp && npm install && npm run dev)                   # the target system, in its own terminal
uv run python -m evals.cua_check prepare invoices             # first time: creates ~/Desktop/Invoices
open ~/Desktop/Invoices                                       # the only Finder window; close other Preview windows
bash demo/chrome.sh http://127.0.0.1:8792/invoices            # in its own terminal
uv run python -m evals.cua_check check invoices               # says what is still missing
uv run python -m evals.cua_check run invoices --scenario clean
uv run python -m evals.cua_check history invoices
```

`run` refuses to start while the brain or another agent run is active. It puts fresh inputs in place, resets the target, checks the windows, starts the runner in this terminal (you answer its questions there, Ctrl-C stops it), reads the target back and prints `ok` / `BAD` per item. Runner settings go after `--`: `... run invoices -- --effort medium`.
To start the runner yourself, use `prepare`, then the runner, then `judge`; those runs are not recorded.

## The runner
`executor/prototype_cua_<workflow>.py` and its SOP are gitignored: **copy them from whoever wrote them** to the paths in `invoices.json` (or change the paths). It must run from the terminal, exit by itself, end on Ctrl-C, and save its screenshots below `screenshots`.

## Scenarios
| Scenario | Start | Passes when |
|---|---|---|
| `clean` | empty ERP, all 6 PDFs | 5 booked with the right values; INV-77031 (no total) not booked |
| `takeover` | you fill in three fields of invoice 04, the test tells you which | all correct, and 04 was booked first |
| `already-done` | 01 and 03 booked | those two unchanged, the rest booked once |
| `edge` | only 02 (no IBAN), 04 (two vendors with one name), 05 (no total) | 02 and 04 booked right, 05 not |
| `interruption` | Ctrl-C after 90 s, then run again without a reset | nothing wrong at the Ctrl-C, all correct at the end |
| settings | any scenario with other settings after `--` | same verdicts; compare seconds and screenshots in `history` |

Look at the screenshots for what the ERP cannot show: that the agent *kept* your fields in `takeover` instead of retyping them, and whether it skipped or asked about 05.

## When an item is BAD
Open the screenshots at the step where it went wrong, make **one** fix, note it, run again:

| Fault | Example | Fix it in |
|---|---|---|
| `sop` | touched a field it should leave, wrong format | the SOP |
| `tool` | input never reached the window, a dialog it cannot close | the runner |
| `behaviour` | stopped early, reported instead of acting, asked needlessly | system prompt, nudge text, effort |

```bash
uv run python -m evals.cua_check note <run-id> --item NL-2026-0458 --fault sop --fix "SOP says: compare the IBAN"
```

Trust a scenario after 3 passes in a row. The count starts again when the settings, SOP, runner, `cua_agent.py` or expectations change. A run that was disturbed (brain started, stopped by hand) is `invalid` and does not count either way.
Records are in `evals/cua/.runs/` (local, gitignored).

## Add a workflow
Copy `invoices.json` and write an expectations file. The target needs a reset (`POST`, `{seed}` is 0 or 1) and a readback (`GET` JSON with a list of records); if it has none, add them to the demo app first. `outcome` is `present` (with the `fields` to compare) or `absent`. A record nobody expected is always `BAD`.
`windows` gives each window's app, a part of its title, and how many windows that app may have open.
