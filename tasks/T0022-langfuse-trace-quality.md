---
id: T0022
title: Langfuse trace quality pass (audit against best practices)
owner: "@NoFunCode"
status: done
priority: medium
paths: [ai/tracing.py, ai/config.py, ai/providers/, tests/test_llm.py, tests/test_tracing_checks.py, .env.example]
---

## Goal
Traces in Langfuse read well: role-labeled input, no encrypted-reasoning noise, no "No active span" errors, filterable by tags and metadata. Found by running a real call and auditing it against https://langfuse.com/docs/observability/best-practices (Langfuse skill, `references/instrumentation.md` step 3).

## Context
- Follow-up to T0006 (tracing set up) and T0011 (scores, sessions). Same shared code, so this task owns the touched files.
- The audit showed model, tokens, cost, session and user were already correct. Four gaps were fixed.

## Needs from others

## For others
- **Input is role-labeled:** OpenAI calls send `input=[{"role": "user", ...}]` (`ai/providers/openai.py: messages()`), so Langfuse shows a user message even without a system prompt.
- **`encrypted_content` is masked:** `tracing.mask` replaces the opaque reasoning blob of Responses API output with `[encrypted reasoning omitted]` (answer text stays).
- **`current_trace_id()` / `current_observation_id()` return `None` outside a span** without Langfuse logging a context error.
- **`trace_context(session_id, user_id, tags=None, metadata=None)`:** tags are a few independent labels known upfront (immutable), metadata are named string attributes, e.g. `trace_context(session_id=s, user_id=u, tags=["demo"], metadata={"prompt_version": "v2"})`. Both are filterable in Langfuse.
- **Generations carry `metadata.provider`** (`openai` | `anthropic`).
- **`LLM_REASONING_SUMMARY` (opt-in, `auto|concise|detailed`):** sends `reasoning={"summary": ...}` to OpenAI. Accepted by `gpt-6-luna`, but a short reasoning step still returned an empty summary, so thinking is not guaranteed to show. Leave empty for models without reasoning (they reject the parameter).
- **Still open (call sites outside `ai/`, not touched):** `@observe` roots such as `draft-messages` record raw `{"args": ..., "kwargs": ...}` as trace input. Best practice is to set a readable input explicitly, e.g. `get_client().update_current_span(input=...)` (or `capture_input=False`), so the table shows the lead / routine, not function arguments.

## Log
- 2026-12-12 audit with a real `draft-messages` call, fixed the four gaps, 147 tests pass, re-fetched the trace to confirm
