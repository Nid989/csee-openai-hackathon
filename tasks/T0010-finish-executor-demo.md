---
id: T0010
title: Finish — real Chrome execution, Excel write-back and fixtures
owner: "@NoFunCode"
status: done
priority: high
paths: [executor/, demo/]
---

## Goal
Verify recipient-specific delivery in real Chrome before Excel write-back. Resolve one ambiguity and prevent duplicate sends.

## Context
Use [PLAN_Gerrit.md](../PLAN_Gerrit.md) §§4–9 and 14–16 for contracts, milestones and checks. PLAN.md is the original reference.

Own Playwright and Excel actions, mock networking site, dedicated profile launcher and two workbooks with unique IDs. Provide separate negative fixtures. Keep a pending-action ledger and reconcile unknown sends. Test takeover and a failed status write. Prepare invoice transfer after the primary path works.

## Needs from others
- [x] T0006 @Duysburg: ~~ask_image_json~~ obsolete: `ai.llm.decide(text, questions, images=[png bytes])` takes screenshots, the vision lane uses it (see "Lanes and decide() points")
- [ ] T0007: snapshot and identity contract for M0
- [ ] T0008: approved run and result examples for M0

## For others

### Run it
```
uv run python -m demo.site        # mock networking site "network.demo", http://127.0.0.1:8790
demo/chrome.sh                    # real Chrome, CDP on 9222, profile demo/.chrome-profile, opens the site
uv run python -m demo.reset       # rehearsal state: leads 1-2 "Sent" + their conversations
uv run python -m demo.reset --clean   # nothing done: you do the first two live
uv run python -m demo.data        # rebuild demo/leads.xlsx + demo/leads-fresh-reordered.xlsx
uv run pytest executor            # executor tests; the integration test needs `uv run playwright install chromium`
```
Site state is in memory and `demo/.site-state.json`; `GET /api/state` shows every sent message (verify a send from outside). Excel stays open in the user's Excel; the executor never `activate`s it.

### Data
- `demo/leads.xlsx`, sheet `Leads`: LeadID, Name, Company, Role, Status. L001-L002 `Sent` (done by hand). Namesakes: L003 Jan Weber (Brightwave GmbH; the other Jan Weber is Kestrel Analytics and is listed FIRST in search results), L006 Lena Fischer (Lumen Retail; other: Atlas Freight). L007 Sofia Marin has the altered-selector profile (button "Start a chat", no testid). L008 Daniel Okafor has no company (sheet row 9). Also a decoy "Jana Weber".
- `demo/leads-fresh-reordered.xlsx`: Status, Role, Name, LeadID, Company; N001-N005, all with profiles.
- Stable testids: `search-input`, `search-submit`, `results`, `result-<profile-id>` (an `<a>` with `[data-field=name|headline|company|location]` children), `profile-name`, `profile-headline`, `profile-company`, `message-button`, `message-dialog`, `message-input`, `send-button`, `thread`, `msg-sent` (with `data-conversation=<profile-id>`), `conversation-<profile-id>`, `nav-messages`.

