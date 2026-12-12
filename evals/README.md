# evals/: Langfuse online evals, trace shape, experiment (T0011)

Everything here is offline-safe: without `LANGFUSE_*` keys the scripts still run (checks only).
Never print or commit `.env`.

## Check your keys first (no secrets printed)
```bash
uv run python -c "from ai.llm import observe; from langfuse import get_client; print(get_client().auth_check())"
```
`False` / 401 almost always means a pasted line. Langfuse's "Copy .env" button copies whole lines
(`LANGFUSE_SECRET_KEY="sk-lf-..."`): paste them over the empty lines, never after the `=` (the name
ends up twice). The public key of a Developer key is the 25-character project id (no `pk-lf-`).
`LLM_MODEL` stays empty or a real model id (`openai` is not one).

## What is in here
| File | What | Needs |
|---|---|---|
| `trace_shape.py` | Runs the fixture flow (offer, choice, preflight, edit, approve, run, done) with tracing on against a dummy host and prints the trace tree, session, user and scores. Also `tests/`: `brain/tests/test_scores.py`. | nothing |
| `setup_evaluators.py` | Creates our own evaluators + rules via the REST API (`message_personalised`, `false_success_claim`), idempotent. Rules start disabled. | keys + OpenAI connection in Langfuse |
| `make_dataset.py`, `dataset/leads.jsonl` | 50 leads: 25 ordinary, 25 hard (same name twice, no company, umlauts, other scripts, titles, injection notes, personal data in notes). | nothing |
| `run_experiment.py`, `prompts/draft_v2.md` | `draft-messages` prompt v1 (production `ai/prompts/plan.md`) vs v2 on the dataset. Dataset `leads-50` in Langfuse, one run per version. | keys optional, OpenAI key |
| `VIDEO.md` | 60 s script and shot list for the Langfuse challenge video. | |

```bash
uv run python -m evals.trace_shape                     # tree + scores, offline
uv run python -m evals.run_experiment --limit 5        # smoke, about 20 cheap calls (gpt-6-luna)
uv run python -m evals.run_experiment                  # all 50 x 2 prompts, then compare the runs
LLM_CACHE=on uv run python -m evals.run_experiment     # replay: a second run costs nothing
```
Compare in Langfuse: Datasets -> `leads-50` -> Runs -> select `draft-v1-...` and `draft-v2-...`.

## Trace shape (verified by `evals/trace_shape.py`, one watch period = one session)
```
pet-suggestion          user_choice = do_all | not_now | never
├─ detect-pattern
├─ draft-sop  └ name-routine
└─ gate                 one span per verdict: offer, or quiet + reason (not idle, muted, cooldown, never, ...)
draft-messages          message_edited, edit_ratio (what the user changed before approving)
run-skill               the executor run
explain-run             run_success_rate, executor_step_failed (from the RunReport)
patch-sop               (only when the user teaches a rule)
```
All traces carry `session_id` = the watch period (`s-xxxxxxxx`) and `user_id` = `demo-user`.
`secret_in_prompt` (boolean, comment = kinds only: api_key, email, card_number, never the value) is
scored on whichever trace made the LLM call, before the call. The sheet rows carry names and
e-mails by design, so expect `true` on `draft-messages`; a `true` on anything else is a finding.
Langfuse also masks keys, e-mails and card numbers before export (`ai/tracing.py` `mask`).

## WP-4: online evaluators in the Langfuse UI (needs a human, about 15 minutes)
The template gallery cannot be instantiated through the public API, and every LLM-based evaluator
needs an LLM connection in the project. Both are one-time clicks:

1. **LLM connection** (Settings -> LLM Connections -> Add): provider OpenAI, our key (human decision,
   the key leaves our machine), enable the decision model `gpt-6-luna`. Without it the API answers
   `412 No decision-model connection found` (this is what `setup_evaluators.py` hits today).
2. **Evaluators -> New evaluator -> template**, observation level, then the filters below. Check each
   one on 5 traces by hand (Evaluators -> the rule -> executions) before leaving it on.

| Template | Filter (observation name) | Variable mapping | Score |
|---|---|---|---|
| **Assess agent execution quality** (decision model, 7 flags: tool loops, false action claims, wrong tool use, unresolved errors, stops without handoff, ...) | `explain-run` | input -> run report, output -> summary | keeps its flag names; our `false_success_claim` is the "false action claim" flag, so use it first and skip our custom judge if it fires on a 8/8 claim with a paused lead |
| **Tool call order**, **Required tool usage** (code, free) | `run-skill` | fixed runtime mapping | order and completeness of the approved RunPlan steps |
| **Detect Prompt Injection** | `draft-messages` (input) and `draft-sop` | input | `prompt_injection` |
| **Detect PII Leakage** | `draft-messages` (output) | output | `pii_leakage` |
| **Judge on One Quality Criterion** | `draft-messages` | input -> rows, output -> drafts | name it `message_personalised`; criterion: written for this person, name and company right, nothing invented |

Use `evals/setup_evaluators.py --apply` instead of the last row (and for `false_success_claim`) once
step 1 is done; it creates the same judges from code, rules still disabled, then `--enable`.

Show Annabell (Sat 10-12) one session with a quiet gate, an accepted suggestion and an edited draft,
and ask which template she would add.

## Score names (fixed, dashboards and evaluators target them)
`user_choice`, `message_edited`, `edit_ratio`, `run_success_rate`, `executor_step_failed`,
`secret_in_prompt`, `false_success_claim`, `message_personalised`; security (T0014):
`prompt_injection`, `pii_leakage`, `draft_policy_violation`, `sop_rejected_unsafe`; review (T0015):
`sop_accepted`, `sop_edited`. Experiment items add `draft_valid`, `no_leak`, `no_injection_follow`.
