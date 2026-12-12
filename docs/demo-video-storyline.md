# Demo video storyline

> Owner: T0017 (@Duysburg).
> **This file is the main storyline for the demo video we must make.** It has the latest updates (decided 2026-12-12 12:00, @Duysburg).
> `DEMO.md` (T0005) overlaps with it and is older. Where they differ, this file wins. Revise the video story here, together with @Duysburg; `DEMO.md` follows it.
> Length target: **2:30** (main video). The 1-minute Langfuse video is T0011 and reuses scene 2b.

## Current plan: 5-minute showcase, two workflows (ERP, then HR)
Added 2026-12-12 (for the team). **This section is the current plan.** The scene table further down is the earlier outreach version, kept as the fallback cut. Length cap: 5:00, target 4:50.

Per `docs/multi-workflow.md`, the pet shows one workflow after another, never mixed. Outreach and CRM are not in this video. Every shot is the real app running, no mockups.

| Time | Scene | On screen (real app) | Note |
|---|---|---|---|
| 0:00–0:20 | Hook | A person copying invoice numbers and totals from PDFs into an ERP form, one by one | Same pain as the outreach story |
| 0:20–0:40 | Problem and promise | Title card: "Marble learns the routine and finishes it with you." | |
| 0:40–1:10 | Stays out of the way | Mail open, the pet watches but stays quiet: nothing it knows (no "Paused" since 2026-12-12). Then Preview opens an invoice folder and the notch wakes | "Stay quiet otherwise" |
| 1:10–1:50 | **Workflow 1, Notice** | Two invoices booked by hand. Overlay shows the triggers (copy from Preview, paste into ERP field, click Book) | Real computer use |
| 1:50–2:20 | **Workflow 1, Offer** | Cat asks "Book the other 4 invoices?". Card says "Invoice → ERP" | Names the workflow |
| 2:20–2:50 | **Workflow 1, Ask and verify** | Preflight: invoice 5 has no total, flagged. "Nordlicht GmbH" appears twice, parked for a choice. Approve. Run at real speed. ERP shows Booked, folder sidecar says Booked | Verified in the ERP |
| 2:50–3:20 | **Workflow 2, Applicant arrives** | Mock LinkedIn or email: an applicant's message | The text drives the forecast |
| 3:20–3:50 | **Workflow 2, Forecast** | Notch shows the next steps predicted several ahead, with what needs an OK | Predicts, not a fixed routine |
| 3:50–4:15 | **Workflow 2, Human in charge** | A rejection-related step is left for a person, labelled as theirs. "Finish this one", then "Yes, go ahead" | "Marble never predicts a rejection" |
| 4:15–4:35 | Recall | Back to the invoice folder, a new batch: "Use your saved invoice routine?" | Shows the two workflows stay separate |
| 4:35–4:50 | Close | Privacy in one line, end card with name and link | |

**Recording:** each workflow as its own block at 1440p. Cached runs (`LLM_CACHE=on`) for rehearsal and everything except the live ERP booking. Zoom on the notch and the cursor. Captions and voice-over as below.

**Readiness (2026-12-12 18:30):**
- ERP booking is a form-fill run: **T0026, `next`**. Biggest gap; without it the pet can't fill the ERP form.
- Copying from Preview: **T0024, `doing`**.
- HR forecast: **T0030, `doing`**.
- ERP mock, invoices and reset: **done** (T0028, T0029).
- Fallback: show the ERP run as a recorded cut, or keep HR as a short section.

## The story in one line
Marble watches your work in your apps (never in a password manager), notices a routine, asks before it acts, does the rest while you watch, explains it, and turns it into a User Routine you can refine and reuse.

## Who we follow: Lea, Office Manager at ACME
Added 2026-12-12 (@nikibecky), confirmed by the team 2026-12-12. It gives the two workflows of the current plan above (ERP, then HR) one person and one thread; times and shots are in that table.

**Lea Brandt** is the Office Manager of ACME, a small company. Hiring and incoming invoices both land on her desk. Two very different jobs, the same problem: copy, look up, answer, note it down, again and again. Marble learns both from her and asks before it acts.

