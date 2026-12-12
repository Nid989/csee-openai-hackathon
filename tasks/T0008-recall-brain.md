---
id: T0008
title: Recall — discovery, memory and run coordination
owner: "@NoFunCode"
status: done
priority: high
paths: [brain/, ai/prompts/, skills/, pyproject.toml, uv.lock]
---

## Goal
Discover after two verified examples. Recall only an explicitly saved skill on a reordered sheet. Stay quiet for browsing, ambiguous matches and stale scope.

## Context
Use [PLAN_Gerrit.md](../PLAN_Gerrit.md) §§4–9 and 14–16 for contracts, milestones and checks. PLAN.md is the original reference.

Own Python launch command, shared dependencies, brain/schema.py, WebSocket server and feedback handler. Normalize, segment, infer via ai/llm.py, then decide in code. Bind approval to reviewed version and IDs. Group T0011 traces by session.

## Needs from others
- [ ] T0007: observation and inventory samples for M0
- [ ] T0010: two-leads, noisy and reordered fixtures before M1

## For others
**Run:** `uv run python -m brain` starts everything: pet WebSocket `ws://127.0.0.1:8787/pet`, `POST http://127.0.0.1:8788/feedback`, sensor on `watch:toggle`, detector tick (4/s), LLM steps, executor run.
Tests: `uv run pytest brain` (11 tests, synthetic fixtures in `brain/tests/fixtures/`, regenerate with `uv run python brain/tests/fixtures/make_fixtures.py`).

**Env:** `PET_TOKEN` (require `?token=`), `PET_PORT` 8787, `PET_FEEDBACK_PORT` 8788, `PET_WORKBOOK` leads.xlsx, `PET_SHEET`, `PET_ORIGINS` http://127.0.0.1:8790 (comma list), `BRAIN_LLM=off` (force template fallbacks).
Demo without Chrome/Excel: `PET_REPLAY=brain/tests/fixtures/two-leads.jsonl PET_FAKE_EXECUTOR=1 uv run python -m brain` replays a recorded session (4x, `PET_REPLAY_SPEED`) and runs `brain/sim.py` (no clicks; Jan Weber parks, Lena Fischer uses the learned rule).

**T0009 (pet):** speaks exactly `app/src/shared/protocol.ts`. `origin` is `discovery|recall` on the wire (`discover` inside RunPlan). `target` = Progress.screen_point / main display size (AppKit, fallback 1512x982). `run:progress.done` = records with a verified step; `parked` = open questions. `run:paused` is sent on `run:pause`; `run:resume` sends nothing, the next progress frame resumes. `skills:decision` answers with `watch:state` (back to watching). Recall sends `canSave:false`.

**T0011 (Langfuse):** traces `pet-suggestion` (spans `detect-pattern`, `draft-sop`), `draft-messages`, `run-skill`, `patch-sop`, `explain-run`, all in session = watch period, user `demo-user`. Scores: `user_choice` (do_all|not_now|never) from `pet:choice` and `POST /feedback {traceId, choice, editedText?}` (same handler), `message_edited` + `edit_ratio` on approve, `run_success_rate` on done. Only offers are traced, not quiet ticks.

**T0010 (executor):** brain calls `executor.api.Run(plan, RunHooks(on_progress, on_question))` unchanged; `RunImpl` constructs fine from a drafted SOP. Drafted SOPs use `{lead.<Header>}` in target labels/hints, DECIDE has `candidates_from {name_header, item_selector, role, label}` and no separate result click (executor opens the pick), the send step has `risk: irreversible` + `target_visible` testid from the outcome evidence (`msg-sent`), spreadsheet hints drop `row`/`col`. Rules from `/sop/patch`: `field` lower-case candidate field, `value_from: lead.<column>`, `added_by: user`. `run:answer.pick` is passed through as is (`skip`/`self`/`none` or an option id). If `Run()` fails to construct, brain hands every row back (run:done) and logs it.

