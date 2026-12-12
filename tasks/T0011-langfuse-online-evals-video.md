---
id: T0011
title: Langfuse challenge: online evals on the pet and the 1-minute video
owner: "@unassigned"
status: next
priority: high
paths: [evals/, docs/langfuse-learnings.md, "docs/Langfuse at the CSEE × OpenAI hackathon.pdf"]
---

## Goal
Every pet suggestion is one Langfuse trace in a session, with cheap code scores and two LLM-judge scores. We find one real failure through a score, fix it, show the score go up, and record it as the 1-minute video (Langfuse challenge deliverable).

## Context
- Learnings, judge's getting-started steps, Docs MCP setup: `docs/langfuse-learnings.md`. Slides: `docs/Langfuse at the CSEE × OpenAI hackathon.pdf`.
- Judged on (1) fit to our problem, (2) real improvement of the app or UX. Judge focus: agent failures (false success claims, wrong tool use, loops).
- Annabell (conversation 2026-12-11): her evaluator templates are the result of failure patterns across Langfuse customers; prompt injection is a post-review finding in Langfuse, prevention happens before execution (ClickHouse security team). Her slide tip 4 "catch conversation signals on prod traces" and tip 5 "turn production failures into datasets" are WP-3 and WP-5.
- Core idea from Annabell's example trace: an output judge said 0.95, but the user's next reaction showed the answer was wrong. **For the pet, the user's choice (Do all / Next one / Edit / Not now) is that reaction.** It costs nothing and it is the best failure signal we have.
- Base: T0006 (tracing in `ai/llm.py`, skill in `.claude/skills/langfuse/`). Brain steps come from T0008: `detect-pattern`, `draft-messages`, `explain-run`.
- Annabell on site Sat ~10:00–12:00: bring WP-4 to her.

## Work packages
Times are Munich, Sat 12.12. Each WP has a check. Do them in order; WP-5 is optional.

- [x] **WP-1 First trace (Fri, before M0 23:30).** Keys of project `app` in `.env`. `uv run smoke.py` → generation with model, tokens, cost in Langfuse. Add the Docs MCP (`claude mcp add --transport http langfuse-docs https://langfuse.com/api/mcp --scope user`) and the project MCP for your agent.
  *Check:* one trace visible; agent answers "how do I create a score?" via `searchLangfuseDocs`.
  *Status 23:00:* done. Smoke test → trace in project `app` (generation `ask`, 16 tokens, $0.000036, env `development`). Docs MCP works (4 tools). Still yours, optional: the project MCP, local scope only (keys land in `~/.claude.json`, never in the repo):
  ```bash
  set -a && source .env && set +a && claude mcp add --transport http langfuse https://cloud.langfuse.com/api/public/mcp --scope local --header "Authorization: Basic $(printf '%s:%s' "$LANGFUSE_PUBLIC_KEY" "$LANGFUSE_SECRET_KEY" | base64)"
  ```
- [x] **WP-2 Trace shape (with M0/M1, until Sat 10:00).** T0006 adds two helpers in `ai/llm.py`: set `session_id` / `user_id` for a request, and `score(name, value, trace_id)`. T0008 wraps one decision as one trace, names from PLAN_Gerrit.md v3 §14: root `pet-suggestion` → `segment-tasks`, `label-steps`, `detect-pattern`, `gate` (quiet decisions traced too, with the reason); `draft-messages` and `explain-run` are own traces in the same session. `session_id` = capture `sessionId` (one watch period), `user_id` = `demo-user`.
  *Status 23:20:* T0006 half done (helpers live-tested). Open: T0008 wraps the brain requests (unassigned).
  *Check:* a fixture run (`demo/fixtures/two-leads.jsonl`) gives one session with suggestion + explain traces, stable names.
  *Status 12.12:* done and tested offline: `uv run python -m evals.trace_shape` (test: `brain/tests/test_scores.py`). Root `pet-suggestion` (children `detect-pattern`, `draft-sop`, `gate`), own traces `draft-messages`, `run-skill`, `explain-run`, `patch-sop`, same session, user `demo-user`.
