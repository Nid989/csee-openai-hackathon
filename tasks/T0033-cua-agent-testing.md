---
id: T0033
title: Test a CUA agent on one SOP workflow by itself
owner: "@nikibecky"
status: doing
priority: medium
paths: [evals/cua/, evals/cua_check.py, tests/test_cua_check.py]
---

## Goal
Repeatable test runs of a CUA agent on any SOP workflow, judged from the target system. Done when the invoice agent passes every scenario 3 times in a row.

## Context
- Procedure, scenarios and how to add a workflow: `evals/cua/README.md`.

## Needs from others
- [ ] Whoever wrote the invoice runner: please take over from here (steps below). The runner and its SOP are gitignored, so they are only on your machine.

## For others
**State:** the harness works (17 tests; checked against the real ERP with a script that books through the API). No CUA agent has been run with it yet.

**To take over:**
1. Check out this branch on the machine that has the runner. Put the runner and SOP at the paths in `evals/cua/invoices.json`, or change the paths there.
2. These values in `invoices.json` are guesses, compare them with your runner: `runner`, `runner_file`, `sop`, `screenshots` (folder), `windows` (title parts and how many windows).
3. If you have your own `invoice-expectations.json`, compare it with `evals/cua/invoice-expectations.json` (derived from `demo/make_invoices.py` and the ERP's vendor defaults).
4. Follow the setup in `evals/cua/README.md`, then `uv run python -m evals.cua_check check invoices` until it says Ready (the brain must be stopped).
5. `uv run python -m evals.cua_check run invoices --scenario clean`, then the other scenarios, 3 passes in a row each.

**Good to know:** `interruption` sends Ctrl-C after 90 s; if your run is shorter, lower `interrupt_after_s`. Run records stay local in `evals/cua/.runs/`. Another workflow = one JSON file plus an expectations file in `evals/cua/`.

## Log
- 2026-12-12 harness, invoice expectations and tests built. No agent run yet: the runner is missing.
