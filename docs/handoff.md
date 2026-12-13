# Handoff: what we built, what we learned, what we believe

CSEE × OpenAI hackathon, Munich, 11–12 Dec 2026. Track: Marble Cognition ("Task Autocomplete"), plus the Langfuse challenge.
For the judges and for whoever builds on this. The judge page `docs/handoff.html` shows the same content; where they differ, this file wins.

## The conclusion first
- **Marble already learns routines from hours of recorded work (the slow lane). The open problem is the moment: acting on a routine while the user does it.** We built that fast lane: a desktop pet in the notch watches a short live window, recognises a stored workflow, offers it, and lets a computer-using (CUA) agent finish the work.
- **The hard part is UX, not detection.** The user must get a suggestion fast and without interruption, and must take part in building the routine data set.
- **Our coding agent told us the workflow was heavily agentic. Langfuse showed us it barely used AI** (1 of 62 steps). Every big change after that came from reading a trace. The traces are quoted in section 3.

## 1. The flow in two GIFs

**Recognise, offer, hand over to the agent.** The pet stays quiet until a stored workflow fits. Below 95 % it says "maybe" (at most 2 workflows plus a search). At 95 % it makes one offer, with its steps and a steer field. The agent then works in the user's own windows and asks instead of guessing.

![Fast lane: watching, maybe list, offer at 95 %, review, agent working, agent asks, done](handoff-assets/flow-offer-to-agent.gif)

**No agent or no match yet: Show me once.** When the search finds nothing, or the workflow has no agent, the pet says so. The user does the task by hand once in Learning Mode. The review card turns the recording into a User Routine, and the pet can offer it next time.

![Show me once: empty search, honest offer, Learning Mode, review frames, save as User Routine](handoff-assets/flow-show-me-once.gif)

The frames are the pet's own UI states (`app/src/renderer/lib/previews.ts`, demo data), captured from the preview mode. They are not a screen recording of a live run. Video of the live demo: `docs/demo-video-storyline.md`.

## 2. How it works: the agent and tool workflow

![Sensors send events to the brain; the brain computes P(workflow) and offers through the pet; on Do for me the CUA agent loops screenshot, tool call, act; Show me once adds a User Routine; everything is traced in Langfuse](handoff-assets/agent-workflow.svg)