- [x] **WP-3 Code scores (Sat until 12:00).** No LLM, zero cost:
  - `user_choice` (categorical, the values of `pet:choice`; PLAN_Reconciled_V2 / T0009 now: `accept` / `not_now` / `never`) on the suggestion trace. Pet → WebSocket `pet:choice {traceId, choice, editedTemplate?}` → T0008 feedback handler → `score()` (v3 §5, §14).
  - `message_edited` (boolean) when the user changes the first draft before approving; plus the edit distance as numeric `edit_ratio`.
  - `run_success_rate` (numeric, sent / planned rows) and `executor_step_failed` (boolean) on the explain trace, from the `RunReport`.
  - `secret_in_prompt` (boolean): regex for keys, emails, card-like numbers on the prompt text before the call.
  *Check:* clicking each pet button shows the score on the right trace.
  *Status 12.12:* done. Placement: `user_choice` (`do_all|not_now|never`, as T0008 sends it) on `pet-suggestion`; `message_edited` + `edit_ratio` (mean change over the edited drafts) on `draft-messages`; `run_success_rate` (verified / planned rows, handed-back rows count as planned) + `executor_step_failed` on `explain-run`; `secret_in_prompt` before every `ask`/`ask_json`/`decide` (`ai/tracing.py check_prompt`, kinds only). Not yet clicked live with the real pet.
- [ ] **WP-4 Online evaluators from Langfuse templates (Sat 10:00–14:00, with Annabell).** Her templates are distilled from failure patterns across Langfuse customers, so we use them first and write our own judge only for gaps. Hand the agent her prompt: "Install the Langfuse Agent Skill from github.com/langfuse/skills and use it to set up online evaluation for this application with Langfuse." Judge model `gpt-6-luna` where the template lets us choose.
  - **Assess agent execution quality** (decision model, 7 flags incl. tool loops, false action claims, wrong tool use, stops without handoff) on the run trace (`explain-run` with the RunReport). Covers our `false_success_claim`; keep the custom judge only if the template misses it.
  - **Tool call order** + **Required tool usage** (code, free) on the executor run: steps of the approved RunPlan, in order, none missing.
  - **Detect Prompt Injection** on the inputs of `label-steps` / `draft-messages`, **Detect PII Leakage** on the output of `draft-messages` (T0014, post review).
  - **Judge on One Quality Criterion** for `message_personalised` on `draft-messages`.
  *Status 12.12:* **blocked on one human step:** the Langfuse project has no LLM connection (HTTP 412 on every LLM-based evaluator), and the template gallery is UI only. Exact steps and filters: `evals/README.md`. `uv run python -m evals.setup_evaluators --apply` creates our two judges (`message_personalised`, `false_success_claim`) once the connection exists. Keys check out (auth OK) once the doubled names in `.env` are removed.
  *Check:* each evaluator scores new traces within a minute; 5 traces per evaluator checked by hand agree. Show Annabell one session Sat 10–12 and ask which template she would add.
- [x] **WP-5 50 cases (optional, Sat afternoon).** Dataset of 50 leads incl. hard ones (same name twice, no profile, umlauts, empty note) in `evals/`. Run `draft-messages` as an experiment, compare two prompt versions by `message_personalised`, plus security scores from T0014 (`prompt_injection`, `pii_leakage`, `draft_policy_violation`, `sop_rejected_unsafe`) and review scores from T0015 (`sop_accepted`, `sop_edited`).
  *Check:* experiment comparison view shows both runs.
  *Status 12.12:* done. `evals/dataset/leads.jsonl` (50 leads, 25 hard), `evals/run_experiment.py` (v1 production prompt vs `evals/prompts/draft_v2.md`, dataset `leads-50`, `gpt-6-luna`, code checks + `message_personalised` judge). 5-lead smoke ran live and created both runs in Langfuse (v1 0.54, v2 0.50, so v2 is not better yet). Full 50 x 2 run not done (cost).
  Security scores from T0014 and review scores from T0015 are not in the experiment yet.
- [ ] **WP-6 Failure → fix → video (Sat 18:00–20:00, feature freeze).** Pick a session where the judge or `user_choice` shows a failure (e.g. `edit_message` after a generic draft, or a summary that claims 8/8 when one lead paused). Fix the prompt. Re-run the fixture. Record 60 s:
  1. 0–10 s: pet suggestion on stage, "every suggestion is a trace".
  2. 10–25 s: session view, the failing trace, scores panel (`user_choice = edit_message`, `message_personalised = 0.3`).
  3. 25–40 s: open the `draft-messages` span, show the cause in the input/output, cost per step.
  4. 40–55 s: new prompt version, same fixture, score now high; cost of the run.
  5. 55–60 s: "Users' reactions are our eval set."
  *Check:* video ≤ 60 s, file in the submission, link in `DEMO.md` (ask T0005).
  *Status 12.12:* script and shot list ready in `evals/VIDEO.md` (prep checklist, timing, what to say). Recording and the real failure pick are human work.