**T0007 (sensor):** brain uses `Sensor(scope, emit, session_id)` on watch on/off; `emit` may be called from any thread. Needs `record_ref.record_id/field` on Excel copy + Status write, `clip_hash` on copy and paste (same session key), an `outcome` with `state: verified` after the send (no record_id needed, brain uses the active record). `selection`, `focus`, `navigate`, `idle` are ignored. Snapshot: `ExcelSource(workbook, sheet).snapshot()` every 3 s; if that fails brain reads `demo/<workbook>` with openpyxl.

**Detector and lanes (current):** detection is `brain/mining.py`, 0 LLM calls: sessions cut at gaps/app switches -> PrefixSpan over semantic tokens -> params from what varies -> rank by frequency x duration -> `brain/gate.py` offers after a natural break; recall = `match_prefix` of the first 2-3 live steps against saved `trigger_prefix`es. The brain hands the executor a `RunPlan`; the executor runs every step API -> selector -> vision, observe -> act -> verify (details in T0010 "Lanes and decide() points").
**decide() points (Decisions API, gpt-6-luna, all with a fallback to the old behaviour):** (1) recall tie: when 2+ saved skills match the live prefix, `brain.skills.pick_skill` asks one `Choice` (skill ids + `none`) through `Watcher(tiebreak=...)`, cached per (skills, prefix); confident pick -> offer, else quiet as before. It is the only LLM call that can happen while watching (a tick blocks for it once per key). (2) executor: vision element pick, popup check, profile suggestion (T0010). Untrusted text goes through `ai.guard.wrap_untrusted`.

**Real vs fallback:** detection, gate, matcher, preflight issues, rule replay, skill store: always real code (0 LLM calls while watching, asserted in tests; the one exception is the recall tie-break above). `/sop/draft`, `/plan` drafts, `/sop/patch`, `/explain` call `ai/llm.py` when the provider's API key is set (and `BRAIN_LLM` is not off); any invalid answer (unknown evidence ids, changed nodes/verbs/domains, unknown placeholder, rule that fails replay, draft with `{` or without the first name) falls back to the deterministic template. With no key everything still runs on templates. Ties between 2+ saved skills stay quiet unless `pick_skill` (decide) is confident. `/sop/refine` (V2) and `/act` not built.
- **Pet review fixes (12.12):** new brain → pet frames: `{"type":"run:held","runId","rows":[{"rowId","reason"}]}` (guard-held rows; replaces `run:paused` reason "guard"), `{"type":"run:question-cleared","runId","questionId","rowId"}` (a parked question resolved without the user: learned rule, row re-parked on another step, run end), `run:progress` now always carries `rowId`. Pet → brain: `{"type":"demo:restart"}` clears mutes + cooldown. `watch:toggle false` cancels a running run (run:done, then watch:state). Every run end without a save prompt is followed by `watch:state`. WebSocket refuses web-page Origins (allowed: none, `file://`, `null`, `PET_WS_ORIGINS`). Env: `PET_COOLDOWN_S`, `PET_MUTE_S`. Langfuse: `record` span per row under `run-skill` + `run_success_rate` there.

## Log
- 12.12 @NoFunCode (agent): pet review fixes: run:held, run:question-cleared, rowId on progress, Origin check, guard on every approved draft, watch off cancels the run, demo:restart, tie-break and rule proposal off the event loop, record spans, Langfuse flush
- 2026-12-12, @NoFunCode (agent): recall tie-break between saved skills via decide() (`brain/skills.py: pick_skill`, `Watcher(tiebreak=...)`); docs describe PrefixSpan detector and lanes
- 2026-12-12, @NoFunCode (agent), brain built: pipeline + gate + matcher (code only), SOP writer/plan/patch/explain via ai/llm.py with template fallbacks, skill store, WebSocket server + /feedback, sensor and executor wiring, sim executor, 11 tests green
- 02:40 @NoFunCode claimed: build brain/ + skills/: code-only detector, skill matcher, SOP writer via ai/llm.py, WebSocket server speaking app/src/shared/protocol.ts
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md
- 12.12 done: live `uv run python -m demo.e2e` 31/31 on main 1bf500c (discovery, preflight, parked namesake, learned rule, L007 recovered via vision + Decisions API, recall on reordered sheet); Fable review applied