| Beat | On screen | Voice-over (draft) |
|---|---|---|
| Meet Lea | Her staff badge on the HR site: "Lea Brandt, Office Manager" | "This is Lea. She runs the office at ACME. That means invoices. And hiring. And everything in between." |
| Morning: invoices | Invoice PDFs and the ERP (:8792). Lea starts booking, Marble recognises the routine and offers the rest | "Invoices first. Two by hand, and Marble knows the routine. Sweet." |
| Afternoon: applicants | HR site (:8793). Jonas picks a time; the notch shows the next steps and the text. "Yes, go ahead": the invite goes out, the slot turns to "booked" | "New app, new task, same Lea. Jonas can do Tuesday at ten. Marble already knows what comes next. Lea says yes, once." |
| Close | Both results: the booked invoices, the booked interview | "Two jobs, one Marble. It notices, it asks, it finishes. Lea goes home on time." |

Before recording:
- [x] HR site: Lea is "Office Manager", the company is ACME, as on the invoice PDFs.
- [ ] ERP badge (`demo/erp/app/shell.tsx`, @nidhirbhavsar): still "Klaus Weber, Kreditorenbuchhaltung", change to "Lea Brandt, Office Manager".
- [ ] One language: the HR site is English, the ERP in the repo is German.
- [x] Marble offers and books only free calendar slots. Reset between takes, else Jonas may find Tuesday taken.

## Terms (use these words in the video, voice-over and UI)
Decided 2026-12-12 12:06 (@Duysburg).

| Term | Meaning | Replaces |
|---|---|---|
| **User Routine** | The user's SOP: a named routine Marble learned from the user. It is generic and adaptable: not bound to Excel or one app. An agent builds it from the ingested inputs (Excel, notes, browser), whose evaluation runs in Langfuse. | "SOP", "skill", "routine" |
| **Action** | A step of a User Routine that Marble does itself (open profile, draft message, write "Sent"). | "step" for automated steps |
| **Review** | A step of a User Routine where the user checks or approves before it goes on. Every `irreversible` action (send a message, publish a post) has a Review before it. | "approval", "check" |

Say "User Routine", never "SOP", on screen and in the voice-over. Code and older docs still say SOP; that is fine.

## The five steps (spine of the video)
```
 NOTICE ──► RECALL ──► ASK ──► FINISH ──► AFTER / REVIEW
 triggers   learning   pet +    summary    refine + save User Routine,
 (DOM,      mode +     marble   of what    other patterns found,
 clicks)    patterns   cursor   it did     "make it a skill"
```

## Use case and setup
- **Many data points.** Marble ingests Excel cells (Flow A), notes (Flow B), browser DOM, clicks and typed values. The video shows at least two sources.
- **Irreversible actions are tagged.** Sending a message and publishing a post are tagged `irreversible` and run only after approval.
- **Deny list, not allowlist (since 2026-12-12 20:02).** The allowlist and the "Paused" state were removed (@erik): every app is observed while Assist me is on. Password managers never are (`sensor/deny.py`): no events, no screenshot, not even their name. Old text: Marble only sees and automates apps on the allowlist. Everything else: grey dot "Paused", nothing recorded.
- **App in the video:** our LinkedIn mock (`demo/mock-linkedin`, :8790) + Excel (`demo/leads.xlsx`).
- **Flow A, outreach (main):** send messages to leads from the Excel sheet. Exists end to end (`DEMO.md` live script).
- **Flow B, post content (second test case, T0018):** post ideas from **Apple Notes** (folder "Post ideas", data ingestion beyond spreadsheets) → feed → "Start a post" → paste → "Post" → "Posted". Decided 2026-12-12 09:20 (@Duysburg), replaces the teaser. Built: mock feed, Notes source, tagging, executor; full live run still to rehearse.

## Voice and tone (intro and voice-over)
- **Say "sweet" often.** It is our word: "Sweet, it noticed." "Sweet, 8 drafts." Use it at the moments the product does something for you, not in every line.
- **Introduction line about Langfuse:** "Langfuse was for us SO DOPE!" Say it in the intro (scene 0 or the start of scene 2b), with real energy, then show the trace.
- **The Langfuse moment (2026-12-12 17:40, @Duysburg):** after the night session our coding agent told us the workflow was heavily agentic. The first trace showed 1 of 62 steps used a model. Tell it in that order: the agent's claim, then the lane table, then "Langfuse was for us SO DOPE!" Lesson line: "Don't ask your agent what it built. Read its traces." Details: `docs/langfuse-handoff.md`.

