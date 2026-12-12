---
id: T0006
title: Langfuse tracing and evals for the Langfuse challenge
owner: "@NoFunCode"
status: done
priority: high
paths: [ai/llm.py, smoke.py, tests/test_llm.py, .claude/skills/langfuse/, .env.example, .gitignore]
---

## Goal
Every LLM call shows up in Langfuse with model, tokens and cost. Then one eval score on real traces, and a 1-minute recording that shows how Langfuse helped us find a failure or cut cost (the Langfuse challenge deliverable).

## Context
- **Langfuse challenge "Best use of observability and evals"**, a side prize next to every track. Judged on (1) fit to our problem, (2) real improvement of the app or UX. Deliverable: a **1-minute recording** of how we used Langfuse to understand the agent, check cost, catch a failure in a trace, or similar.
- Angles from the Langfuse talk: make it cheaper (cost per step), check quality (score outputs), improve retrieval, catch failures at scale (LLM judge), let an agent inspect traces, test 50 real cases.
- **Judge's current focus (Annabell, 2026-12-11):** agent failures and wrong behavior: lying, sass, broken tool loops, wrong tool use. She pointed at Langfuse's pre-built evaluator templates for agent execution quality (Evaluators → New evaluator → template). Our angle: evals + observability, security where possible (secrets/PII in prompts and tool outputs, prompt injection, tool loops, false success claims).
- Contact: Annabell Schäfer (Applied AI, Langfuse), on site Fri afternoon and Sat ~10:00-12:00, LinkedIn for urgent questions.
- Skill installed in `.claude/skills/langfuse/` (from github.com/langfuse/skills, commit efefd93). Your agent loads it for any Langfuse work.
- Keys: free account at https://cloud.langfuse.com (EU), project → Settings → API Keys, into `.env` (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL=https://cloud.langfuse.com`). Never paste keys into a chat.

## Needs from others

