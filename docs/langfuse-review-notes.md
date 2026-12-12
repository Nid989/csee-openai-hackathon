# How Langfuse caught our mistakes: review notes

_Written 2026-12-12 at the CSEE × OpenAI hackathon (Munich). These notes are for the team to review later._

These notes record how we used Langfuse traces to find out that our first demo of **Pet** did not do what we thought it did. They also cover each decision we made because of a trace.

The notes draw on these working sessions:
- **"Demo script and running application"**, with its side chats "Steps list" and "SOP code generation".
- The main **"CUA agent skills research"** session, with its side chats: the CUA HITL prototype, the prompt review, and the ambiguity test.

Every number comes from our own Langfuse project (`app`), covering everything traced from Thursday 12:00 UTC to Saturday morning. Langfuse stores times in UTC, which is one hour behind local time in Munich.

---

## 0. Context: what Pet is and what the demo does

Pet is a desktop coworker. It watches you repeat a piece of work, notices the pattern, offers to finish the rest, and then does it. It has four parts:

| Part | Folder | What it does | Uses an LLM? |
|---|---|---|---|
| Sensor | `sensor/` | Watches Chrome (Playwright on port 9222) and Excel (AppleScript about every 0.4–0.85 s, plus the clipboard) | No |
| Brain | `brain/` | Cuts activity into rounds, finds a routine after 2 matching rounds, decides when to speak up, writes the SOP | Yes: names the routine and drafts messages |
| Pet / island | `app/` | The Electron "dynamic island" under the notch: offers, preflight, questions, results | No |
| Executor | `executor/` | Runs the saved routine for the remaining rows | Classic lanes: barely. CUA lane: on every step |

**The demo task ("LinkedIn × Sheet"):** `demo/leads.xlsx` has 10 leads. For each row with an empty Status, the user:
1. copies the Name,
2. searches it on the mock site network.demo (`:8790`) in Chrome,
3. opens the right profile and sends "Hi {first name}",
4. types `Sent` into the Status column.

After the user does 2 rows by hand, Pet should offer to do the other 8. The sheet has two **namesake traps**: Jan Weber and Lena Fischer each have two matching profiles, so the agent must check the company or ask.

**How tracing is set up:**
- All product LLM calls go through `ai/llm.py`, so each call is a Langfuse `GENERATION` with model, tokens and cost.
- The brain adds spans for its stages: gate, `name-routine`, `draft-sop`, `run-skill`, and the `question:*` spans.
- It records scores: `run_success_rate`, `executor_step_failed`, `user_choice`, `message_edited`, `edit_ratio`, `secret_in_prompt`.
- The CUA prototypes add their own traces, tagged `prototype`, `cua-lane`, `hitl`, `langgraph`, the model name, `mode:` and `effort:`.

We read the traces in two ways:
- **in the Langfuse UI**: the trace tree, Timeline and Graph views, and the Session view;
- **through Claude**, which used the Langfuse CLI, the Python SDK and the Langfuse MCP server to pull traces and turn them into tables.

---

## 1. The short version

The demo ran, and the island looked great. The traces showed *how* it ran, and three things were embarrassing:
- **the "AI agent" barely used AI;**
- **the SOP we were proud of was mostly thrown away;**
- **the most expensive model call produced two strings.**

Every big change after that was a decision taken while looking at a trace, not a guess.

| # | What we believed | What the trace showed | What we changed |
|---|---|---|---|
| 1 | An AI agent does the task | 14 `run-skill` traces held **1 model call in total** (one `gpt-6-luna` vision click) | Built a CUA lane: the model works only from screenshots and acts through cua-driver |
| 2 | The learned SOP drives the run | The model rewrote all 9 steps, then code kept only the name and description | The CUA agent reads the SOP text itself as its instructions |
| 3 | Naming the routine is cheap | One call took **14.3 s, 1,094 output tokens, 80 % of the run's cost** | Marked as the first prompt to slim down |
| 4 | "Send" is a click in the browser | Send went through the **API lane** (`POST /api/send` to our own mock site) | CUA clicks Send on screen, like a person |
| 5 | A question means the user decides | The question timed out and was handed back, so no rule was saved | Questions are collected and asked at the end, one by one, in the island |
| 6 | The demo script matches reality | Daniel was messaged when he should have been flagged; success was 6 of 8 | Fixed the expectations in DEMO.md, and the CUA lane asks about missing values |
| 7 | The CUA cost is "just the model" | Screenshots drive the cost, and the history grows every step | Only the newest 3 screenshots stay in memory |
| 8 | One run = one trace | Every human answer started a new trace | A `cua-run` parent span, with `human:question i/n` spans for the waits |