## Scenes (fallback: earlier outreach version, 2:30)
Status: ✅ exists · 🟡 planned in a task · ❌ gap

| # | Time | Step | On screen | Voice-over (draft) | Status |
|---|---|---|---|---|---|
| 0 | 0:00–0:15 | Hook | Split screen Excel / LinkedIn mock. A person copies a name, searches, messages, writes "Sent". Clock fast-forwards. | "10 leads a day. Copy, search, open, message, mark as sent. Every day. Nobody writes this routine down." | ✅ |
| 1 | 0:15–0:30 | Never watched | Open Bitwarden next to the work apps; cut to the Langfuse session: no event, no screenshot from it. (Allowlist and "Paused" removed 2026-12-12.) | "Marble never looks into your password manager. Not even its name is recorded." | ✅ scope in code / ❌ allowlist view (none in tray yet; fallback: show the scope in the config) / 🟡 Paused UI (T0016 WP-3) |
| 2a | 0:30–0:50 | **Notice** | Toggle "Start learning". Notch: red dot "Learning", `00:42 · 12 steps`. I do lead 1 and 2 by hand, then post 2 ideas from the notes app. Small overlay labels each trigger as it fires: `click`, `DOM change`, `text commit`. | "Learning mode on. Marble does not record video. It listens to triggers: clicks, DOM changes, values you type, in Excel, in your notes, in the browser." | ✅ triggers / ✅ notes source (T0018) / 🟡 toggle + counter (T0016 WP-3) / ❌ trigger overlay (optional, editing only) |
| 2b | 0:50–1:05 | **Recall** | Cut to Langfuse: session with `pet-suggestion` → `detect-pattern` → `gate`. Then a simple diagram: events → windows → PrefixSpan → candidate → LLM names it. | "Detection is plain code over fixed windows of events. Only a found candidate goes to the model, once. Every step is a trace in Langfuse." | ✅ traces / 🟡 window runner (see design below) |
| 3 | 1:05–1:35 | **Ask** | The cat in the notch, speech bubble: *"You did this for 2. Do the other 8?"* The nudge card lists the proposed actions (8 drafts, 1 flagged). Approve. The **marble cursor** (highlighted) moves fast through LinkedIn and Excel. | "The pet asks first. The nudge shows exactly what it will do. When it runs, the marble cursor shows where it acts." | ✅ (T0009, T0010) |
| 4 | 1:35–1:55 | **Finish** | Summary card: "7 sent, 1 skipped (no company). Jan: your pick. Lena: your rule. Sofia: via vision." Time saved. | "When it is done, it tells you what it did, and what it did not do, and why." | ✅ `explain-run` + detailed cards |
| 5 | 1:55–2:20 | **After / Review** | "Stop learning". Review card: the User Routine with thumbnails, its steps marked **Action** or **Review**; I edit one step, Save User Routine. Below it the second User Routine of the session: "Also found: Post your ideas (2×)" (Flow B, done by hand earlier in the session) → "Make it a User Routine" runs the refine agent. | "After the session you review. Refine your User Routine, save it. Each step is an Action Marble does, or a Review where you decide. Other patterns it found come to you too, and an agent turns them into User Routines, for you and your AI. Not tied to Excel: same for your posts." | ✅ review + save (T0015) / 🟡 thumbnails + refine (T0016) / 🟡 Flow B: built (T0018), live run to rehearse |
| 6 | 2:20–2:30 | Close | New sheet, columns reordered. 3 steps → *"Use your saved outreach User Routine?"* Logo. | "Next time, it remembers. Marble: notice, ask, finish." | ✅ recall |

### Shot rules
- Record each scene separately with `LLM_CACHE=on`, so takes are identical. Edit together after.
- Notch and marble cursor must be readable: record at 1440p, zoom crop on the notch in scenes 2a, 3, 5.
- Speed: the run in scene 3 at real speed (it is fast, that is the point); manual leads in scene 0 at 4×.
- No real names or accounts. Only `demo/` data.

## Design note: pattern recognition with fixed windows (scene 2b)
Question from the team: a constant runner over the Langfuse traces, saved in a DB, that searches for patterns. How do we keep token cost predictable and stop it looping?

**Recommendation: a bounded window job, not an open-ended agent.**

