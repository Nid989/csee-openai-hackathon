# Progress

> Single source of team state. Keep it short: link to tasks, do not copy them.

## Status
- **Phase:** kickoff | build | polish | demo-ready
- **Demo works end-to-end:** no
- **Top risk right now:** _(one line)_

## Timeline
| When | What |
|---|---|
| Kickoff | Pick challenge, team, pitch, stack. Fill `AGENTS.md` → The project. One task file per person in `tasks/` (T0002). Everyone runs `uv run smoke.py`. |
| Kickoff + ~6 h | Walking skeleton: UI → backend → `ask()`, deployed or runnable on one laptop. |
| Deadline - 12 h | **Scope freeze.** Core flow works. Cut anything not in the demo path. |
| Deadline - 4 h | **Feature freeze.** Only bug fixes, demo script, video, README. |
| Deadline | **Demo due (hard).** Submit 30 min early. |

## Team
| Who | Focus | Contact |
|---|---|---|
| @Duysburg (duy) | Langfuse, evals (T0006, T0011) | |
| @diersmann (Gerrit Diersmann) | | |
| @Nid989 (Nidhir Bhavsar) | | |
| @nikibecky (Niki Rebecca Adimi Naghani) | | |
| @NoFunCode (Erik Kiessig) | | |

## Decisions
- _(YYYY-MM-DD HH:MM, decision, why)_
- 2026-12-11 16:55, coding agents use Sol medium, product runtime uses Terra (Luna for bulk), Astra only on request: OpenAI kickoff advice, Sol is cheap enough for prototyping and runtime calls should not cost coding-model prices.
- 2026-12-11 18:20, Langfuse: two projects, `app` and `coding-agents`, so agent transcripts never mix into app dashboards, evals and cost. Challenge angle: evals + observability with security (agent failures, secrets, prompt injection), because the Langfuse judge works on agent failures right now.
- 2026-12-11 18:45, track: mainly Marble Cognition (task autocomplete), Langfuse challenge on top. Plan and open decisions in `Briefing.html` (agent home, Agents SDK vs `ai/llm.py`, model). AGENTS.md "The project" still to fill via T0001.
- 2026-12-11 22:45, notify bot keeps its Discord message ids in the Actions cache: lets it delete stale lines without a bot account or a new secret; a lost cache only leaves an old message.
- 2026-12-12 12:06, terms (@Duysburg): users see "User Routine" (not "SOP"), and its steps are "Action" (Marble does it) or "Review" (user checks or approves). Why: routines are generic and adaptable, not bound to Excel. Definitions in `docs/demo-video-storyline.md` → Terms.

- 2026-12-12 11:40, CUA HITL prototype on LangGraph (`executor/prototype_cua_graph.py`): `interrupt()`/`Command(resume)` for the questions, asked one by one at the end of the run, and a SQLite checkpointer (thread_id) as memory, so a stopped run continues with `--resume`. New deps: langgraph, langgraph-checkpoint-sqlite, langchain-core. StateGraph instead of Deep Agents/create_agent because ask-at-the-end is workflow control and their summarisation would fight our screenshot pruning. Exception to `ai/llm.py`: the CUA prototypes call the langfuse.openai Responses client directly (input_image + function tools); throwaway.