---

## 2. Timeline

| When (local) | Session | What happened |
|---|---|---|
| Thu afternoon | Langfuse Agent Skill setup | The Langfuse skill was installed; separate `app` and `coding-agents` projects were set up so agent transcripts don't pollute app dashboards; the first trace was verified (T0006 / T0011) |
| Sat ~09:30 | Demo script | "Is Langfuse tracing enabled?" No: the keys had been added to `.env` after the brain started. The brain was restarted and `tracing on` confirmed |
| Sat ~09:40 | Demo script | The first fully traced demo run: session `s-8e36c846`, run `run-d5d3770c`, 4 traces, 20 steps |
| Sat ~09:45 | Demo script → "SOP code generation" | We read the `name-routine` generation and found the SOP waste (finding 2) |
| Sat ~09:50 | Demo script | "Which lane was used?" The lane table showed the model did 1 of 62 steps (finding 1) |
| Sat ~10:00 | Main session | We confirmed in the code that nothing calls Cua, and planned the CUA lane on `gpt-6.2-sol` |
| Sat ~10:40–11:10 | Main session | First CUA prototype (`cua-agent` traces), then the HITL version with questions at the end |
| Sat ~11:15–11:45 | Main + side chat | LangGraph prototype (`cua-graph` traces), the trace-shape question, the one-trace-per-run fix |
| Sat ~11:30–12:10 | Main session | The CUA lane is integrated as the default; `cua-lane` traces show it dying early; learning and sensor fixes |
| Sat ~12:40 | Side chat | Ambiguity test: blank Company and Role for the namesakes; we looked at which questions the agent asks |

---

## 3. Finding 1: we weren't really using an agent

**Where we saw it:** the Demo script session, asking "according to our traces, which lane was used for the task completion?"

**Evidence:** the `run-skill` trace records which lane ran each step. Run `run-d5d3770c` (8 leads) had 62 executed steps:

| Lane | Steps | Share | What it did |
|---|---|---|---|
| Selector (Playwright in Chrome; AppleScript for Excel) | 41 | 66 % | Read the Name, search, click Message, type the message |
| API (the mock site's own interface) | 12 | 19 % | **Send** (a direct `POST /api/send`, confirmed with `GET /api/state`) and writing "Sent" into Excel |
| CDP pick (code chooses the search result) | 6 | 10 % | Opened the profile when there was one clear match |
| **Vision (a model, `gpt-6-luna`)** | **1** | **2 %** | Sofia's "Start a chat" button, because the usual Message button was missing |
| Parked (asked the human) | 2 | 3 % | Jan and Lena: two matching profiles each |

By step of the routine:

| Step | Lane |
|---|---|
| Read Name, click search, type name | selector × 8 |
| Open the matching profile | CDP pick × 6, parked × 2 |
| Click Message | selector × 5, **vision × 1** |
| Click the message box, type | selector × 6 |
| Click Send | **API × 6** |
| Write "Sent" in Excel | **API × 6** |

Across **all 14 classic `run-skill` traces** in the project, Langfuse has exactly **one generation**.

**Why this was a problem:**
- The pitch was "an agent that finishes your repeated work". In fact it was a well-engineered script, with a model only as a last-resort fallback.
- The most important step, Send, worked only because we built the mock site's API. On a real site with no such API, the demo would have fallen back to brittle selectors.
- The vision lane clicked native apps with `CGEventPost`, which moves the user's real mouse.

**Decision:** build a **CUA lane** (Computer-Using Agent). It has:
- `gpt-6.2-sol` in a screenshot → action loop;
- actions only through **Cua Driver** (`cua-driver`), which clicks and types inside a target window in the background, without moving the user's pointer;
- no selectors and no APIs;
- the other lanes switched off by default (`PET_LANE=classic` brings them back).

---

## 4. Finding 2: the SOP was not really used, and cost the most

**Where we saw it:** the "SOP code generation" side chat, which opened trace `07b2aa5c`. It holds the `name-routine` span and the `ask_json` generation under it.

**Evidence (what the generation showed):**
- **Input:** a complete draft plan built by code (`build_plan()` in `brain/plan.py`), plus the instruction to "improve ONLY" the name, the description and the step labels.
- **Output:** all 9 steps written back. `_validate_llm_plan()` then compares them with the draft (same count, same step number, app and action), so the model *must* echo everything.
- **Then** `template_sop()` in `brain/writer.py` rebuilds the steps from the recorded events and **keeps only the name and description**. Even the improved labels ("Search field: {Name}") are replaced.
- **Cost:** 14.3 s and 1,094 output tokens on `gpt-6.2-sol`. That was about **80 % of the whole run's LLM cost** (≈ $0.016 of ≈ $0.020). It is also why the offer appeared about 15 s after the second lead, which is a long pause on stage.
- **Privacy:** the prompt promises no raw names, but the draft plan contained "Hi Anna", a real first name.
- **Guard:** the `secret_in_prompt` score fired once with the comment "email". That was the deliberately poisoned note on Sofia's row, so the guard worked. The stored trace is masked.

**Why this was a problem:**
- We were proud of "the agent learns an SOP", but the classic executor never ran the SOP. It ran a step JSON built by code, and the model's only lasting contribution was a title.
- We paid the most, in money and time, for the least valuable output.

**Decisions:**
- In the CUA lane, the **SOP text itself is the agent's instruction** (`skills/<id>/SKILL.md`, or the plan's SOP on a first run). On top of it, the run plan adds only the rows the user approved and the exact approved message for each. The `draft-sop` step has run 12 times in total, for $0.14.
- Still open: slim `name-routine` down to "return `{name, description}`", with no echoed steps.

---

## 5. Finding 3: the demo script and reality disagreed

**Where we saw it:** the Demo script session, asking "fetch the latest traces and give me a structured output of how the agent is interacting and performing the tasks".

**Evidence:** reading the spans and scores of session `s-8e36c846` against DEMO.md:

| Lead | Outcome | What the trace showed |
|---|---|---|
| L003 Jan Weber | ⚠️ handed back | Stopped at "open profile": two matches, asked, but the question timed out |
| L004 Priya Nair | ✅ | |
| L005 Tom Becker | ✅ | |
| L006 Lena Fischer | ⚠️ handed back | Needed her own question, because no rule had been saved from Jan's |
| L007 Sofia Marin | ✅ | The Message button was found by vision ("Start a chat") |
| L008 Daniel Okafor | ✅ (wrong!) | **Should have been flagged** for his missing company, but was messaged |
| L009 Mia Hartmann | ✅ | |
| L010 Noah Lindqvist | ✅ | |

Scores: `run_success_rate = 0.75`, `executor_step_failed = true` (2 rows), `user_choice = do_all`, `message_edited = false`.

**What we learned:**
- **Daniel:** the drafts were only "Hi <name>", because our hand-typed messages for leads 1–2 didn't mention a company. Nothing needed his company, so preflight had nothing to flag. The trace showed us a *design* gap, not a code bug.
- **Jan:** the question was parked and expired after `PET_PARK_TIMEOUT_S` (30 s), so no rule was saved. Langfuse holds 12 `question:several_matches` warnings in total. Interrupting the user mid-run with a 30 s timer was a bad experience.
- **Tracing had been off before this run:** the keys were added after the brain started. Without Langfuse we would not have noticed that the earlier runs left no record.

