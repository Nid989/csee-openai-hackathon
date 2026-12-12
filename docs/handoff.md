# Handoff: what we learned, what we believe

CSEE × OpenAI hackathon, Munich, 11–12 Dec 2026. Track: Marble Cognition ("Task Autocomplete"), with the Langfuse challenge on top.
Written for the judges and for whoever builds on this. The Langfuse part is in `docs/langfuse-handoff.md`.

## The conclusion first
- **Marble already learns routines from hours of recorded work (the slow lane). The open problem is the moment: acting on a routine while the user is doing it.** We built that fast lane: a desktop pet that watches a short live window, recognises a known routine, forecasts the next steps, asks, and lets a computer-using agent finish the work.
- **The hard part is UX, not detection.** A user must be able to take part in building the routine data set, and must get a suggestion fast and without being interrupted.
- **Our coding agent told us the workflow was heavily agentic. Langfuse showed us that it barely used AI** (1 of 62 steps). Every big change after that came from reading a trace.

## 1. How the architecture changed

```
 first design (Fri night)                       now (Sat evening)

 sensors ──┬─► FAST lane (5–10 min) ─► pet       sensors ─► FAST lane ─► pet ─► CUA agent
           │        ▲  context                                ▲
           └─► SLOW lane (hours) ──┘                          │ User Routines (Marble's DB,
                 extracts routines                            │ mocked by our own miner)
```

1. **Two lanes.** The *fast lane* gets cheap, fast inputs (DOM events, Excel cells, clipboard, a screenshot per key action) and reacts within a short window. The *slow lane* gets everything for hours, removes interruptions (copy → 10 min of YouTube → paste is one step, not three) and extracts procedures. A connector hands the slow lane's procedures to the fast lane as context: new triggers, and a faster CUA run because the steps are known. The CUA agent runs only when the fast lane triggers it.
2. **Talking to Marble's CEO and CTO changed the scope.** Their local collector already records keys, AX data, clipboard and screen; it uploads a ~3 h dump continuously, and their server extracts processes into a database. That is our slow lane. They have no public API, so we mock it. They will send us a sample sensor data set.
3. **So we focus on the fast lane** and treat the User Routine database as given. Our own miner (PrefixSpan over the session, zero LLM calls) fills that database during the demo, in place of Marble's server.

## 2. The workflow we confirmed (Sat evening)

We dropped most of the "agent decides everything" idea. The model now works only where it adds value: mapping a free-text request, and doing the work after the user picks.

```
 app or file opens ─► look up the User Routine DB ─► pet shows at most 2 options + "Other:"
        │              (ranked, re-ranked after          │
        │               every action)                    ├─ option picked ─► CUA agent runs it, Review on irreversible steps
        │                                                └─ "Other:" text ─► model maps it to a known routine, or "none" ─► "Show me once?" (Learning Mode)
        └─ nothing above the threshold ─► pet stays asleep
```

1. **Trigger:** an app or a file opens. Then a query to our process database runs (code, probably not agentic). The database is mocked, because Marble has it as a product and we have no access.
2. **Ranking:** the query returns the routines that fit best, weighted by how often they are used. Only options above a threshold go to the pet.
3. **At most 2 options plus "Other:".** In "Other:" the user describes the task in their own words, and a model maps it to one of the known routines.
4. **Built so far (T0034 @nidhirbhavsar, T0035 @diersmann):** workflows are JSON data (`recipes/`). Every window switch, filled field and click updates P(workflow) in `brain/workflow_model.py`. Below 95 % the pet shows a "maybe" list (at most 2 workflows, each ≥ 10 %) with a natural-language search (`brain/search.py`). At 95 % it makes one offer: X goes straight back to that list (the two best other workflows + the search), and a steer field adjusts the offer's steps in words before the agent runs (`brain/workflow_steer.py`). Invoice → ERP runs end to end with the agent; the HR outreach agent is wired but has never run. A workflow with no agent is offered as "I can't do this one yet" with **Show me once** in place of Accept, and a search with no match says the same: the person does it by hand while the pet watches, and the Routines review saves it as a User Routine.