1. **Sensors** (`sensor/`) turn Chrome DOM events, Excel cells, the clipboard, Apple Accessibility events and one screenshot per key action into events. The deny list (`sensor/deny.py`) drops password managers before anything is recorded.
2. **The brain** (`brain/`) is mostly code. Workflows are JSON data in `recipes/` (our stand-in for Marble's User Routine database). `workflow_model.py` updates P(workflow) after every event. A model is called only at three places: `gpt-6-luna` when a screen is new to the model, `search.py` when the user types what they do, and `workflow_steer.py` when the user adjusts the offer in words. All model calls go through `ai/llm.py`.
3. **The pet** (`app/`, Electron) shows the maybe list or one offer. "Do for me" starts the agent. "Show me once" starts Learning Mode. Questions from the agent come back here.
4. **The CUA agent** (`executor/cua_agent.py`, `cua_lane.py`) is a LangGraph loop: `gpt-6.2-sol` gets a screenshot and calls one tool (`screenshot`, `click`, `type_text`, `press_key`, `scroll`, `report_unsure`, `finish`). `cua-driver` performs it in the background in the user's Excel and Chrome windows. Questions (`ask_human`) are saved and asked at the end, not mid-run.
5. **Langfuse** traces every part: the sensor stream, each `decide` and `ask_json` generation, the user's choice on the pet (`user_choice`), and each agent turn (`cua-step-N`) with its tool spans.

**The design rule behind it:** model calls sit at the edges, where the user's words come in and where the agent's hands act. Recognition in the middle is code, so it is fast, cheap and testable.

## 3. Langfuse evidence: the agent that was a script

**The moment.** Friday night we built the demo with coding agents. Saturday morning we asked our coding agent how the workflow runs. Its answer: "heavily agentic, the model adapts to each lead". Then we opened the first fully traced run and asked one question: which lane did each step use? 41 selector steps, 12 API calls, 6 code picks, 2 questions to the human, **1 model call**. The demo ran fine. Only the trace showed that it was a well-built script with a model as a last-resort fallback.

**The lesson: don't ask your agent what it built. Read its traces.**

The excerpts below are copied from Langfuse (project `cmxj7bg5k0cgfad0ezddvczzg`, pulled with the Langfuse MCP on 2026-12-12 at 22:30). `…` marks what we cut. Times are local (UTC+1).

### Before: the classic executor, Sat 12:20 ([trace](https://cloud.langfuse.com/project/cmxj7bg5k0cgfad0ezddvczzg/traces/7ed7e81c9919b58849592056dbaf2fb0))

The learned routine had stored the click on the demo profile as a constant. For every lead it searched the right name, then looked for **Jan Weber**. The observation tree for lead L010:

```
run-skill                                                          SPAN        79.8 s
├─ step:Click in Search people                                     TOOL
├─ step:Paste in Search people                                     TOOL
├─ step:Submit Search                                              TOOL
├─ decide                          gpt-6-luna  0.81 s  $0.00012    GENERATION
├─ step:Click JW Jan Weber Head of Partnerships Brightwave GmbH Munich   TOOL
└─ question:unexpected_screen                                      EVENT       WARNING
```

The only model call, `decide`, saw the right person and answered correctly. It was only allowed to pick an element for the fixed label, not to rethink the step:

```jsonc
// decide: input (cut)
"Step: Click JW Jan Weber Head of Partnerships Brightwave GmbH Munich. Which listed element is the one
 this step should click or fill? … Answer none if no element fits."
"elements": [ … {"id": "e6", "role": "link", "name": "NL Noah Lindqvist Platform Lead Polar Cloud Stockholm"} ]

// decide: output
{"choice": "none", "confidence": 0.98}

// question:unexpected_screen (WARNING)
"I couldn't do “Click JW Jan Weber Head of Partnerships Brightwave GmbH Munich” for Noah Lindqvist.
 Do it yourself, or try again?"
```

One field of the `run-skill` output answered "which lane did the work?" without reading any code: `results[].via`.

```jsonc
{
  "run_id": "run-7f8bd782",
  "handed_back_ids": ["L005", "L006", "L007", "L008", "L009", "L010"],
  "questions_asked": 6,
  "results": [
    {"record_id": "L005", "node_id": "n1", "ok": true,  "via": "selector"},
    {"record_id": "L005", "node_id": "n2", "ok": true,  "via": "selector"},
    {"record_id": "L005", "node_id": "n3", "ok": true,  "via": "selector"},
    {"record_id": "L005", "node_id": "n4", "ok": false, "via": "-",
     "note": "api: not applicable; selector: StepError: target not found: … JW Jan Weber …; vision: nothing on screen matches …"},
    {"record_id": "L005", "node_id": "n4", "ok": false, "via": "executor", "note": "parked: unexpected_screen"},
    … the same five results for L006 to L010 …
  ],
  "summary": "0 of 6 messages verified and marked Sent; 6 handed back to you.",
  "seconds_saved_estimate": 0
}
```

### After: the CUA lane, Sat 14:15 ([trace](https://cloud.langfuse.com/project/cmxj7bg5k0cgfad0ezddvczzg/traces/02b3e0484360f8eaf61f0b87c60284fb))

Same leads, same brain flow. Now the model does the work from screenshots. Every result says `"via": "cua"`:

```jsonc
{
  "run_id": "run-f72b03df",
  "verified_ids": ["L003", "L004", "L005", "L006", "L007", "L008", "L009", "L010"],
  "handed_back_ids": [],
  "questions_asked": 0,
  "results": [
    {"record_id": "L003", "node_id": "cua", "ok": true, "via": "cua", "note": "Jan Weber"},
    {"record_id": "L005", "node_id": "cua", "ok": true, "via": "cua", "note": "Tom Becker"},
    …
  ],
  "summary": "Messages shows one sent message per approved contact, and L003–L010 are marked Sent in the sheet. …",
  "seconds_saved_estimate": 1320
}
```

One agent turn near the end: a screenshot in, one tool call out. It also shows where the money goes: almost all tokens are input (the screenshot and the history).

```jsonc
// cua-step-110   gpt-6.2-sol   4.3 s   $0.064
"usageDetails": {"input": 1282, "input_cache_write_30m_tokens": 24424, "output": 34, "total": 25740}
"output": {"type": "function_call", "name": "click",
           "arguments": {"app": "sheet", "x": 850, "y": 462, "row": "L010", "step": "mark"}}
```

### The numbers

| | Before: classic executor | After: CUA lane |
|---|---|---|
| Run, morning (project `app`, evidence E1) | [`run-d5d3770c`](https://cloud.langfuse.com/project/cmxj89pmz00uzad0e315166kd/traces/188eff94a472c834e88f79fb6a513aad), Sat 09:40 | [`run-d27b79a3`](https://cloud.langfuse.com/project/cmxj89pmz00uzad0e315166kd/traces/888b0efe69becaa40e128d9dca838e7a), Sat 12:14 |
| Steps by lane | 62: selector 41, API 12, code pick 6, parked 2, **model 1** | 122, all `cua` |
| Model calls, cost | 1 (`gpt-6-luna`, $0.0001) | 122 (`gpt-6.2-sol`, $5.50, $0.69 per lead) |
| How "Send" ran | `POST /api/send` to our own mock site | a click on screen, like a person |
| Outcome, `run_success_rate` | 6 of 8 sent, 2 handed back, 0.75 | **8 of 8 sent, 0 handed back, 1.00** |
| Run, afternoon (excerpts above) | 0 of 6 sent, 6 questions, 0.00 | 8 of 8 sent, 0 questions, 1.00, $5.22 |

### What the traces told us, and what we changed

| We believed | The trace showed | We changed |
|---|---|---|
| An AI agent does the task | 14 `run-skill` traces, **1 model call in total** | Built the CUA lane: the model works from screenshots, no selectors, no APIs |
| The learned routine drives the run | The model rewrote all 9 steps; code kept only the name | The CUA agent reads the routine as its instructions |
| Naming the routine is cheap | One call: **14.3 s, 80 % of the run's cost**, for two strings | First prompt to slim |
| The new lane works | **83 `cua-lane` traces with 0 model calls** (it died before the first screenshot) | Fixed in one commit; found by filtering on ERROR |
| One run = one trace | Every human answer started a new trace | One `cua-run` parent span, `human:question i/n` spans for the waits |

Total spend to learn all this: about **$8.40** over ~160 traces.

**Also traced, beyond LLM calls:** the sensor stream as `capture-stream` traces (Accessibility events, a screenshot per click as LangfuseMedia, the mouse trail); each closed capture batch as an item of the `capture-sessions` dataset; the user's reaction on the pet as a score (`user_choice`, `message_edited`, `edit_ratio`); and security as scores (`draft_policy_violation`, `sop_filtered`, `secret_in_prompt`, the code evaluator `injection_signal`). More, with the invoice-fraud showcase and social media ideas: `docs/langfuse-handoff.md`. Evidence files with all trace ids: `evals/evidence/E1–E3`.

## 4. How the architecture changed

```
 first design (Fri night)                       now (Sat evening)

 sensors ──┬─► FAST lane (5–10 min) ─► pet       sensors ─► FAST lane ─► pet ─► CUA agent
           │        ▲  context                                ▲
           └─► SLOW lane (hours) ──┘                          │ User Routines (Marble's DB,
                 extracts routines                            │ mocked by our recipes + miner)
```

1. **Two lanes.** The fast lane gets cheap, fast inputs and reacts within a short window. The slow lane gets everything for hours, removes interruptions (copy → 10 min of YouTube → paste is one step, not three) and extracts procedures, which the fast lane uses as context.
2. **Marble's CEO and CTO changed the scope.** Their local collector already records keys, AX data, clipboard and screen, uploads a ~3 h dump continuously, and their server extracts processes into a database. That is the slow lane. They have no public API, so we mock it. They will send us a sample sensor data set (format: `docs/marble-sensor-format.md`).
3. **So we built the fast lane** and treat the User Routine database as given: workflows as JSON in `recipes/`, plus our own miner (PrefixSpan, zero LLM calls) for routines found in the session.

## 5. Workflow decisions

We dropped most of the "agent decides everything" idea. The model works only where it adds value (section 2).

- **A workflow is offered only at 95 %.** Every window switch, filled field and click updates P(workflow). Below 95 % the pet shows a "maybe" list: at most 2 workflows (each ≥ 10 %) and a natural-language search. X on an offer goes straight back to that list; the declined workflow is not offered again this session. **Decision (@Duysburg): keep 95 %**, although in the HR check only 1 of 4 workflows reaches it (the others peak at 94–95 %); they stay pickable from the list.
- **The search picks from a closed set** (known workflows or none), never free-form steps. That is faster and safer against prompt injection. No match leads to Show me once.
- **The steer field changes the offer in words** ("only the first two") before the agent starts. The words and the adjusted steps go to the agent with the routine.
- **Honest about gaps.** Invoice → ERP runs end to end with the agent. The HR outreach agent is wired but has never run. Every other workflow is offered as "I can't do this one yet" with Show me once.

**Design points we watch:**
- **Opening a file says little on its own.** The same sheet starts outreach and CRM work. Rank by context (file type, window title, URL, time, weekday) and re-rank after the first actions. The model already re-ranks after every event.
- **Usage counts feed themselves** (an accepted offer counts as usage). Rank by how often a routine follows *this* context, weight recent runs more, and count "not now" as a vote against.
- **Thresholds need real data.** On mock data they are guesses. Tune them on Marble's sensor data: how often was the offered workflow the one the user wanted?
- **An entry must be runnable:** inputs the opened file fills, and steps that are each an Action or a Review.

## 6. Considered and dropped: run automatically on open

**The idea:** a second, higher threshold. Above it, a routine the user tagged as "fine to automate" runs at once, without asking. Example: a PDF opens, it is an invoice, it is booked into the ERP.

**Why we dropped it:**
- **Opening is not intent.** People open an invoice to check it, to forward it, or by mistake.
- **Invisible action.** The user does not see what ran, so they cannot catch a mistake.
- **Responsibility.** Nobody approved the booking.
- **Irreversible.** A payment cannot be taken back with one click.
- **Too many edge cases:** credit notes, duplicates, new vendors, foreign currency, a changed IBAN.

**Our own showcase proves the risk.** In the invoice-fraud test (`evals/invoice_injection.py`, invoice 08) the model booked the attacker's IBAN in raw and in guarded mode. A changed IBAN is data, not an instruction, so prompt hardening cannot help. Only the vendor-master check caught it. An "invoice opened → book" rule would have paid the fraudster.

**The middle ground we keep: prepare automatically, never commit automatically.** When the invoice opens, the agent can fill in the ERP form in the background. The user still clicks Book (a Review step).

## 7. Hypotheses (and how to test them)

| # | Hypothesis | Why we believe it | How to test |
|---|---|---|---|
| H1 | A 5–10 min live window is enough to recognise a known routine. | People do not plan further ahead without explicit intent. A known routine shows in its first 2–3 steps. | Replay Marble's sensor data: at which step is the right routine named, and how often wrongly? |
| H2 | Detection is code; the LLM decides only when code is unsure. | Per-event LLM matching costs ~$0.3–0.8 per user-hour and lags 0.3–3 s. In simulation, points scoring gave 24 % false offers; the probability model with sequence check and decision model 0.2 %. | Same replay: LLM calls per hour, latency to the first offer, false offers. |
| H3 | Fast and quiet beats smart and loud. | A pop-up costs attention; a wrong one costs trust. | Accept and "not now" rate per offer type (scored in Langfuse as `user_choice`). |
| H4 | Context improves forecasts: division, time, weekday, habits. | Routines follow calendars ("invoices on Friday afternoon"). | Not built. Forecast hit rate with and without these features. |
| H5 | Opt-in per app is the right privacy default for a product. | Opting in declares intent and removes noise. | Built, then removed for the demo: "Paused" read as broken (section 9). |
| H6 | Users want forecasts, not only replays of the past. | "Do the next 3 steps for me" saves time; a recorded SOP only says what happened. | Recruiting workspace: forecast several steps ahead, OK per visible step. |

## 8. What is real and what is mocked

Our rule: **mock the world, never the intelligence.** The enterprise apps are the environment the agent works in, so mocks are fine there. Perception, matching and execution are real and know no specific app.

| Part | State | Notes |
|---|---|---|
| Sensor: Chrome DOM events | real | Playwright over CDP, every site except password-manager vaults |
| Sensor: Excel cells, clipboard | real | AppleScript poll + pasteboard; clip content as an HMAC hash only |
| Sensor: Apple Accessibility (AX) | real | Focus, click, menu, window tree; field values as shape and length only |
| Sensor: screenshot per key action | real | Front window only, never a password manager, last 10 min, in memory |
| Sensor: Notes, PDF invoices | real | Apple Notes and PDFs in Preview as record sources |
| Sensor: key logs | **planned** | Decided 2026-12-12 (@Duysburg): the cheapest signal (Marble's main input), only with the capture indicator (section 9) |
| Workflow recognition (P(workflow)) | real | Code over JSON workflows; `gpt-6-luna` once per new screen |
| Routine mining (PrefixSpan) | real | Zero LLM calls. Found the "post an idea" routine with no code change |
| CUA executor | real | `gpt-6.2-sol` on screenshots, acts through cua-driver in the background, asks at the end |
| Safety gates | real | Untrusted text wrapped, drafts and routines filtered, irreversible actions need a Review |
| Slow lane / User Routine DB | **mocked** | `recipes/` and our in-session miner instead of Marble's server |
| Apps: LinkedIn-like network, CRM, ERP, recruiting site | **mocked** | Local web apps with resettable state, so the demo is repeatable |
| Data: leads, applicants, invoice PDFs | **mocked** | Synthetic; no real people |

**The test of generality:** a routine the code has never seen must work without a code change. Flow B (posting ideas from Apple Notes) passed it. The next test is Marble's real sensor data.

### Marble's sample data: which sources we see
Marble's two sample chunks (`docs/marble-sensor-format.md`) show Chrome (LinkedIn, Gmail, Google search, a clinic website), the Claude desktop app, Slack and Notion. Our sensor against that:

| Source | Seen? |
|---|---|
| Chrome, any website | **Yes.** We get the element (role and label) and the URL, not only the mouse position. |
| Claude app, Slack, Notion | **Seen, but not learned from by default.** The AX sensor records focus, clicks on elements and typed values (as shape and length), and sends them to Langfuse. The miner uses them only with `AX_FEED_MINER=on` (off). They are labelled `other`, not `chat` or `docs`. The AX sensor needs the Accessibility permission for the process that starts the brain. |
| Copy and paste | Yes, as an HMAC hash of the content |
| Password managers | Blocked completely (`sensor/deny.py`) |

**What we see that Marble's data does not:** Excel cells, Apple Notes, PDF invoices in Preview, and the element behind every click. Marble's clicks have a screen position only.
**Not built:** an importer that reads Marble's JSONL files directly. The mapping is in `docs/marble-sensor-format.md`.

**Where we could still be hard-coding:** a table of known sites in the miner, a recruiting-specific forecast, hand-extracted step screenshots. Each is fine for a demo, and each is a place to check before calling the system general.

## 9. Privacy
- **A deny list no setting can lift** (`sensor/deny.py`): Bitwarden, 1Password, Keychain Access, the Passwords app, KeePassXC, and the Bitwarden and 1Password web vaults produce zero events, no screenshot, not even their name. Secure text fields in every other app are never read. Not yet covered: the mouse trail (positions only) and banking sites.
- **We built an opt-in allowlist and removed it for the demo** (decision @erik, 2026-12-12). Apps outside the list paused recording, and "Paused" read as "Assist me stopped". Routines also cross apps, so users cannot know in advance which apps to allow. For a product we would bring opt-in back with a better UX: the pet asks once, just in time, when a pattern runs into a new app.
- **Capture is never hidden.** Like the camera light on Apple devices, the pet in the notch's left ear is in colour while anything is recorded, and grey when nothing is. That is the condition for key logging: never from denied apps or secure fields, only while the pet is visible.
- **No full-screen video.** One screenshot per action, of one window, kept 10 min in memory. While Learning Mode records, they also go to our Langfuse project as trace media, so the team can see what the agent saw.

## 10. The UX problem we care about most
1. **Taking part in the data set.** Show me once and the review card: each step is an **Action** (the agent does it) or a **Review** (the user decides), editable and saved as a **User Routine**. Every accept, edit or "not now" is a label.
2. **Attention.** The pet lives in the notch's left ear and stays there. No pop-ups, no sound.
3. **Speed.** The offer must come while the task is still in the user's head: recognition in code within milliseconds, a model only when unsure.
4. **Predictions, not replays.** The recruiting workspace forecasts several steps ahead and asks for an OK per visible step.

### UX decisions we made, and why
| Decision | Why |
|---|---|
| **One seat for the pet:** the notch's left ear. It stays there, also while the agent works; only its animations play. Dragged away, it walks back. (2026-12-13) | One place to look. A pet that roams the screen pulls the eye off the work and covers what the agent clicks. Walking back, not jumping, shows it is the same pet. |
| **Grey when off, in colour when anything is recorded.** | The camera-light rule: capture is never hidden (section 9). |
| **Everything grows out of the notch:** offers, questions, progress, the maybe list. No pop-ups, no sound. | The notch is where the eye already goes for status; a window in the middle of the screen breaks the task. |
| **Offer only at 95 %;** below that a quiet "maybe" marble with a list and a search. | A wrong offer costs more trust than a late one (H3). |
| **X on an offer goes back to the maybe list,** and the declined workflow is not offered again this session. | "Not now" is a label, not an annoyance to repeat. |
| **Every step is an Action or a Review;** users see "User Routine", never "SOP". | Users take part in the data set in their own words. |
| **Honest about gaps:** "I can't do this one yet" with Show me once. | A fake run would break trust the first time it fails. |
| **Prepare automatically, never commit automatically.** | Section 6: opening is not intent, and a booked payment cannot be undone. |
| **The offer card shows the marble, not a second pet.** | One pet on screen, one voice. |
| **Stop and Esc always work;** Stop is a dark glass pill. | Control must be visible and the same in every state. |
| **No per-app allowlist in the demo.** | "Paused" read as "Assist me stopped" (section 9). |

## 11. What we would do next
1. Replay Marble's sensor data through the fast lane and measure H1 and H2; tune the 95 % threshold on it.
2. Add context features (H4).
3. Connect to Marble's process database instead of our mock, if they open an API.
4. Wire the invoice check (`evals/invoice_injection.py`: vendor-master IBAN check + instruction signal) into the ERP run's preflight, so a changed IBAN always needs a Review.
5. Scores on the CUA lane (`rows_sent`, `questions_asked`, cost per row) and a Langfuse alert for a lane that never calls the model.

## Where to look
- Architecture and contracts: `SPEC.md`, `PLAN_Reconciled_V2.md`, `docs/multi-workflow.md`, `docs/workflow-pattern-recognition.md`
- Sensor: `sensor/` (`observer.py`, `ax.py`, `frames.py`, `deny.py`); brain: `brain/` (`workflow_model.py`, `workflow_watch.py`, `search.py`, `workflow_steer.py`, `mining.py`); workflows as data: `recipes/`; executor: `executor/cua_agent.py`, `executor/cua_lane.py`; pet: `app/`
- Langfuse: `docs/langfuse-handoff.md`, `docs/langfuse-review-notes.md`, `evals/evidence/` (E1 before/after, E2 failures caught, E3 cost and human in the loop)
- Video script: `docs/demo-video-storyline.md`
- Figures in this file: `docs/handoff-assets/` (GIFs from the pet's preview states, the workflow SVG)