**Decision:** in the CUA lane, the agent **saves** each question (`ask_human`) and carries on with other rows. It asks all of them **at the end, one by one in the island**. The user picks an option or types an answer, and Cancel stops the run and hands control back.

---

## 6. Finding 4: what the CUA agent costs, and how memory is managed

**Where we saw it:** the main session, asking "show me the Langfuse trace when it finishes", and the side chat's questions about the graph and memory.

**Evidence:**

| Version | Traces | Model calls | Cost | Notes |
|---|---|---|---|---|
| First CUA prototype (`cua-agent`) | 3 | 100 | $2.60 | One HITL run: 55 calls, ~30.8k input / 1.4k output tokens, **≈ $1.48**, 4 min 44 s, ending in WARNING "stopped by the human" (Cancel worked) |
| LangGraph prototype (`cua-graph`) | 12 | 179 | $4.88 | Each loop: `agent` (~2.5–7 s, `cua-step-N` ≈ $0.008–0.03) → `after_agent` → `act` (~1.3–2.3 s) → `after_act` |

**What the trace made obvious:**
- **Screenshots are the cost.** Each step sent up to 3 images at high detail, and the input tokens per step rose slowly as the text history grew.
- The graph shape (agent / act / routers) was hard to read at first. Once explained, the trace became a readable step-by-step film of the agent.