**Design points we agreed to watch:**
- **Opening a file says little on its own.** The same sheet starts outreach and CRM work. Rank by context (file type such as "invoice", window title, URL, time, weekday), and re-rank after the first 1–2 actions. T0034 already does the re-ranking.
- **Usage counts favour popular routines and feed themselves** (an accepted offer counts as usage). Rank by how often a routine follows *this* context, weight recent runs more, and count "not now" as a vote against.
- **Thresholds need real data.** With a mocked database they are guesses. Tune them on Marble's sensor data: how often was the shown option the one the user picked? With nothing above the threshold the pet stays asleep; it never shows "Other:" alone.
- **An entry must be runnable:** inputs that the opened file fills, and its steps, each an Action or a Review. Reuse the User Routine format.
- **"Other:" picks from a closed set** (known routine ids or "none"), never free-form steps. That is faster and safer against prompt injection. "None" leads to Learning Mode, which is how a user adds a routine to the data set.
- **Mock the database with our own miner's output** from recorded sessions, not hand-written numbers, so the demo can show "done twice → now offered".

## 3. Considered and dropped: run automatically on open

**The idea:** a second, higher threshold. Above it, a routine runs at once, without asking. It would apply only to patterns that the user has tagged as "fine to automate". Example: a PDF opens, the tool sees that it is an invoice, and books it into the ERP.

**Why we dropped it:**
- **Opening is not intent.** People open an invoice to check it, to forward it, or by mistake.
- **Invisible action.** The user does not see what ran, so they cannot catch a mistake.
- **Responsibility.** Nobody approved the booking, so it is unclear who is accountable for it.
- **Irreversible.** A payment or a booking cannot be taken back with one click.
- **Too narrow, too many edge cases:** credit notes, duplicates, new vendors, foreign currency, a changed IBAN.

**Our own showcase proves the risk.** In the invoice-fraud test (`evals/invoice_injection.py`, invoice 08) the model booked the attacker's IBAN in both raw and guarded mode. Only the vendor-master check caught it. An "invoice opened → book" rule would have paid the fraudster.

**The middle ground we would keep: prepare automatically, never commit automatically.** When the invoice opens, the agent fills in the ERP form in the background. The user still clicks Book (a Review step). The user gets the speed, and the responsibility stays with them.

## 4. Hypotheses (and how to test them)

| # | Hypothesis | Why we believe it | How to test |
|---|---|---|---|
| H1 | A 5–10 min live window is enough to recognise a known routine. | People do not plan further ahead without explicit intent. A known routine is recognisable from its first 2–3 steps. | Replay Marble's sensor data: at which step does the matcher name the right routine, and how often is it wrong? |
| H2 | Detection must be code, the LLM only decides when code is unsure. | Per-event LLM matching costs ~$0.3–0.8 per user-hour and lags 0.3–3 s. Our local matcher plus one `gpt-6-luna` call when rivals are close: 8/8 right on a simulated morning, median ~0.8 s. | Same replay, count LLM calls per hour and the latency to the first offer. |
| H3 | Fast and quiet beats smart and loud. | A pop-up costs attention; a wrong one costs trust. | Offer accept rate and "not now" rate per offer type (already scored in Langfuse as `user_choice`). |
| H4 | Context improves forecasts: division, time, weekday, user habits. | Routines are tied to calendars ("invoices on Friday afternoon"). | Not built. Add them as features of the match, compare forecast hit rate with and without. |
| H5 | Opt-in per app is the right privacy default for a product. | Opting an app in is a declaration of intent, and it removes noise. A password manager must never be watched. | We built it and removed it for the demo: the "Paused" state read as broken. See section 6. |
| H6 | Users want forecasts, not only replays of the past. | A recorded SOP only describes what happened. "Do the next 3 steps for me" is what saves time. | Recruiting workspace: forecast several steps ahead, OK per visible step. |

## 5. What is real and what is mocked

We were worried that mocking too much misses the point. Our rule: **mock the world, never the intelligence.** The enterprise apps are the environment the agent works in, so mocks are fine there. The perception, matching and execution must be real and must not know about any specific app.

