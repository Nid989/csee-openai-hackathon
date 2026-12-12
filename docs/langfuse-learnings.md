# Langfuse learnings (T0006)

Sources, 2026-12-11:
- Talk slides: [`Langfuse at the CSEE × OpenAI hackathon.pdf`](Langfuse%20at%20the%20CSEE%20%C3%97%20OpenAI%20hackathon.pdf) (Annabell Schäfer, Applied AI, Langfuse).
- Annabell's getting-started post and two screenshots in Discord `#bonus-langfuse`. They show one trace of Langfuse's own docs chatbot.
- [langfuse.com/docs/docs-mcp](https://langfuse.com/docs/docs-mcp) (read 2026-12-11).

## 1. What the example trace shows

The user writes: "no thats not true the answer should have been. Install the Langfuse skill and let your agent do it for you". The bot then answers with "You're right..." and the setup steps.

Trace tree (15.5 s, $0.04, 26k tokens):
```
handle-chatbot-message        root span, one trace per user message
├─ get-langfuse-prompt        prompt comes from Langfuse prompt management, not code
├─ create-mcp-client          0.06 s, connects to the Langfuse Docs MCP
└─ qa-chatbot                 agent, 15.31 s
   ├─ step                    8.01 s
   │  ├─ chat                 4.25 s  $0.0037   (generation)
   │  └─ searchLangfuseDocs   3.75 s            (tool call, Docs MCP)
   └─ step                    7.29 s
      └─ chat                 7.29 s  $0.0361   (final answer)
```

Trace header: user id, session (multi-turn), tag `qa-chatbot`, and a topic label ("Specific Capability and Workflow Guidance +2").

Scores on the root trace (Annabell: "online signals for trace quality and failures"):

| Score | Value | Type | Likely source |
|---|---|---|---|
| `all-caps-detection` | False | boolean | code check |
| `is_cursing` | False | boolean | code check |
| `answer_relevance` | 0.95 | numeric | LLM judge on the output |
| `user_confirm_success` | 0.00 | numeric | LLM judge on the user message |
| `user_correct_agent` | 1.00 | numeric | same |
| `user_error_quote_back` | 0.06 | numeric | same |
| `user_express_frustration` | 0.85 | numeric | same |
| `user_repeats_request` | 0.98 | numeric | same |
| `user_rephrase_same` | 0.00 | numeric | same |
| `user_requests_human` | 0.00 | numeric | same |
| `user-intent` | implementation-question | categorical | classifier |

## 2. Learnings

1. **An output-only judge misses the failure.** `answer_relevance` is 0.95. But `user_correct_agent` is 1.0, `user_repeats_request` 0.98 and frustration 0.85. The user tells us the *previous* answer was wrong. Implicit feedback in the next user turn finds failures that a judge on one answer cannot see.
2. **Score the user's reaction, not only the agent.** A set of small `user_*` signals (corrects agent, repeats request, frustration, asks for a human, confirms success) is a cheap failure detector at scale. This is the judge's current focus: agent failures and wrong behavior.
3. **Mix cheap and expensive checks.** Booleans from code (`all-caps-detection`, `is_cursing`) cost nothing. LLM judges give 0–1 numbers. A classifier gives a category (`user-intent`) for filtering and dashboards. Use all three score types.
4. **Group turns into sessions.** The failure signal sits in turn N+1, the bad answer in turn N. Only a session id links them. Set `session_id` and `user_id` on every trace.
5. **One step = one span, stable names.** `step` → `chat` + tool call makes the agent loop readable. Evaluators can target an observation by name (`qa-chatbot` carries its own scores). Our names (`detect-pattern`, `draft-messages`, `explain-run`) must stay stable for the same reason.
6. **Cost sits in the last step.** The final `chat` costs $0.036, the first $0.0037: 10× more, because the context now holds the tool results. Cut cost by trimming tool output before the final call, not by changing the first call.
7. **Tool latency is visible per call.** The docs search takes 3.75 s of 15.5 s. Per-step latency shows where to cache or parallelise.
8. **Prompts live in Langfuse.** `get-langfuse-prompt` fetches a versioned prompt at runtime. Each trace links to the prompt version, so a prompt change shows up as a score change.

## 3. Judge's getting-started steps (Discord `#bonus-langfuse`, 16:50)

| # | Step | Our status |
|---|---|---|
| 1 | As soon as there is AI code, give the coding agent: "Install the Langfuse Agent Skill from github.com/langfuse/skills and use it to add tracing to this application with Langfuse following best practices." | Done in T0006 (`ai/llm.py`, `.claude/skills/langfuse/`) |
| 2 | Free account at cloud.langfuse.com, API keys into `.env` | Check, T0011 WP-1 |
| 3 | Run the app, see the first trace land | T0011 WP-1 |
| 4 | Connect the coding agent to the Langfuse MCP server (docs page: langfuse.com/docs/docs-mcp) | Section 5 below, T0011 WP-1 |
| 5 | Look at the traces. Then give the agent: "Install the Langfuse Agent Skill from github.com/langfuse/skills and use it to set up online evaluation for this application with Langfuse." | T0011 WP-4 |

**What they look for:** best use of observability and evals. Deliverable: a **1-minute recording** of how we used Langfuse to understand what our agents do, to check cost, to catch a failure in a trace, or similar.

**General recommendation:** coding agents are better at this setup than you think, but also look at your traces yourself.

## 4. Talk takeaways (slides)

- **Loop:** online = trace, monitor; offline = build datasets (easy, hard, weird real cases), experiment (prompts, models, tools, code), evaluate (judges, custom evals, human review), then deploy.
- **Judging:** (1) fit to our specific problem, (2) real improvement of the app or UX.
- **Angles:** make it cheaper (cost per step), check quality (score outputs), improve retrieval, catch failures at scale (LLM judge), let an agent inspect traces, test 50 real cases.
- **Get started:** install the Langfuse skill (done: `.claude/skills/langfuse/`), connect the coding agent via MCP, trace from the first LLM call.

## 5. Langfuse Docs MCP

Docs search for coding agents. No keys, no sign-in. Endpoint `https://langfuse.com/api/mcp` (streamable HTTP). The demo bot above uses it: `searchLangfuseDocs` is its tool.

Tools: `searchLangfuseDocs` (semantic search, answer + excerpts), `getLangfuseDocsPage`, `getLangfuseOverview`, `submitFeedback`. Full list: https://mcp.reference.langfuse.com.

```bash
claude mcp add --transport http langfuse-docs https://langfuse.com/api/mcp --scope user
```
```bash
codex mcp add langfuse-docs --url https://langfuse.com/api/mcp
```
Check with `/mcp` in Claude Code or `codex mcp list`. Cursor: `mcp.json` → `{"mcpServers": {"langfuse-docs": {"url": "https://langfuse.com/api/mcp"}}}`.

Not the same as the **Langfuse MCP server** for our project data (traces, prompts, evals). That one needs project keys, see langfuse.com/docs/api-and-data-platform/features/mcp-server. The skill recommends both together.

## 6. What we do with it (Pet)

The pet asks before it acts. So the user's choice (Do all / Next one / Edit / Not now) is our version of the `user_*` signals above: free, and the best failure signal we have. Plan, score names and video script: work package `tasks/T0011-langfuse-online-evals-video.md`.

## 7. Talk with Annabell and the template gallery (2026-12-11 late, 2026-12-12)

- **Her work:** she looks for failure patterns across Langfuse customers; the pre-built evaluator templates are the result. Using them is using distilled customer experience, so we start there (T0011 WP-4).
- **Security:** prompt injection shows up in the post review in Langfuse; prevention belongs before execution (ClickHouse security team). Our split: Langfuse detects and reviews, our own small gates stop a poisoned draft or SOP (T0014).
- **"Evals Wrapped 2026", her five most-given tips:** (1) get the trace structure right, (2) install the agent skill and connect via MCP or CLI, (3) look at your data first, (4) catch conversation signals on prod traces, (5) turn production failures into datasets.
- **Templates in our project (26):** Quality (8): Check Correctness, Exact Match, Keyword Overlap, Answer Relevance, Judge on One Quality Criterion, **Assess agent execution quality** (decision model: unsupported facts, tool loops, false action claims, unresolved tool errors, vague responses, wrong tool use, stops without handoff), **Required tool usage** and **Tool call order** (code). Safety / Security (3): **Detect PII Leakage**, **Check Rule Adherence**, **Detect Prompt Injection**. Also Conversational / Chatbot (7), Classifier (3), Retrieval (3), Coding agents (2).

## 8. What we learned building it (2026-12-12, T0011 WP-2 to WP-6)

- **Know the trace id before the step runs.** `@observe`'d functions accept `langfuse_trace_id=` (Langfuse SDK 5.3); `Langfuse.create_trace_id()` makes one. The pet needs the id in `pet:suggest` while the draft is still being written, and `explain-run` needs its id to score it after the run. Helpers: `llm.new_trace_id()` + `llm.with_trace_id()`.
- **A reaction scores the trace it reacts to.** `user_choice` on `pet-suggestion`, edits of the first drafts on `draft-messages`, run results on `explain-run`. Then a judge on `draft-messages` and the user's edit sit on the same trace.
- **Late children.** `get_client().start_as_current_observation(trace_context={"trace_id", "parent_span_id"})` adds a span to a trace that already ended (`llm.add_span`). We use it for `gate`: the verdict (offer, or quiet and why) is known after the draft thread started, and each distinct verdict is one span.
- **Idempotent scores.** `create_score(score_id=...)` overwrites: `secret_in_prompt` is one score per trace that flips to true when a later call adds a kind.
- **Masking and checking are different jobs.** `mask` redacts before export (nothing sensitive in Langfuse), `secret_in_prompt` is the signal (it still sees the raw prompt, stores kinds only).
- **Evaluators in v4:** `/api/public/v2/evaluators` (types `llm_as_judge`, `decision_model`, `code`) and `/api/public/v2/evaluation-rules` (observation filter, variable mapping, sampling, enabled). The template gallery is UI only. Every LLM-based evaluator needs an LLM connection in the project (HTTP 412 otherwise), and decision-model evaluators run on `gpt-6-luna`.
- **Experiments:** `dataset.run_experiment(task=, evaluators=[...])` makes one dataset run per prompt version; fixed item ids make dataset creation idempotent. Code checks are free, one judge call per item is the only cost.
- **`.env` pitfalls that cost an hour:** the pasted Langfuse line twice (`LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_KEY="..."` gives 401), and `LLM_MODEL=openai`.
