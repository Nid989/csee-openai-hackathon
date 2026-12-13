# Code review handover (living doc)

Owner: @Duysburg. Started 2026-12-13 10:58 CET. Last update: **2026-12-13 11:35 CET**.

What this is: the findings of two multi-agent code reviews on 2026-12-13, what is fixed, what is open, and the decisions only the lead can make. Any account or agent can pick it up from here.

**How to work with it**
1. `git pull --rebase`, then read this file top to bottom.
2. Take an open item: write your handle and the time in its Status (`in progress @you 12:10`), commit, push.
3. When done: Status = `fixed <commit>`, add a line to the Log at the bottom with date and time (CET).
4. Answer a decision: write the answer and date in the Decisions table. The lead's rule: **the docs follow the app**, never the other way round.

---

## 1. What is built now (code at `a413cee`, 2026-12-13 11:30)

The demo we run is `demo/start_both_demo.sh` (env `PET_RECOGNISER=model PET_FORECAST=0 PET_WORKBOOK=applicants.xlsx`).

1. **Setup:** stops old brain, pet and agents; empties the ERP (:8792); copies 6 PDFs to `~/Desktop/Invoices`; resets recruit.demo (:8793) with 4 "Not contacted" people in `demo/applicants.xlsx`; opens Chrome, Finder, Excel; starts pet and brain.
2. **Recognition** (`brain/workflow_watch.py`, `brain/workflow_model.py`): every 0.5 s the brain reads the front app, the PDF/Excel name and every Chrome page (CDP :9222). A probability model scores the 12 workflows in `recipes/workflows/`. `gpt-6-luna` is asked once per new PDF and once per new form screen. The sensors (`sensor/`) do **not** feed recognition; they only send traces to Langfuse.
3. **Unsure:** the ear shows marble ×N; the list shows the top 3 workflows plus a search (`brain/search.py`).
4. **Offer:** one workflow at ≥ 95 % with its steps in order (HR outreach: 90 % after one Connect by hand). Choices: Do for me, X (opens the list of the 2 best others), Never, steer field (`brain/workflow_steer.py`). A workflow without an agent gets "I can't do this one yet / Show me once".
5. **Do for me:** a CUA agent subprocess (`executor/prototype_cua_invoices.py` or `executor/prototype_cua_hr_outreach.py`, model `gpt-6.2-sol`, screenshots + cua-driver). Agent questions get an automatic "leave it" (no question reaches the pet). Esc is the emergency stop (`75211f2`).
6. **After a run:** result for 6 s, then back to watching; recognition restarts from zero with 15 s quiet.
7. **Also live:** the older ERP check (`brain/server.py` `_check_erp_app`): with the ERP in front it offers "Book the N unbooked invoices?" and books through the ERP API (not on screen).

**Built but off in this demo:** HR forecast (T0030, `PET_FORECAST=0`), routine learning and recall (`PET_LEARNING=0`), `review/` pipeline, older lanes (`executor/cua_lane.py`, `vision_lane.py`, `run.py`).

**Checks at 11:30:** Python 546 passed; app typecheck green, 32 app tests green; `ruff check` green; `ruff format --check` red (90 files, reformat planned after the presentation).

---

## 2. Findings and status

Severity: **A** = can break the live demo, **B** = visible or wrong but survivable, **C** = cleanup.

### Fixed today

| # | Finding | Status |
|---|---|---|
| F1 | Old CUA agent not stopped by invoice/HR scripts | fixed `86a0409` |
| F2 | Script wait loops hang forever; `setup.sh` missed `demo/erp` | fixed `86a0409` |
| F3 | `start_hr_demo.sh` lacked `PET_FORECAST=0` | fixed `86a0409` |
| F4 | Two offer engines on screen at once (ERP check vs recogniser) | fixed `af67f0b` (one card at a time) — see F20 for what is left |
| F5 | Recogniser dies silently on an exception | fixed `af67f0b` |
| F6 | `cancel_run` KeyError while the agent starts | fixed `af67f0b` |
| F7 | List after X showed 0 % | fixed `af67f0b` |
| F8 | Pet stayed "working" after a takeover (`preparing`) | fixed `af67f0b` |
| F9 | ERP check re-offered the same invoice every 1.5 s | fixed `d50be07` |
| F10 | ERP check offered a set where every invoice is flagged | fixed `75211f2` (the `d50be07` guard never fired: flagged invoices still get drafts) |
| F11 | Esc during an agent run stopped it silently | fixed `75211f2` (Esc = emergency stop, the ear says so) |
| F12 | Vault tabs in the browser reached Langfuse via AX sensor and frames | fixed `19e0cf9` |
| F13 | `ruff check` red | fixed `10cd879` |
| F14 | README, DEMO.md, storyline described the old leads flow | fixed `a413cee` (re-check against §1) |

### Open: bugs (no decision needed)