- 2026-12-12 11:45, CUA lane is the default executor: brain `default_run_factory` returns `executor/cua_lane.py::CuaRun` (the LangGraph CUA agent over the run plan: approved rows only, exact approved text, questions asked one by one at the end via the island's `cua:ask`, `cua:reply`/`cua:stop` back). `PET_LANE=classic` restores the step lanes (API -> selector -> vision); `PET_FAKE_EXECUTOR=1` unchanged. A row counts as verified only if the agent says sent AND the sheet Status reads Sent. Why: user asked for the graph agent as the default lane with the others disabled.
- 2026-12-12 13:15, T0021 (@diersmann): the app allowlist lives in `skills/allowlist.json`, edited from the notch's Apps tab; env (`PET_ORIGINS`, `PET_WORKBOOK(S)`) only seeds the defaults. Why: users must choose what the pet watches without restarting with new env.

## Log
- _(HH:MM, @who, what changed for the team)_
- 23:50, @Duysburg, T0014 security plan (prompt injection in drafts and SOPs, guard module, 10 adversarial cases for v3 §14) and T0015 after-review plan (breadcrumbs → routines → suggested SOPs as skills). Open decisions for the team by Sat 12:00: D1 screen recording, D2 Langfuse as store, D3 priority of T0015 (see T0015). Needs to T0008/T0009/T0010 in both files
- 22:10, @Duysburg, T0011 Langfuse online evals + video planned. Needs from T0007/T0008/T0009: `traceId` through to the pet and `POST /feedback` for the user's choice (by Sat 12:00). Learnings: `docs/langfuse-learnings.md`
- 22:45, @Duysburg, T0013 Discord bot: one message per task, no 🔥; ticked needs leave their message, empty messages are deleted. Old messages: delete by hand.
- 2026-12-12 13:15, T0021 (@diersmann): the notch panel has 4 tabs (Start: KPIs, Learning Mode, debug recording · Apps: allowlist · Routines: saved skills · Settings). Changed outside my paths, marked `T0021`: `brain/server.py` (home:get, allowlist:set, record:toggle handlers, home:state sends, stats in `_finish`), `sensor/frames.py` (`learning_paused` takes the allowed set), `app/src/shared/{protocol.ts,settings.ts,engine.js}`, `app/src/renderer/{App.tsx,Overlay.tsx,lib/state.ts,lib/brain.ts,lib/previews.ts}`, `app/src/main/main.ts` (shoot list). `PET_SECONDS_PER_ROW` moved to `brain/home.py`.
- 2026-12-12, @diersmann, T0024: PDF invoices as a source (`pdf:<folder>`, env `PET_INVOICES`). Small marked `# T0024` changes in shared files: sensor/observer.py (PDF enricher `poll_pdf_once`), brain/server.py (Preview in front -> pdf scope, pdf snapshot), executor/run.py (PdfBook factory, Status "Booked"), brain/home.py (allowlist app key `preview`). New dep `pypdf`.
- 2026-12-12, @diersmann, T0027: workflow name on offers (`pet:suggest` optional `workflowName`/`workflowKey`), field table preflight (`Draft.fields`), Routines grouped by `workflowKey`; fake brain `--flow crm`. Only `app/` changed; brain side is a need for T0025 (shapes in T0027 "For others").
- 2026-12-12, @diersmann, fix: merge 008d1f4 had dropped `live`/`capture`/`mouse`/`ax` setup in `Brain.__init__` (`brain/server.py`), so 11 brain tests failed and the live brain crashed. Restored from 008d1f4^1; FYI @NoFunCode.
- 2026-12-12, @diersmann, T0029: `demo/invoices/` has 6 invoice PDFs in 6 layouts/locales (`uv run python -m demo.make_invoices`). ERP (T0028): import vendors/seed from `demo.make_invoices.INVOICES`. `sensor/pdf.py` label parser now handles DE/FR labels, colon-less and stacked labels, footer IBANs, vendor from the letterhead. `.gitignore`: `demo/invoices/status.json`.

## Demo checklist
- [ ] Core flow works on a clean machine / the deployed URL
- [ ] Demo script in `DEMO.md` rehearsed twice, once with `LLM_CACHE=on`
- [ ] Backup: screen recording of the working demo
- [ ] README: what it is, how to run, team, partner challenge
- [ ] Submission done (format per organisers) _(fill in at kickoff)_
- [ ] No secrets in the repo (`git log -p | grep -i key` sanity check)

- 2026-12-11 22:17, T0012: require discovery and saved-skill recall in the MVP. Separate execution and save consent so users can delegate once without creating a reusable routine.

- 2026-12-11 22:20, T0012: preserve PLAN.md as the original reference. PLAN_Gerrit.md contains the two-flow proposal and Langfuse evaluation design for separate review.

- 22:55, @diersmann, PLAN_Gerrit.md v2 proposal: pet watches and drives real Chrome + Excel (Python sensor/executor), app-independent task detection via value provenance (§15), rationale for review (§16). Affects T0007, T0008, T0010 if accepted.

- 2026-12-11 22:45, T0012 v3: five parallel workstreams, Excel and Chrome adapters for verified execution, independent evaluation cases and a noon live run to leave integration time. PLAN.md remains the original reference.

- 2026-12-12 02:40, T0008: one Python process (`uv run python -m brain`) runs the pet WebSocket (8787), the sensor and the executor in asyncio; contracts are `sensor/schema.py`, `sensor/api.py`, `brain/schema.py` (incl. RunPlan/Progress), `executor/api.py`. Ports: Chrome CDP 9222, mock site 8790. The pet's wire format stays `app/src/shared/protocol.ts`; brain translates. Why: no cross-language schema mirroring, one thing to start on stage.

- 2026-12-12 03:30, T0008/T0010 (@NoFunCode): routine rules from the team: (1) semantic events {app, action, element} from DOM/AX, screenshots only as fallback; (2) cut sessions at time gaps and app switches; (3) find repeats with sequential pattern mining (PrefixSpan), what varies becomes a parameter; (4) LLM only on found candidates: name it + JSON plan; (5) rank by frequency × duration, offer after the first 2–3 steps of a known routine; (6) execute API → selector (Playwright/AX) → vision fallback, each step observe → act → verify; (7) step JSON {step, app, action, target, fallback, verify}; (8) filter password fields, confirm irreversible actions, abortable anytime. Why: deterministic, explainable detection and robust execution. Built as brain/mining.py, brain/plan.py, executor lanes; replaces the fuzzy per-record detector.

- 09:00, @Duysburg, T0017 demo video storyline: `docs/demo-video-storyline.md` (scenes along Notice → Recall → Ask → Finish → Review, status per scene, design note for a bounded window job for pattern mining). Open for the team by Sat 12:00: Flow B "post content" in the mock (T0010), window job yes/no, who records.

- 2026-12-12 09:10, T0017: Flow B "post content" is a teaser only in the demo video (edit overlay, labelled "Next"), no post feature in the mock. Why: scope freeze at 12:00, Flow A already shows all five steps.

- 2026-12-12 09:40, T0018: Flow B "post content" is built as a second test case (replaces the 09:10 teaser decision). Mock feed (`/feed`, `/api/post`), `demo/posts.xlsx`, offline test: the miner finds the post routine unchanged. Finding: the "Post" click is not marked irreversible (`brain/plan.py`), so the executor would publish without approval; needs to T0008/T0010 in T0018.

- 2026-12-12 09:45, T0018: Flow B takes its post ideas from a notes app (data ingestion), to show that Marble ingests many kinds of data points (Excel, notes, DOM, clicks, typed values). Excel `demo/posts.xlsx` is the fallback until the notes adapter exists. Rule: irreversible actions (send, publish) are tagged `irreversible` and run only after approval.

- 10:20, @Duysburg, T0018 fixed directly in brain/ and executor/ (fbd9821, @NoFunCode please review): posting is tagged irreversible, the preflight approves the pasted post text, delivery check sees `post-item`. 240 tests green, not yet run live. Notes app source still open.

- 10:55, @Duysburg, T0018: Apple Notes is a record source (folder "Post ideas" via `uv run python -m demo.notes`). The brain follows the front app (Notes → notes source, Excel → workbook, Chrome → keep). Changed lines in sensor/observer.py, brain/server.py, executor/run.py are marked `T0018`; @NoFunCode please review. Pre-existing red test: executor/tests/test_lanes.py::test_vision_decide_failure_or_an_unknown_id_falls_back_like_before.

- 2026-12-12, T0021 (@NoFunCode): Learning Mode screenshots (window of an in-scope app, per click), mouse position and pauses now go to Langfuse with the capture stream, and each capture batch becomes an item of the dataset `capture-sessions`. This reverses the T0016 rule "frames never leave the machine while learning". Why: the Langfuse challenge wants to see what the agent records, and the data is the dataset for evals. Limits: only Chrome/Excel windows, no password fields, `CAPTURE_SCREENSHOTS=off` / `CAPTURE_MOUSE=off` / `CAPTURE_DATASET=off`. No raw keystroke tap: keyboard data stays `key_command` + redacted `text_commit`.
- 2026-12-12, T0020 (@diersmann): the notch is the main settings UI. Hovering it opens a panel with everything the tray has, and both are built from `app/src/shared/settings.ts`, so new settings go there and show up in both. A hidden cat peeks from the notch; pulling or clicking it starts Learning Mode, and it sleeps (cannot be pulled) while learning is paused for a private app. Why: the tray and Cmd+Shift+. were the only way back and hard to find.
- 12:00, @Duysburg, T0017: `docs/demo-video-storyline.md` is the main storyline for the demo video; it has the latest updates and wins over `DEMO.md` where they differ. Revise it with @Duysburg. Voice: say "sweet" often; intro line "Langfuse was for us SO DOPE!".
- 2026-12-12 11:40, CUA prototypes (no task file yet): `executor/prototype_cua_lane.py`, `prototype_cua_hitl.py`, `prototype_cua_graph.py`; island cards `cua:result` / `cua:ask` in `app/src/shared/protocol.ts`, `state.ts`, `Overlay.tsx`, `styles.css`, focus IPC in `main.ts`/`preload.ts`/`host.ts`. Uncommitted.
- 2026-12-12 11:45, CUA lane wired into T0010/T0008 areas: `brain/server.py` (default_run_factory, `cua:reply`/`cua:stop` handlers, `cua:ask` for node_id "cua" questions), new `executor/cua_lane.py`, `tests/test_cua_lane.py` (10 tests), `app/src/renderer/lib/state.ts` (run:done clears the ask card). Pre-existing failure, not from this change: `executor/tests/test_lanes.py::test_vision_decide_failure_or_an_unknown_id_falls_back_like_before`.
- 2026-12-12 12:05, CUA prototypes are local only now (gitignored, `git rm --cached`): what the default lane needs moved to `executor/cua_agent.py` (Screen, tools, SYSTEM prompt, build_graph). The agent prompt now lives there.
- 2026-12-12 12:40, sensor/observer.py (T0007 area): an Excel Cmd+C followed by a quick switch to Chrome (inside one ~0.85 s poll) was dropped, so discovery saw one record and never offered. A pasteboard change within 2 s of leaving Excel now counts as an Excel copy if the clipboard equals the cell selected there. Test: sensor/tests/test_observer.py::test_excel_copy_seen_after_switching_to_chrome_still_counts.
- 2026-12-12 13:05, sensor/observer.py: a late-detected Excel copy is now stamped just after the last Excel poll, not at detection. Stamped at detection it sorted after the first Chrome click, so sessionize cut the next round between copy and paste and discovery still saw one record (replayed the live capture: quiet before, offer after).
- 2026-12-12 13:30, sensor/observer.py: copies seen while Excel is in front are now also stamped when the pasteboard change was seen (before the ~0.45 s AppleScript read), not after it. Otherwise a quick click in Chrome sorted first and discovery split the round between copy and paste (live capture replayed: quiet before, offer after).

- 2026-12-12, T0021 (@NoFunCode): Apple Accessibility (AXUIElement/AXObserver) is a sensor now: `sensor/ax.py` reports focus, clicks (element under the cursor), value/selection/window/menu events and a bounded window tree for the allowlisted apps (default Chrome, Excel, Notes), and they stream to Langfuse as `ax:*` events in the capture stream. Mining decisions go to Langfuse too (`brain/mining_trace.py`: every PrefixSpan pattern with kept / rejected + why / pruned, scores). Why: the Langfuse challenge wants the agent's input and decisions visible, and AX works in apps without a DOM. AX events are not fed to the miner unless `AX_FEED_MINER=on`. Needs the Accessibility permission for the terminal. Changed `brain/gate.py` (`routine_verdict`, `on_mined` hook; same behaviour) and call points in `brain/server.py`. Merge note: our task ids collided with the remote's, so capture-sensory is T0021 and trace-quality is T0022 now.
- 2026-12-12 14:30, notch UI (app/src/renderer: Overlay.tsx, state.ts, styles.css, notch.css) + CUA lane (executor/cua_agent.py, executor/cua_lane.py, tests/test_cua_lane.py): (1) bug: the executor's "parked" progress frame carries the parked rowId, so the reducer dropped the question it had just received; you saw "parked: needs your answer…" with nothing to answer. Fixed in state.ts (`isParkNote`). (2) The step list no longer floats beside the pet: while the pet acts the island is a live activity (step, lead name, "3 of 7"), hover or a click on the pet unfolds the plan; the green note pill under the island is gone, a put-aside question shows as "? N waiting" in the left ear. (3) CUA: cua-driver's own cursor overlay is switched off (`set_agent_cursor_enabled`), clicks send screen points so the pet's marble is the cursor (centred, ripple on landing). Needs list_windows to report window bounds; without them the marble stays put. (4) Learning ear: no timer or step count; shows "N found" only when routines wait for review. (5) Toggles: flat track, no gloss.
- 2026-12-12 13:05, @nikibecky, merged with @diersmann's notch activity (b818889; his design, marble and parked fix kept): the CUA agent names one of five steps (`STEPS` in executor/cua_agent.py) with each action, `run:progress` carries `message` (the typed text, shown in the island) and `lead` (its position), clicks wait 0.7 s for the marble, and `find_windows` uses only the Chrome behind the CDP port, so a demo tab in your own Chrome no longer stops the run. Files: executor/cua_agent.py, executor/cua_lane.py, brain/server.py, brain/schema.py, protocol.ts, state.ts, Overlay.tsx, styles.css, tests/test_cua_lane.py.
- 2026-12-12 13:40, @nikibecky: (1) brain/writer.py: words shared with Notes no longer become template placeholders, so Notes is never a required column and rows without a note are not held back. (2) ai/prompts/plan.md: rows without notes do not inherit facts about the example person ("thank you for sponsoring"). (3) executor/cua_agent.py: a model turn without a tool call is sent back to work (max 3 in a row) instead of ending the run. (4) executor/cua_agent.py: `ensure_driver` starts CuaDriver before a run; macOS quits it when idle. Full real run: 8 of 8 sent, about 10 min. Tests in brain/tests/test_gate.py, tests/test_cua_lane.py.
- 2026-12-12, @nikibecky, T0030 (decision): the main story moves to an HR department that recruits: applicants on LinkedIn, by email and in the team chat. Forecast = Marble predicts several steps ahead from what the applicant wrote. Why: a fixed routine is too predictable to show forecasting. New files only: `brain/forecast.py`, `ai/prompts/forecast.md`, `demo/hr/`, `evals/forecast.py`, `tests/test_forecast.py`.
- 2026-12-12 15:00, T0022 (@diersmann): the pet must detect and tell apart three workflows: outreach (leads.xlsx → network), Leads → CRM (same sheet), Invoice PDFs → ERP. Shown one after another, not mixed. Invoices come from PDFs. Why: one routine does not show that Marble generalises; outreach vs CRM on the same sheet is the proof that it tells workflows apart. Rules in `docs/multi-workflow.md` (site in browser tokens, a status column per workflow, a workflow key and name on each offer, field preflight for form-fill runs).
- 15:00, @diersmann, T0022: spec `docs/multi-workflow.md`, tasks T0023 (mock CRM/ERP + data), T0024 (PDF source), T0025 (detection), T0026 (form-fill runs), T0027 (pet shows workflow names). T0023–T0027 need owners; suggested leads are in each file. T0025/T0026 change brain/ and executor/ (@NoFunCode please read §3).
- 15:20, @diersmann, T0022: mock CRM and ERP are two tasks with two owners: T0023 (CRM + `CRM` column in leads.xlsx) and new T0028 (ERP + invoice PDFs). T0028 should ship one sample PDF early for T0024.
- 2026-12-12 15:40, @diersmann, T0021: settings trimmed: cards are always detailed (step chips, time saved, "What I did"); the toggle, `--cards=detailed`, "Review routines" and "Restart demo" are gone from the notch and the tray. The brain still handles `review:list` and `demo:restart` (nothing sends them now); stage mode's Play demo button is unchanged. Files: app/src/{shared/settings.ts,main/main.ts,preload/preload.ts,renderer/App.tsx,renderer/lib/host.ts,renderer/components/{Overlay,Stage}.tsx}, app/tests/settings.test.mjs.
- 2026-12-12, @nikibecky, T0030: recruiting workspace `demo/hr/site.py` (:8793), live forecast in the notch with "Finish this one" (OK before every step others can see). Touched outside the task: `brain/server.py` (hooks marked T0030, :8793 in the default origins), `protocol.ts`, `state.ts`, `brain.ts`, `Overlay.tsx`, `previews.ts`, `main.ts`, `styles.css`.
- 2026-12-12, @nikibecky, fix: merge 008d1f4 had dropped the capture setup in `Brain.__init__` (`live`, mouse, AX sensor), so the brain crashed at start on `main`. Restored from 2c38b2a.
- 2026-12-12, @nikibecky, privacy heads-up: the AX sensor and screenshot upload are on by default and also cover your personal Chrome and Excel (window titles, click labels go to Langfuse). Start the brain with `AX_SENSOR=off CAPTURE_SCREENSHOTS=off` if you do not need them.
- 2026-12-12, @nikibecky, T0030: recruiting demo is no longer a fixed script: `/apply` on :8793 lets anyone apply, and applicants answer Lea's messages (model call); the forecast starts again for every answer. Only T0030 paths changed. The forecast prompt changed: rehearse again with `LLM_CACHE=on` before the demo.
- 2026-12-12, @nikibecky, T0030 (decision): two HR features, CV check against the must-haves (met / missing / unclear, with the CV line) and nudges for applicants quiet for 5+ days. No applicant scores and no automatic rejection: Marble shows evidence, a person decides. Touched outside the task: `brain/server.py` (one handler), `protocol.ts`, `state.ts`, `brain.ts`, `previews.ts`, `main.ts` (preview names), `Overlay.tsx`, `styles.css`. Prompts and cases changed: rehearse again with `LLM_CACHE=on`.