## Needs from others
- [x] T0008 @unassigned: trace names and sessions as in WP-2; `traceId` in `pet:suggest`; forward `pet:shown` / `pet:choice` to the feedback handler that calls `score()` (v3 §14). By Sat 12:00.
- [ ] T0009 @unassigned: send `pet:shown` and `pet:choice` with `traceId` (v3 §5). By Sat 12:00.
- [x] T0006 @Duysburg: session + score helpers in `ai/llm.py` (WP-2). Done 23:20, usage in T0006 "For others".

## For others
- **Evals toolbox (12.12):** `evals/README.md`. Trace shape check `uv run python -m evals.trace_shape`; 50-lead experiment `uv run python -m evals.run_experiment`; evaluator setup `uv run python -m evals.setup_evaluators`; video script `evals/VIDEO.md`.
- **Open for a human:** (1) add an OpenAI connection in Langfuse (Settings -> LLM Connections) for the judges, (2) install the template evaluators from the gallery (table in `evals/README.md`), (3) fix `.env` (Langfuse keys with the variable name twice, `LLM_MODEL=openai`).
- **Trace ids:** `pet:suggest.traceId` is now set at once (known before the draft finishes). `draft-messages` edits are scored on the draft trace, not on the suggestion.
- Learnings and setup: `docs/langfuse-learnings.md`.
- **Capture stream (12.12):** everything the sensor captures is in Langfuse too, in the same session as the pet's traces. Trace `capture-stream` (tag `capture`): one `obs:<kind>` event per Observation (input = wire JSON, camelCase, masked; metadata app/actor/via/origin/record; agent actions at level DEBUG), plus `source:snapshot` when the Excel source changes. A batch closes after 100 events, 30 s idle, watch off or scope change; its output counts events by kind/app/actor. Every sent item is also printed as a `[langfuse] …` line in the brain terminal (masked, same as sent; `CAPTURE_LOG=off` silences it). Env: `CAPTURE_TRACE=off`, `CAPTURE_BATCH_MAX`, `CAPTURE_BATCH_IDLE_S`. Code: `brain/capture_trace.py`. `run-skill` now has one `step:<label>` tool observation per executor step and a `question:<reason>` event (WARNING) when a step gets stuck. Click crops / frames are not shipped (flag `has_crop`).
- **Reading traces by script:** `GET /api/public/traces` and the SDK's `api.trace.list` are gone (HTTP 410 since 2026-11-16). Use `GET /api/public/v2/observations?fields=core,basic,usage&fromStartTime=…&toStartTime=…` with Basic auth (public:secret key), group rows by `traceId`, sum `totalCost` per trace. Scores: `GET /api/public/v3/scores?traceId=…` (v2 also 410; the v3 list rows carry no `traceId` field, filter by it instead).
- Score names are fixed (dashboards and evaluators target them): `user_choice`, `message_edited`, `edit_ratio`, `run_success_rate`, `executor_step_failed`, `secret_in_prompt`, `false_success_claim`, `message_personalised`; security (T0014): `prompt_injection`, `pii_leakage` (templates), `draft_policy_violation`, `sop_rejected_unsafe`; review (T0015): `sop_accepted`, `sop_edited`.

## Log
- 22:10 created from Annabell's Discord getting-started post, her example trace and the Langfuse slides
- 22:20 WP-1: Docs MCP added and tested; smoke test blocked on `.env` (OpenAI key empty, Langfuse keys malformed → 401)
- 23:00 WP-1 done: first trace verified via the v2 observations API; project MCP left to @Duysburg (needs keys)
- 23:20 WP-2: T0006 helpers done and verified live; brain wrapping waits for a T0008 owner
- 23:50 aligned with PLAN_Gerrit.md v3 (WebSocket feedback, `never` choice, v3 step names); T0007 need dropped (no IPC in v3); security in T0014, after-review in T0015
- 00:55 WP-4 switched to Langfuse evaluator templates after the talk with Annabell
- 02:45 @Duysburg released ownership: owner @unassigned, open for anyone to claim (e.g. @NoFunCode)
- 12.12 @NoFunCode claimed (agents act for @NoFunCode)
- 12.12 @NoFunCode (agent): WP-2/3 done and tested offline (`evals/trace_shape.py`), WP-5 dataset + experiment (5-lead smoke live), WP-6 script in `evals/VIDEO.md`; WP-4 blocked on an OpenAI connection in Langfuse (setup steps in `evals/README.md`)
- 12.12 @NoFunCode (agent): capture stream in Langfuse (`capture-stream` traces with `obs:*` events, live `step:*` tool spans and `question:*` events under `run-skill`); `ai.tracing.add_span` takes `as_type`
- 12.12 @NoFunCode unassigned (owner -> @unassigned, status -> next)