| # | Sev | Finding | Where | Status |
|---|---|---|---|---|
| F20 | A | A reconnect or demo restart clears the recogniser's offer but not the ERP check's own `self.offer` / done-run; `other_busy` then mutes the recogniser for the session. Race: both engines check, then await, then set their offer, so one card can still replace the other. `pick` ignores `other_busy`. | `brain/server.py` handler, `_demo_restart`, `_check_erp_app`; `brain/workflow_watch.py` `_offer`, `pick` | in progress, Claude session "code bugs" on @Duysburg's Mac 11:30 |
| F21 | A | Agent crash (step limit, API error, driver timeout, bad JSON) gives no `@@ end` line: pet shows 0/0/0, HR sheet stays "Not contacted". Only Stop and Ctrl-C are caught. | `executor/prototype_cua_invoices.py:503`, `executor/prototype_cua_hr_outreach.py:279` | in progress, same session |
| F22 | A | A malformed `@@` line ends supervision but the agent process keeps running. Early Stop has no 8 s terminate fallback. | `brain/recipe_live.py:350, 338` | in progress, same session |
| F23 | B | After Stop the result can be lost: agents flush Langfuse before they send the end line; the hard kill comes 8 s after Stop. | both `prototype_cua_*.py`, end of `main` | in progress, same session |
| F24 | B | No Stop while the agent starts: card shows a spinner, no X/Stop for several seconds. Busy copy "Drafting 1 messages… nothing is sent yet" is wrong for an agent run. | `app/.../Overlay.tsx:175`, `OfferCard.tsx:77-78` | open (check `75211f2`: Esc may cover part) |
| F25 | B | X on the ERP card ("show the others") opens no list and leaves the pet grey (`pet:muted`, no `watch:state` when the mute ends). | `brain/server.py:1081`, `state.ts:140` | in progress, same session |
| F26 | B | A wrong booking shows as success: the invoice agent's `check()` result is only printed. | `executor/prototype_cua_invoices.py:514`, `brain/recipe_live.py:388` | in progress, same session |
| F27 | B | Card copy: every offer says "1 left" (`eligibleCount` hard-coded 1); recogniser offers say "from your recording". | `brain/workflow_watch.py:426`, `OfferCard.tsx:67,73` | open |
| F28 | B | ERP card count includes the unbookable INV-77031. | `brain/server.py` `_check_erp_app` (`n = len(records)`) | in progress, same session |
| F29 | B | Invoice agent cannot pick the second "Nordlicht GmbH": `choose` matches option text, both twins share it. Demo works only because invoice 04 is V-104's. | `executor/prototype_cua_invoices.py:356` | open |
| F30 | B | After the 6 s result hold, `watch:state {watching: true}` is sent even if Assist me was turned off. | `brain/workflow_watch.py:446` | open |
| F31 | B | Two steers before the first model call returns: the second one's words are dropped. | `brain/workflow_watch.py:436` | open |
| F32 | B | HR: values for the sheet read 1.5 s after Connect can be empty (sheet sync ~1 s); Last contact / Notes then not written. | `executor/prototype_cua_hr_outreach.py:185` | open |
| F33 | B | Steered runs: brain sends `steered-i` step ids, agents report their own, so the step list never advances. | `brain/workflow_watch.py:474` | open |
| F34 | B | Fresh clone: nothing installs or checks `cua-driver`, Accessibility or Screen Recording; the agent fails on "yes". | `setup.sh`, `executor/cua_agent.py:66` | open |
| F35 | B | Invoice folder differs: ERP check reads `PET_INVOICES` (repo `demo/invoices`), recogniser and agent read `INVOICES_DIR` (`~/Desktop/Invoices`); `demo/invoices/status.json` is never reset. | `brain/server.py:256`, `brain/workflow_watch.py:45` | open |
| F36 | B | `luna_model()` swaps `LLM_MODEL` process-wide while a forecast runs in another thread. | `review/_llm.py:23` | open |
| F37 | C | Brain port race on restart (`pkill; sleep 1`); reset `curl` without `-f`; `next dev` first page compile stalls on stage. | `demo/start_*.sh` | open |
| F38 | C | Evals: `evals.trace_shape` times out without `PET_LEARNING=1`; `run_experiment.py` model default ignored when `.env` sets `LLM_MODEL`; evals still measure the old sales prompt. | `evals/` | open |
| F39 | C | Dead code: review card, `cua:result` card, Apps/Routines/Start tab plumbing, `pet:get` IPC, `Brain.restart()`, `settings-*` previews, `executor/.gitignore` ignores the two live agent files, recipe `sop_ref` points to a missing file. | app, executor, recipes | open (cleanup after the presentation) |
| F40 | C | `ruff format --check` red (90 files). | repo | open, planned after the presentation |

### Open: privacy and safety (name honestly in the pitch if not fixed)