## For others
- **T0008 need answered (2026-12-11 22:40): Langfuse keys work.** `uv run smoke.py` → `[openai] ok`, and the generation shows in the `app` project with model `gpt-6.1-terra`, 16 tokens, $0.000036, environment `development`.
- **Key gotchas when you fill `.env`:** Langfuse's new "Developer key" uses the **project id as public key** (25 chars, no `pk-lf-` prefix), that is correct. Its "Copy .env" button copies whole lines (`LANGFUSE_SECRET_KEY="sk-lf-..."`), so paste them over the empty lines, do not paste after `LANGFUSE_SECRET_KEY=` (the name ends up twice → 401). `LLM_MODEL` stays empty or a model id, never `openai`. Check without printing keys: `uv run python -c "from ai.llm import observe; from langfuse import get_client; print(get_client().auth_check())"`.
- **Tracing is automatic** once `LANGFUSE_SECRET_KEY` is in your `.env`: every `ask()` / `ask_json()` call is a `generation` with model, tokens, cost and latency (OpenAI via Langfuse's drop-in wrapper). Answers served from `LLM_CACHE` make no call and no trace.
- **Name your pipeline steps** so one run is one trace with one child per step (judges and dashboards target these names, keep them stable, verb first):
  ```python
  from ai.llm import ask_json, observe


  @observe(name="extract-facts")
  def extract_facts(transcript: str) -> Facts:
      return ask_json(transcript, Facts)


  @observe(name="fill-checklist")  # root: one trace per site visit
  def fill_checklist(photos, transcript): ...
  ```
- **Sessions and scores (T0011 WP-2):** one watch period = one session; user reactions and code checks = scores. All three helpers are no-ops when tracing is off.
  ```python
  from ai.llm import current_trace_id, observe, score, trace_context


  @observe(name="pet-suggestion")  # root: one trace per suggestion
  def suggest(events, session_id):
      with trace_context(session_id=session_id, user_id="demo-user"):
          ...  # detect-pattern, draft-messages
          return {"traceId": current_trace_id(), ...}  # pet sends it back with the choice


  # later, POST /feedback {traceId, choice}:
  score("user_choice", "do_all", trace_id)        # str  -> CATEGORICAL
  score("message_edited", True, trace_id)         # bool -> BOOLEAN
  score("edit_ratio", 0.25, trace_id)             # num  -> NUMERIC
  ```
  Score names are fixed in T0011 "For others". Verified live 23:20: session + user on every observation, scores on the trace.
- **More helpers (12.12, T0011):** `new_trace_id()` + `with_trace_id(id)` (know a trace's id before its root step runs: `fn(..., **with_trace_id(tid))`), `add_span(name, trace_id, parent_id, input=, output=)` (late child span), `current_observation_id()`, `score(..., score_id=)` (same id overwrites), `check_prompt(*texts)` (scores `secret_in_prompt`, called by `ask`/`ask_json`/`decide` before the call, kinds only). All no-ops when tracing is off.
- Short scripts must flush before exit: `from langfuse import get_client; get_client().flush()` (see `smoke.py`).
- **Two Langfuse projects** in our org: `app` (keys in `.env`, see `.env.example`) and `coding-agents` (keys only in your agent's own config, below). Agent transcripts must not mix into the app's dashboards, evaluators and cost.
- **Trace your coding agent (optional, per person).** Both plugins read the session transcript after each turn, fail open and never block the agent. They capture prompts, tool inputs and **full tool outputs**: if your agent reads a secret, it lands in Langfuse. Do not let agents read `.env`.
  - **Claude Code** (needs `uv` on PATH). `--scope local` enables it for you in this repo only, so your other projects stay untraced:
    ```bash
    claude plugin marketplace add langfuse/Claude-Observability-Plugin
    claude plugin install langfuse-observability@langfuse-observability --scope local
    ```
    Then in a Claude Code session: `/plugin configure langfuse-observability@langfuse-observability` and enter the `coding-agents` keys (secret goes to the OS keychain) and `https://cloud.langfuse.com`. Restart Claude Code. Log: `~/.claude/state/langfuse_hook.log`.
  - **Codex** (needs Node 22+, Codex 0.143+): `codex plugin marketplace add langfuse/codex-observability-plugin`, then `codex plugin add tracing@codex-observability-plugin`. In `.codex/config.toml` of this repo:
    ```toml
    [features]
    hooks = true

    [plugins."tracing@codex-observability-plugin"]
    enabled = true
    ```
    Keys in `.codex/langfuse.json` (gitignored), then restart Codex, approve the Langfuse Stop hook, send two messages, search traces for `Codex Turn`:
    ```json
    {"enabled": true, "public_key": "pk-lf-...", "secret_key": "sk-lf-...", "base_url": "https://cloud.langfuse.com"}
    ```
  - Sources: langfuse.com/integrations/developer-tools/claude-code and .../codex (read 2026-12-11).

## Log
- 17:20 created, skill installed, tracing reworked to capture model, tokens and cost
- 17:30 audited against langfuse.com best practices with the skill (SDK 5.3.0 = latest, skill = upstream HEAD): Claude generations now get role-labeled input (system + user) instead of raw function args. Not yet checked on a live trace: no keys in `.env` yet
- 18:20 judge focus + security angle recorded; `.env.example` split into app tracing vs coding-agent tracing (own Langfuse project, agent-native config, key files gitignored); took ownership of `.env.example` and `.gitignore` (nobody owned them)
- 22:10 learnings from the Langfuse talk, Annabell's example trace and Discord steps in `docs/langfuse-learnings.md`; online evals + 1-min video split into T0011
- 22:40 live check passed: Langfuse auth OK, smoke call traced with model, tokens and cost (fixed a doubled variable name and `LLM_MODEL=openai` in my local `.env`); answered the T0008 need
- 23:20 `trace_context()`, `current_trace_id()`, `score()` in `ai/llm.py` for T0011 WP-2; 2 offline tests, verified live (session, user, BOOLEAN + CATEGORICAL scores on the trace)
- 02:45 @Duysburg released ownership: owner @unassigned, open for anyone to claim (e.g. @NoFunCode)
- 12.12 @NoFunCode claimed (agents act for @NoFunCode)
- 12.12 @NoFunCode (agent): `secret_in_prompt` check, trace-id helpers, `add_span` and `score_id` in `ai/tracing.py`; tests in `tests/test_tracing_checks.py`