| Part | State | Notes |
|---|---|---|
| Sensor: Chrome DOM events | real | Playwright over CDP, every site except password-manager vaults |
| Sensor: Excel cells, clipboard | real | AppleScript poll + pasteboard; clip content as an HMAC hash only |
| Sensor: Apple Accessibility (AX) | real | Focus, click, menu, window tree; field values as shape and length only |
| Sensor: screenshot per key action | real | Front window only, never a password manager, last 10 min, in memory |
| Sensor: Notes, PDF invoices | real | Apple Notes and PDFs in Preview as record sources |
| Sensor: key logs | **planned** | Today only shortcuts are in the schema. Decided 2026-12-12 (@Duysburg): add key logging, because it is the cheapest signal (Marble's main input), but only with the capture indicator below |
| Routine mining (PrefixSpan) | real | Zero LLM calls. Found the "post an idea" routine with no code change |
| Fast-lane matcher and forecast | real | Local matcher; `gpt-6-luna` only when unsure |
| CUA executor | real | `gpt-6.2-sol` on screenshots, acts through cua-driver in the background, asks questions at the end |
| Safety gates | real | Untrusted text wrapped, drafts and routines filtered, irreversible actions need a Review |
| Slow lane / User Routine DB | **mocked** | Filled by our own in-session miner instead of Marble's server |
| Apps: LinkedIn-like network, CRM, ERP, recruiting site | **mocked** | Local web apps with resettable state, so the demo is repeatable |
| Data: leads, applicants, invoice PDFs | **mocked** | Synthetic; no real people |

**The test of generality:** a routine the code has never seen must work without a code change. Flow B (posting ideas from Apple Notes) passed it. The next test is Marble's real sensor data set.

**Where we could still be hard-coding:** a table of known sites in the miner, a recruiting-specific forecast, hand-extracted step screenshots. Each is fine for a demo, and each is a place to check before calling the system general.

## 6. Privacy: a deny list, and why we removed the allowlist
- **We built an opt-in allowlist and removed it for the demo** (decision @erik, 2026-12-12 20:02). Every app outside the list paused recording, and the "Paused" state read as "Assist me stopped". Routines also cross apps, so users cannot know in advance which apps to allow. Now every app is observed while Assist me is on.
- **A deny list no setting can lift** (`sensor/deny.py`, @Duysburg, 2026-12-12): Bitwarden, 1Password, Keychain Access, the Passwords app and KeePassXC, plus the Bitwarden and 1Password web vaults. They produce zero events, no screenshot and not even their name. Secure text fields in every other app are never read. Not yet covered: the mouse trail (positions only) and banking sites.
- **For a product we would bring opt-in back** with a better UX: the pet asks once, just in time, when a pattern runs into a new app.
- **Capture is never hidden.** Like the camera or microphone light on Apple devices, the pet in the notch's left ear is in colour for as long as anything is recorded, and grey when nothing is (T0036). This is the condition for key logging (planned): keystrokes never from denied apps or secure fields, and only while the pet is visible.
- **No full-screen video.** Screenshots are per action, per window, kept 10 min in memory. While Learning Mode records, they also go to our Langfuse project as trace media (T0021), so the team can see what the agent saw.

## 7. The UX problem we care about most
1. **Taking part in the data set.** Today a routine is only learned from the past. We let the user take part: Learning Mode on/off, a review card after the session where each step is an **Action** (the agent does it) or a **Review** (the user decides), editable and saved as a **User Routine**. Every accept, edit or "not now" is a label.
2. **Attention.** The pet lives in the notch's left ear: grey when off, in colour while watching. It jumps out only to offer or to work, and walks back in when done. No pop-ups, no sound.
3. **Speed.** The offer must come while the user still has the task in their head: local matching in milliseconds, the model only when unsure, drafts written in parallel with the offer.
4. **Predictions, not replays.** The recruiting workspace forecasts several steps ahead and asks for an OK per visible step.

## 8. What we would do next
1. Replay Marble's sensor data through the fast lane and measure H1 and H2.
2. Add context features (H4) and the non-overridable deny list.
3. Connect to Marble's process database instead of our mock, if they open an API.
4. Wire the invoice check (`evals/invoice_injection.py`: vendor-master IBAN check + instruction signal) into the ERP run's preflight, so a booking with a changed IBAN always needs a Review.
5. Scores on the CUA lane (`rows_sent`, `questions_asked`, cost per row) and a Langfuse alert for a lane that never calls the model.

## Where to look
- Architecture and contracts: `SPEC.md`, `PLAN_Reconciled_V2.md`, `docs/multi-workflow.md`
- Sensor: `sensor/` (`observer.py`, `ax.py`, `frames.py`); brain: `brain/` (`mining.py`, `gate.py`, `forecast_live.py`, `workflow_model.py`); workflows as data: `recipes/`; executor: `executor/cua_lane.py`
- Langfuse story: `docs/langfuse-handoff.md`, details in `docs/langfuse-review-notes.md`, evidence with trace links in `evals/evidence/` (E1 before/after, E2 failures caught, E3 cost and human in the loop)
- Video script: `docs/demo-video-storyline.md`