| # | Finding | Where |
|---|---|---|
| P1 | Vault fix gaps: frame grab runs later (tab may have switched to the vault); click label not checked; `chrome-extension://` popups and other vaults (LastPass, Dashlane, Proton Pass, `com.apple.SecurityAgent`) not listed. | `sensor/frames.py`, `sensor/deny.py` |
| P2 | Connect guard fails open when the click point is unknown; keyboard Tab + Return skips it. | `executor/cua_connect.py:171`, HR agent :172 |
| P3 | E-mails and phone numbers reach OpenAI (`wrap_untrusted` does not strip them; 99 forecast prompts). Raw sheet cells go unescaped into CUA instructions. | `ai/guard.py:107`, `executor/cua_lane.py:104` |
| P4 | Screenshots (applicant notes, IBANs) uploaded to Langfuse several times per step (OpenAI wrapper + LangGraph CallbackHandler). | `executor/cua_agent.py:287`, both prototypes |
| P5 | CUA agent has its own OpenAI client with `gpt-6.2-sol` hard-coded, outside `ai/llm.py` (AGENTS.md rule). | `executor/cua_agent.py:34, 287` |
| P6 | Payment method / IBAN in the ERP and Excel cells are guarded only by the prompt, not by code. | both prototypes |

---

## 3. Decisions for the lead

Write the answer and the date in the last column. Until answered, agents leave the code as it is.

| # | Question | Options | Recommendation | Answer (date) |
|---|---|---|---|---|
| D1 | Keep the old ERP check next to the recogniser in the model demo? It books by API, competes for the card, can appear at demo start. | keep / off when `PET_RECOGNISER=model` / remove | off when `PET_RECOGNISER=model` | |
| D2 | What does X mean? Code: the same workflow can be offered again at once; the list after X stays frozen until the next offer. PROGRESS 12-12 says "not again this session". | blocked for the session / blocked until one round by hand / no block; list expires after N s or on a new candidate | blocked until one round by hand; list expires on a new live candidate | |
| D3 | Should the maybe list open by itself on every 5 % change, also after "Show me once"? | always / only after X / never (ear ×N only) | only after X | |
| D4 | "Show me once… I'll learn the steps" promises learning that does not happen (`PET_LEARNING=0`). | change copy / turn learning on for that run | change copy | |
| D5 | Agent questions get an automatic "leave it". Intended, or should they come back to the pet? | keep auto / ask in the pet | keep auto for the demo, say so in the docs | |
| D6 | HR agent writes Excel only at the end. Per person instead? | end / per person / code writes at end | code writes at end (`allow_excel`) | |
| D7 | Lock payment fields and Excel cells in code, like Connect? | yes / prompt only | yes, after the presentation | |
| D8 | Screenshots to the Langfuse cloud: keep, reduce (drop CallbackHandler), or off? | keep / reduce / off | reduce | |
| D9 | Should the pet show the invoice agent's own check verdict (wrong booking ≠ success)? | yes / no | yes | |
| D10 | Injection PDFs 07/08: offline Langfuse story only, never live? | offline only / live | offline only | |
| D11 | Stage: mirrored display? By-hand invoice always 01, 03 or 04 (05 has no total)? Warm up ERP pages or `next build`? | — | mirrored; 01; warm up with curl | |
| D12 | Core story = "watch, then offer exactly one workflow at 95 %"; ERP check, forecast, learning = legacy to switch off? | yes / no | yes | |
| D13 | One yes covers the whole batch, also leftovers from a stopped run. OK? | yes / only this round | only this round | |

---

## 4. Docs that may still differ from the app

`a413cee` updated README, DEMO.md and the storyline. Still to check against §1 (docs follow the app):

- `docs/handoff.md`: "at most 2 workflows" (list shows 3); "the pet asks" (auto "leave it"); "sensors feed recognition" (they feed Langfuse only); `user_choice` score (none written for recogniser offers); the live ERP check is not mentioned; `cua_lane.py` / `report_unsure` named (takeover is `prototype_cua_*`, tool is `ask_human`); "Show me once starts learning" (only logs).
- `docs/demo-video-storyline.md`: re-check the invoice beat (offer comes during the first invoice) and the HR beat (outreach, not forecast).

---

## Log (CET, newest last)

- 2026-12-13 10:58 — First review: 4 agents (brain, app, executor/sensor/ai, demo). Python 539 passed, app tests green, typecheck briefly red from a mid-edit of `Overlay.tsx`.
- 2026-12-13 11:07 — Must-do list for the presentation agreed: freeze, scripts, demo bugs, vault deny list, CI, rehearsal. Steps 4–5 (cut features to fit docs) dropped: docs follow the app.
- 2026-12-13 11:15 — `19e0cf9` vault tabs, `10cd879` ruff check green.
- 2026-12-13 11:16 — `86a0409` scripts, `af67f0b` brain/app fixes.
- 2026-12-13 11:18 — `d50be07` ERP re-offer. All pushed.
- 2026-12-13 11:20 — Second review: 5 agents (flow, brain, app, executor, demo) at `d50be07`.
- 2026-12-13 11:28 — `75211f2` ERP all-flagged guard really works now; Esc is the emergency stop.
- 2026-12-13 11:30 — `a413cee` README, DEMO, storyline follow `start_both_demo.sh`; `.vite` ignored.
- 2026-12-13 11:30 — Claude session "code bugs" on @Duysburg's Mac fixing F20–F23, F25, F26, F28 (uncommitted at 11:35).
- 2026-12-13 11:35 — This handover doc created.