### What the executor understands (`executor.api.Run` -> `executor/run.py: RunImpl`)
`RunImpl(plan, hooks)`; extra keyword args: `drivers`, `ledger`, `workbook_path`, `pace` (s between marble move and click, default 0.25), `park_timeout` (s to wait for unanswered questions after the last row, default 300, then hand back), `recovery` (async `(node, ctx, error) -> bool`, the slot for the P1 computer-use lane). Optional hook `hooks.on_rule_used(rule)` is called if present.
- **Targets (browser):** `target.hints.testid`, then `hints.selector`, then `role` + `label` (exact match). Placeholders `{lead.<Header>}` in hints/labels/check values are filled from the record by header name. A `result-*` testid on a node after a DECIDE means "the chosen result".
- **Verbs:** `navigate` (hints.url, a constant URL slot or `node.domain`), `click`, `submit` (click target, or Enter if no target), `input`/`paste` (fill; value from `slot`), `wait` (target visible), `focus_app` and `read_field` (no-ops: the value comes from the approved record, the window is never raised), `write_field` (Excel, by header name). Nodes are routed by `app_class`: `browser` -> Playwright over CDP, `spreadsheet` -> AppleScript (openpyxl when the workbook is not open in Excel).
- **Slots:** `binding` `"Leads!header=Name"` + transform identity/first_name/lower; `constant` (value in `source`); `generated` / any GENERATE node -> `plan.drafts[record_id]`, fallback to `sop.message_template` filled by header. An empty value parks the row (`missing_input`).
- **Start of each row:** if the first browser step's target is not on the page, the executor navigates to the first browser node's `domain` (or a `navigate` node) and retries. So no `navigate` node is required.
- **DECIDE:** candidates = `candidates_from.item_selector` (default `a[data-testid^="result-"]`), fields read from `[data-field]` children (fallback: first text line = name). Name filter on `candidates_from.name_header` (default Name), then `rules`, then `learned_rules` (field = candidate data-field, value from the sheet via `value_from: "lead.company"`, op equals/contains; a rule the sheet cannot evaluate is skipped). Exactly one left: go on (Progress note "used your rule" when a learned/user rule decided). Else the row is parked: `Question(blocking=False, reason several_matches | no_match | missing_input, options=[{id=<profile id>, title, detail, matched, missed}], suggested_option_id)`; options carry evidence ticks such as `company matches` / `company differs`. If the DECIDE node is itself the click (brain's writer does this), the executor opens the chosen profile; if the next node clicks `result-*` it does that instead.
- **Answers:** `run.answer(question_id, option_id)`; `option_id` = a candidate id, or `skip` / `self` / `none` -> record goes to `handed_back_ids`. An answered row resumes right away (before the next row). `run.add_rule(node_id, rule)` takes effect for later rows and also re-checks rows still parked. Unanswered rows at the end are never guessed: `handed_back_ids`.
- **Send and verify:** a node is a send if `risk == "irreversible"` or an `expect` names testid `msg-sent`. Ledger entry `pending` is written before the click; success = a visible `msg-sent` with the draft text and the right `data-conversation`; then `Status = "Sent"` is written by header name and read back. Not verified -> `unknown_ids`, nothing written, ledger `unknown` (never resent; a re-run with the same run_id reconciles it against the conversation first). A failed Status write after a verified send still counts as verified; a re-run writes only the missing cell. Ledger: `executor/.state/ledger.json` (env `PET_LEDGER`).
- **Progress:** one per step. `screen_point` = Chrome window position (CDP `Browser.getWindowForTarget`) + element box + (outerWidth-innerWidth)/2, outerHeight-innerHeight; checked against the Quartz window list on this Mac. Emitted after the target is located and before the action. The send step is emitted once, after verification, with `verified=True`. Parked rows emit a Progress with a "parked" note.
- **Cancel / pause:** `pause()` halts between steps, `cancel()` stops; unstarted and interrupted rows -> `skipped_ids`. A verified row always gets its Status write.
- **Altered selector (L007):** the selector lane misses it, the vision lane then finds "Start a chat" with a screenshot + `decide` (see above); `recovery` stays the slot for a P1 `/act` lane.

### Needed from brain/ for the executor to work
- Browser nodes: `app_class="browser"`, `target.hints.testid` (sensor already provides it), the first browser node carries `domain="127.0.0.1:8790"`.
- Spreadsheet nodes: `app_class="spreadsheet"`; `write_field` has `field="Status"`, `slot` constant `Sent` (the executor also writes it itself if the SOP has no such node).
- Send: `risk="irreversible"` and/or `expect=[Check(target_visible, target.hints.testid="msg-sent")]`.
- GENERATE: `plan.drafts[record_id]` filled for every approved record.
- `RunPlan.source_id = "excel:leads.xlsx!Leads"` (workbook name; the file is found next to the cwd, in `demo/` or `PET_WORKBOOK_DIR`).
- When a parked row is resolved by a rule or an answer the executor only emits Progress (note "used your rule" / "you picked this profile"); there is no "question resolved" hook, so close a card when the same record's Progress arrives.

### Lanes and decide() points (Decisions API, model gpt-6-luna)
Every step runs API -> selector -> vision, observe -> act -> verify (`executor/step_loop.py`, `executor/lanes.py`, `api_lane.py`, `vision_lane.py`). `ai.llm.decide` is used in three places, each with the old behaviour as fallback when decide() fails, refuses, or answers with confidence < 0.6; BRAIN_LLM=off or no OPENAI_API_KEY means no call at all. Page text and lead values always go through `ai.guard.wrap_untrusted` (T0014) with `UNTRUSTED_RULE`.
1. **Vision element pick** (`VisionLane._pick_decide`): exact label match first (no model); otherwise a page screenshot + the numbered accessibility elements as one `Choice` (`e0..eN` + `none`). A confident pick is clicked (note "vision (decide): ..."), a confident `none` fails the lane, doubt/failure falls back to the old `ask_json` text pick, then fuzzy match. Meant to recover L007 (Sofia Marin, "Start a chat"). `VisionLane(..., decide=...)` injects a stub (tests). A native window has no element list: it needs an injected `ask_image_json` (x/y), otherwise the lane stays out.
2. **Unexpected dialog** (`VisionLane.detect_popup`, called from `step_loop.run_step`): only after a verify check failed, never on the happy path and never for an irreversible step, one `Predicate` on a screenshot (p >= 0.6). Yes: `UnexpectedScreen` (a `MissingInput` subclass) -> the row is parked with `Question.reason = "unexpected_screen"`, nothing is clicked. The composer dialog of the step is described as expected.
3. **Profile suggestion** (`executor/suggest.py`, called from `RunImpl._decide`): when a DECIDE parks on `several_matches` and the evidence ticks name no single winner, one `Choice` (profile ids + `none`) over the sheet's Name/Company/Role and the result cards sets `Question.suggested_option_id`. The user still confirms; never auto-picked. `RunImpl(decide=...)` injects a stub; one call per (record, option set) per run.
Tests: `uv run pytest executor` (decide stubbed; `executor/tests/conftest.py` sets BRAIN_LLM=off). L007 and the poisoned lead note (T0014): the guard may hold the draft back, that stays correct.

### Probe on the demo Mac (2026-12-12)
- Excel AppleScript: reading the used range and writing a cell by header name works, ~1.6 s per write incl. save, focus is not stolen (no `activate`). No permission prompt appeared (Automation for Excel was already granted). Gotchas fixed: `repeat with w in workbooks` and `back`/`tab` are reserved inside the Excel tell block.
- Chrome CDP: `demo/chrome.sh` -> `connect_over_cdp('http://127.0.0.1:9222')` works; a real run of 4 leads (Jan Weber parked, answered + rule, Lena auto-resolved, one altered profile failed) verified 3 sends and wrote 3 Status cells in real Excel.
- **Review fixes (12.12):** `PET_PARK_TIMEOUT_S` (default 30 s; 0 = wait forever) for parked rows. `RunHooks.on_question_cleared(question_id, record_id)` (optional) fires when a parked row is resolved without an answer. Ledger entries carry `source` + `record`; `Ledger.sent_elsewhere(source, record, run_id)` makes a new run skip a record any earlier run verified ("already sent in an earlier run (ledger)"), so a failed Status write can never cause a second message. `demo.reset --clean` also clears the skill store (`--keep-skills`).

## Log
- 12.12 @NoFunCode (agent): park timeout env, on_question_cleared hook, cross-run ledger skip, options-less skip/self tested, reset --clean clears skills
- 2026-12-12 @NoFunCode (agent): Decisions API wired: vision element pick (Choice + screenshot), popup Predicate after a failed verify (parks as unexpected_screen), profile suggestion; ask_image_json need obsolete
- 01:29 @NoFunCode (agent): demo/ (mock site, workbooks, chrome.sh, reset.py) and executor/ (RunImpl, drivers, ledger, rules, 39 tests) built and probed on real Chrome + Excel; see For others
- 02:40 @NoFunCode claimed: build executor/ + demo/: mock networking site, leads.xlsx, typed SOP runner with Playwright + AppleScript lanes, ledger
- 22:45 aligned unclaimed brief with T0012 v3
- 21:55 created from PLAN.md
- 12.12 done: live `uv run python -m demo.e2e` 31/31 on main 1bf500c (discovery, preflight, parked namesake, learned rule, L007 recovered via vision + Decisions API, recall on reordered sheet); Fable review applied