**Decisions:**
- **Memory:** the full text history is kept, but only the **newest 3 screenshots** stay; older ones become placeholders (`KEEP_IMAGES=3`, `prune()`). This matches common computer-use practice (cua.ai's `only_n_most_recent_images`, and the same default elsewhere).
- **Checkpoints:** a SQLite checkpointer per run thread, so a stopped run continues with `--resume <thread>`.

---

## 7. Finding 5: one run was split across several traces

**Where we saw it:** a Langfuse screenshot in the side chat, with the question "why is this not nested into one?"

**Evidence:**
- In LangGraph, each `interrupt()` (a question for the human) ends one `graph.invoke`, and each answer resumes with a new `graph.invoke(Command(resume=…))`.
- Each invoke became its **own trace**, linked only by the session id. A run with 2 questions showed up as 3 traces.

**Decision (commit `2114cea`):**
- A `cua-run` agent span wraps the whole run loop, inside `propagate_attributes(session_id, tags, …)`.
- Every invoke, including the resumes, nests under it.
- Each wait for the human is a `human:question i/n` span, with the answer as its output, so the trace shows how long the person took.
- The run span's output holds the summary, the answers, any unasked questions, the step count and whether it was stopped, with level WARNING when stopped.

We verified the result against real Langfuse: one trace id, `cua-run` as the only root, and both invokes nested under it. The LangChain `CallbackHandler` picks up the active span with no extra wiring.

---

## 8. Finding 6: failures we would otherwise have missed

| Signal in Langfuse | Root cause | Fix |
|---|---|---|
| **83 `cua-lane` traces with 0 model calls**, 16 ERROR spans | The integrated lane died before its first screenshot: cua-driver writes screenshots into a per-run folder, and the lane never created it. The prototypes did, and the tests used a fake screen, so nobody noticed | `f239c2b`: the screen creates its own folder; new test |
| `tool:type_text`, `cua-agent` and `run-skill` ERROR: "No content produced (neither AX tree nor screenshot succeeded)" | macOS Chrome stops painting covered or background windows, so background screenshots came back blank | Demo Chrome starts with `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding` and `--disable-background-timer-throttling`; site tabs are reloaded before the agent's first look (`e20814a`) |
| `cua-agent` WARNING "stopped by the human"; `ask-human-batch` / `tool:finish` "Stopped" | The user pressed Cancel: the run stopped and the ambiguous person was **not** messaged | Kept: this is the safe outcome, and now it is visible |
| The learning capture showed 4 rounds but only 1 Excel copy, so Pet never offered | Sensor timing: a Cmd+C followed by a quick switch to Chrome was dropped, and a late copy got the wrong timestamp, which split the round | `3066c32` and `5e3c9bf` in `sensor/observer.py` (the diagnosis also used the brain log) |

---

## 9. Finding 7: the ambiguity test (what the agent asks)

**Setup:** we blanked Company and Role for L003 Jan Weber and L006 Lena Fischer, left 4 rows open, and ran the LangGraph prototype.

**Questions it asked**, saved during the run and asked at the end:

| Row | Question | Options |
|---|---|---|
| L003 Jan Weber | "The sheet has no company or role and search shows two exact matches. Which Jan Weber should receive the message?" | Kestrel Analytics — Data Engineer, Berlin / Brightwave GmbH — Head of Partnerships, Munich / Skip |
| L006 Lena Fischer | "Search shows two exact matches and the sheet has no company or role. Which Lena Fischer should receive the message?" | Atlas Freight — Fleet Analyst, Rotterdam / Lumen Retail — Customer Success Manager, Cologne / Skip |
| L001 Anna Keller | "Messages already shows outreach to Anna… count the existing outreach or send the new greeting?" | Count existing / Send new greeting / Skip |
| L002 Marco Rossi | Same, for Marco | Same |

**What it showed:**
- ✅ **It did not guess.** It explained why it was unsure, and offered each candidate with the details that tell them apart: company, role and city.
- ❌ **The Anna and Marco questions were false.** They came from a **stale** Messages page, loaded before the site was reset, which the agent never reloaded. Fix: the prompt now says "*A page you did not load yourself in this run is not evidence*", and the lane reloads the site tabs before the first look.
- ❌ **A send it could not verify.** After the answers, it really sent "Hi Jan" (the site confirms it). But the next screenshot was blank, so it could not verify the send and did not mark the row Sent. Fix: `finish` now has an `unverified` outcome, which the lane reports as **unknown**, never as handed back, so a rerun cannot message Jan twice.

---

## 10. Why Langfuse was worth it

1. **The trace was the spec check.** Every "wait, that's wrong" moment came from opening one trace and reading its actual input and output, not from reading code or trusting the demo's happy path.
2. **An agent can read it too.** Claude pulled traces with the Langfuse CLI, the SDK and MCP, and turned them into lane tables, cost breakdowns and diffs against DEMO.md within minutes. This is angle 05 of the challenge ("let an agent inspect it").
3. **Tags and sessions made versions comparable.** The classic lane, the first CUA prototype, the HITL prototype and the graph agent all sit in one project, filterable by `prototype`, `cua-lane`, `hitl`, `langgraph`, model, `mode:` and `effort:`.
4. **Cost per step turned a feeling into a number.** "The CUA lane is expensive" became "screenshots are the cost; keep 3; about $0.01–0.03 per step".
5. **Levels and status messages work as an alert list.** Filtering on WARNING and ERROR showed the dead lane (0 model calls), the blank screenshots and the human stops, without reading a single log file.
6. **Seeing the graph's shape helped us reason about the design.** The Timeline and Graph views explained LangGraph's agent → router → act loop better than the code did, and showed us the split-trace problem.

---

## 11. Totals (Thursday 12:00 UTC → Saturday morning)

| Group (root span) | Traces | Model calls | Cost |
|---|---|---|---|
| Brain LLM calls (naming, drafts, explain) | 31 | 63 (`gpt-6.2-sol`) | $0.76 |
| Classic executor (`run-skill`) | 14 | **1** (`gpt-6-luna`) | ~$0.00 |
| `draft-sop` | 12 | 12 | $0.14 |
| CUA prototype (`cua-agent`) | 3 | 100 | $2.60 |
| CUA LangGraph prototype (`cua-graph`) | 12 | 179 | $4.88 |
| Integrated CUA lane (`cua-lane`) | 83 | 0 (it died early, see finding 6) | $0 |
| **Total** | ~160 | ~355 | **≈ $8.40** |

About 2,600 observations in total.

---

## 12. Still open

- [ ] Slim the `name-routine` prompt to `{name, description}` only: faster offer, lower cost, no raw names.
- [ ] Run the full brain → CUA lane → island question → answer → done path live once. It is blocked on macOS Accessibility permission for the e2e script's `osascript` keystrokes.
- [ ] Add scores to the CUA lane (`rows_sent`, `questions_asked`, `unverified`, `stopped_by_human`, cost per row), so runs can be compared on a dashboard and not only by reading traces.
- [ ] Turn the ambiguity test into a small Langfuse dataset (namesakes with and without company, stale page, blank screenshot), so prompt changes can be checked against it.
- [ ] Add a Langfuse alert for "a `cua-lane` trace with 0 generations", so a dead lane is caught at once.

---

## 13. Trace references (evidence)

Pulled from Langfuse on 2026-12-12 at 17:20 UTC. Full evidence with numbers, scores and links: [`evals/evidence/`](../evals/evidence/) (E1 = before/after, E2 = failures caught, E3 = cost and HITL).
Link pattern: `https://cloud.langfuse.com/project/cmxj89pmz00uzad0e315166kd/traces/<trace id>`.

| Finding | Before (trace) | After / fix (trace) | File |
|---|---|---|---|
| 1. Not really an agent | `188eff94a472c834e88f79fb6a513aad` run-skill, run-d5d3770c: 62 steps, 1 model call, 6/8 | `888b0efe69becaa40e128d9dca838e7a` run-skill → cua-lane, run-d27b79a3: 122 model calls, **8/8, 0 handed back** | E1 |
| 2. SOP thrown away, most expensive call | `07b2aa5c8688f24913d5b3bb8e556dfd` `name-routine` → `ask_json`: 1,094 output tokens, $0.0163, 14.3 s | CUA lane reads the SOP text itself (`bf2e83b90c381a5f53c69bfd94871025` cua-agent input = SOP) | E1 |
| 3. Demo script vs reality | session `s-8e36c846`, explain-run `25947e482532b0b4765c82dc1626690e` (run_success_rate 0.75) | session `s-e93e7b4b`, explain-run `1e0d0168b72b8262f03fa257cf2b5607` (1.0) | E1 |
| 4. Cost of CUA | `bf2e83b90c381a5f53c69bfd94871025` HITL prototype, 55 calls, $1.48 | `888b0efe…` step 1 → 122: images stay at 5, input tokens 5.7k → 26k | E3 |
| 5. One run split across traces | session `cua-graph-111417-34932c` (5 root traces) | `12a3601457759a3775d6be93804970f3` nest check; `048be9c3896a444d2b6fa48f90918d60` one `cua-run`, 372 observations | E2 |
| 6. Blank screenshots | `b1417f8e115176fdae995490a5792d94`, `68b8b3a0870a37f54d72d520c22a22eb` (ERROR "No content produced") | `888b0efe…` 0 ERROR observations (commit `e20814a`) | E2 |
| 6. Dead CUA lane | 83 `cua-lane` root traces with 0 generations | `888b0efe…` (commit `f239c2b`) | E2 |
| 6. Stopped by the human | `bf2e83b90c381a5f53c69bfd94871025` WARNING "stopped by the human" | kept (safe outcome) | E2 |
| 7. Ambiguity test | session `cua-graph-113930-92e1bc`: `332ad8a2…`, `9ac1cb1b…`, `50091482…` (4 questions, 2 false from a stale page) | `048be9c3…`: no false questions, L001/L002 left unchanged | E3 |

### Two new findings from this pass
- **Text history is the new cost driver.** Screenshot pruning works: at most 5 images per prompt, with 118 placeholders by step 122. But the text history keeps growing, so step 122 costs 4.7× step 1. The integrated lane needed 122 steps ($5.50, $0.69 per row) for the same 8 rows that the graph prototype did in 74 steps ($2.56, $0.32 per row). Next: compare the two traces step by step, and trim the text history the way we trim images.
- **`secret_in_prompt` = true (`card_number`) on 3 `explain-run` traces:** `351047b5b7ae5f40bc71713c098da9f8`, `3224e09ecebd…`, `75a2839a45a6…`. A true outside `draft-messages` is a finding (evals/README.md). It is probably a false positive from a run of digits, but still unchecked.