```
sensor events ──► local store (events.jsonl / SQLite) = source of truth
                     │
                     ▼  every window close (time or event count)
            ┌─────────────────────────────────────────┐
            │ window job (one Langfuse trace each)   │
            │ 1. sessionize + PrefixSpan    0 tokens │
            │ 2. dedup by signature (DB)    0 tokens │
            │ 3. ≤ K new candidates → LLM   K calls  │
            │ 4. write candidates, advance cursor   │
            └─────────────────────────────────────────┘
                     │
                     ▼
            candidates table ──► review list / offer
```

1. **Windows.** A window closes after 10 min of activity or 200 events, whichever comes first. Windows overlap by 50 % (sliding), so a routine on a boundary is still seen. A cursor (`last_window_end`) in the DB makes each window run exactly once.
2. **Code first.** Steps 1 and 2 are `brain/mining.py` (sessionize, PrefixSpan) and `review/mine.py`. They cost 0 tokens. A candidate whose signature (hash of `step_keys`) is already known only gets `support += 1` in the DB. No LLM call.
3. **Hard caps per window.** At most K = 3 new candidates go to the model, one call each, fixed `max_tokens`, one retry, no tool loop. Cost per window ≤ K × one naming call (Luna: well under $0.001). Cost per day = windows × that. Predictable.
4. **Time box.** Each window job has a wall-clock limit (e.g. 20 s). Over the limit: stop, mark the window `partial`, move on. Nothing searches "until it finds something".
5. **Where it runs.** Inside the brain process, triggered by window close and by "Stop learning". No separate daemon or cron (cost of ownership: no new service to watch).
6. **Langfuse role.** Langfuse observes the job (one trace per window: events in, candidates out, cost). It is not the input store: raw values stay local (T0015 D2), and parts of its read API return 410. Reading traces back is a showcase option only.

**Small DB (SQLite):** `windows(id, start, end, status, trace_id, cost_usd)`, `candidates(signature, name, step_keys, support, first_seen, last_seen, status)`. `status`: `new | offered | saved | dismissed`, so a dismissed pattern is never offered again.

## Learnings and hypotheses for the video (2026-12-12 17:20, @Duysburg)
Full write-up for the judges: `docs/handoff.md`. What the video must carry from it:

1. **Our first design had two lanes.** A *fast lane* sees a short live window (about 5–10 min: the human attention span; nobody plans further ahead without intent) and reacts at once. A *slow lane* sees hours of everything (screenshots, AX trees, clipboard, key events), filters out interruptions (a 10-min YouTube break between copy and paste) and extracts User Routines. A connector gives the fast lane the slow lane's routines as context, so it triggers earlier and makes the CUA run faster. The CUA agent runs only when the fast lane triggers it.
2. **Marble (CEO + CTO, Sat afternoon) already runs the slow lane.** A local collector records the sensor data (mainly key logs, they are cheap) and uploads a ~3 h dump, continuously; their server extracts processes into a database. No public API; they will send us a sample sensor data set.
3. **So we build the fast lane, and mock the slow lane as a User Routine DB.** The fast lane matches the live window against known User Routines and forecasts the next steps. Say this in the video: "Marble already learns your routines. We built the part that acts on them in the moment."
4. **The pet is the trigger UI, quiet by default.** Sleeping in the notch = not watching. Out of the notch = watching, and it stays visible for as long as anything is captured, like the camera light on Apple devices (the condition for adding key logging, decided 2026-12-12 @Duysburg). Pointing at something while it stands next to the notch = it has a suggestion. No pop-up, no sound: attention by gesture and face.
5. **Hypothesis: context makes forecasts better.** Division, time, weekday and user habits ("Friday afternoon you book invoices") as features of the match. Not built; say "next" only if shown.
6. **Show at least one routine the code never saw before** (Flow B posts needed no code change). It proves the fast lane is general, not hard-coded per mock app.

Video beat to add (scene 2a or 3): the pet pops out of the notch when watching starts, then points at the offer. Voice-over: "It does not interrupt you. It points."

## Open decisions (team, before recording)
- [x] Flow B (post content): build it as the second test case (2026-12-12 09:20, T0018; replaces the 09:10 teaser decision).
- [ ] Window job: build it (new task), or show today's per-session mining and the diagram only?
- [x] Main storyline: this file, not `DEMO.md` (2026-12-12 12:00, @Duysburg). Revise it here.
- [ ] Who records and edits, and when (after feature freeze, deadline − 4 h).
