# PLAN v2 (proposed corrections by @nidhir): "Pet", a desktop coworker that autocompletes repetitive tasks

> Marble Cognition track, "Task Autocomplete for knowledge work". Demo due **Sat 12.12, 23:59** (we submit 23:30).
> This is a **proposal** on top of `/PLAN.md`. Nothing here is live until the team agrees and the owners of T0007–T0010 update their task files. Rules from `AGENTS.md` still apply.

## 0. What changed vs `/PLAN.md` (read this first)
| # | Change | Why | Sections |
|---|---|---|---|
| 1 | **Real Microsoft Excel app** instead of a fake sheet in a browser tab | Judges see the real workflow: Excel + LinkedIn in the browser. More convincing than a mock table | 1, 3, 4, 8, 10 |
| 2 | **OpenAI computer use** (`computer` tool in the Responses API) added as the executor's "eyes" | Selectors break on surprises (two Jan Webers, no profile, Excel layout). Computer use looks at the screen and decides | 2, 3, 6, 8 |
| 3 | **Two executor lanes:** CDP for the LinkedIn tab, OS-level input + AppleScript for Excel | CDP only controls browser tabs; it cannot click in a desktop app | 3, 8 |
| 4 | **Capture for Excel** via clipboard + active-window title (+ AppleScript read of the selected cell) | Our preload scripts cannot see inside Excel. This is the minimum that tells "copied row 3 name from Excel" | 5, 7, 8 |
| 5 | **Model split:** `gpt-6.3-astra` for computer-use steps, `gpt-6.1-terra` stays for detect/plan/explain | Computer use needs the strongest, fastest vision model (6.3 Astra shipped 2026-12-11, fastest frontier model, same price as 6.2 Astra). Everything else stays cheap | 2 |
| 6 | **Privacy wording** changes from "never system-wide" to "only Excel + our own browser tabs, only while watching is on" | We now read the clipboard and the active window | 7 |
| 7 | **New task T0011 Desktop lane** (Excel capture + Excel actuator + computer-use loop) | Keeps one-task-one-owner; T0007/T0010 `paths` stay browser-only | 4 |
| 8 | **Cut list** gains a safe fallback: Excel via AppleScript only (no computer-use clicks in Excel) | macOS permissions or flaky clicks must not kill the demo | 11 |
| 9 | **Langfuse side track plan**: trace tree per run with lanes, user-choice scores, 50-case "should the pet speak?" dataset + experiment, false-success judge for computer use, cost per lead by lane, 1-minute video script | Side prize is judged on fit + real improvement; this ties Langfuse to our main judging hint (when to help / stay quiet) | 14 |

**Open decision for the team:** confirm the macOS demo laptop has Microsoft Excel installed and we can grant Screen Recording + Accessibility to the Electron app.

---

## 1. What we build, in one sentence
A small desktop pet that watches what you do (only while switched on), notices when you repeat the same task across **Excel and the browser**, asks in a DM-style bubble whether it should take over, finishes the rest, tells you what it did, and saves the flow as a reusable skill (SOP).

**Demo use case:** a sales rep has a lead list open in **Microsoft Excel**. For each lead they copy the name from Excel, search it on LinkedIn in the browser, open the profile, click "Message", paste a cold message with the first name, send, then **mark the row "Sent" in Excel**. After two leads by hand, the pet offers to do the other eight.

**Judging hint we design for:** "Show us how your agent knows when to help and when to stay quiet." The pet only speaks at a natural break, after two full repetitions, above a confidence threshold. Section 6 lists the rules.

## 2. Stack decision: Electron + TypeScript (not Tauri)
| | Electron | Tauri |
|---|---|---|
| Web engine | Chromium on every OS | System WebView (WKWebView on macOS) |
| Inject capture into pages we open | `preload` script on any `BrowserWindow` / `WebContentsView` | Possible, but per-platform and less documented |
| Drive the page (execute) | `webContents.debugger` (Chrome DevTools Protocol), `sendInputEvent`, `executeJavaScript` | No CDP on macOS WebView |
| Screenshot the whole screen (for computer use) | `desktopCapturer` built in | Plugin needed |
| Backend language | Node/TypeScript, same as the UI | Rust |
| Bundle size | ~150 MB | ~10 MB, irrelevant for a demo |
| Partner fit | **Marble builds its own desktop app in Electron** (their README) | none |

**Decision:** Electron + TypeScript, scaffolded with Electron Forge (Vite + TypeScript template), React for the pet UI.

**Desktop control (new):** `@nut-tree/nut-js` for OS-level mouse/keyboard (clicks and typing in Excel), `osascript` (AppleScript) for reading/writing Excel cells reliably, `desktopCapturer` for screenshots. Needs macOS **Screen Recording** + **Accessibility** permission for the app (grant once before the demo).

**LLM calls stay in Python.** Every LLM call goes through `ai/llm.py` (Langfuse tracing, demo cache, provider switch, T0006). The "brain" is a small FastAPI service in `brain/` on `http://127.0.0.1:8787`. Nobody creates an OpenAI client in TypeScript, **including computer use**: the Electron app sends the screenshot to the brain, the brain calls the Responses API `computer` tool and returns the action.
- `gpt-6.1-terra` (default): `/detect`, `/plan`, `/explain`.
- **`gpt-6.3-astra`: `/act` (computer-use step) only.** Needs a small addition to `ai/llm.py` (a `computer_step()` helper next to `ask_json()`), owned by T0006: a need goes to @Duysburg.

## 3. Architecture
```
┌──────────────────────────────── macOS desktop ────────────────────────────────┐
│                                                                                │
│  Microsoft Excel (real app)          Electron app (app/)                      │
│  ┌──────────────────────┐            ┌───────────────────┐  ┌──────────────┐  │
│  │ leads.xlsx            │            │ LinkedIn tab      │  │ 🐾 Pet window │  │
│  │ name | company | sent │            │ (demo/mock-li)    │  │ bubble+choices│  │
│  └──────────▲───────────┘            └────────▲──────────┘  └──────▲───────┘  │
│   clipboard + window title + AppleScript       │ preload: capture.ts │ IPC      │
│   nut.js clicks / AppleScript writes           │ CDP actions         │          │
│  ┌─────────────┴───────────── main process ────┴─────────────────────┴──────┐  │
│  │ capture bus → redact → events.jsonl | watch toggle + tray | executor:     │  │
│  │   lane A: browser (CDP)   lane B: desktop (AppleScript / nut.js)          │  │
│  │   fallback for both: screenshot → brain /act → action → repeat            │  │
│  └───────────────┬────────────────────────────────────────▲──────────────────┘  │
└──────────────────┼────────────────────────────────────────┼─────────────────────┘
                   │ HTTP (localhost)                         │
          ┌────────▼──────────────── brain/ (Python FastAPI) ─┴──────────────┐
          │ /detect  n-gram repetition (code) → ask_json (terra) → Pattern     │
          │ /plan    Pattern + remaining rows → RunPlan (+ drafted messages)    │
          │ /act     goal + screenshot → computer tool (gpt-6.3-astra) → action │
          │ /explain RunReport → summary + SOP markdown                         │
          │ every call → ai/llm.py → OpenAI, traced in Langfuse                │
          └────────────────────────────────────────────────────────────────────┘
```
Four loops, matching the brief's verbs:
1. **Notice** (capture): preload scripts record clicks, inputs, copy/paste, navigation and form submits in the LinkedIn tab. **For Excel:** a clipboard watcher + active-window watcher, plus an AppleScript read of the selected cell (sheet, row, column) when a copy happens in Excel. Main process redacts, tags, appends to `events.jsonl`, and forwards to the brain.
2. **Recall** (patterns): the brain finds repeated action sequences across both apps, then the LLM names the task, finds its variables (`lead.name`, `lead.company`), and writes it as steps.
3. **Ask** (pet): the pet window shows a DM-style bubble with 3–4 choices at a quiet moment.
4. **Finish** (execute + explain): the executor replays the steps for the remaining rows. **Known steps run fast** (CDP in the browser, AppleScript in Excel). **A failed or `uncertain` step switches to computer use**: screenshot → `/act` → click/type → new screenshot, until the step's goal is met or it gives up and asks the user. Then the pet explains what it did and saves the skill.

## 4. Repo layout and owners (disjoint `paths`)
| Path | Owner task | What |
|---|---|---|
| `app/package.json`, `app/forge.config.ts`, `app/src/main/` | T0007 Notice | Electron shell: windows, tray, watch toggle, IPC, capture bus |
| `app/src/preload/capture.ts` | T0007 Notice | DOM event capture + redaction in the LinkedIn tab |
| `app/src/shared/` | T0007 Notice | **Shared schema** (`events.ts`). Changes only via a need to T0007 |
| `brain/`, `ai/prompts/` | T0008 Recall | FastAPI service, detection, LLM prompts, skill store, **`/act` endpoint** |
| `app/src/pet/` | T0009 Ask | Pet window UI (React), bubble, choices, run log, skills list |
| `app/src/executor/` (browser lane), `app/src/preload/actuator.ts` | T0010 Finish | Executor core + CDP lane, cursor highlight, pause/approve |
| `demo/` | T0010 Finish | Mock LinkedIn page, `leads.xlsx`, recorded fixture events |
| **`app/src/desktop/`** | **T0011 Desktop (new)** | Clipboard + window watcher, Excel AppleScript bridge, nut.js actuator, screenshot, computer-use loop client |
| `ai/llm.py` | T0006 (@Duysburg) | LLM layer, Langfuse; **gets `computer_step()`** via a need |
| `DEMO.md` | T0005 | Pitch, script, backup recording |

The root stays a uv Python project (brain + `ai/`). The Electron app has its own `app/package.json`. **T0011 needs T0007 to add `@nut-tree/nut-js` to `app/package.json`** (need line).

With 3 people: T0007 also takes T0011's watcher half, T0010 takes the actuator half.

## 5. Shared schema (`app/src/shared/events.ts`, mirrored as pydantic in `brain/schema.py`)
T0007 owns the TypeScript file; T0008 keeps the pydantic mirror in sync. Field names are camelCase on both sides. **Changes vs v1 are marked `// NEW`.**

```ts
// ---- Notice: one captured user action ----
export type CaptureEvent = {
  id: string;              // ulid
  ts: number;              // ms since epoch
  sessionId: string;       // one per watch-on period
  app: 'excel' | 'linkedin' | 'other';   // NEW: 'excel' replaces 'leads-sheet'
  source: 'dom' | 'clipboard' | 'window' | 'applescript'; // NEW: where the event came from
  url?: string;
  title?: string;          // tab/window title
  type: 'click' | 'input' | 'copy' | 'paste' | 'navigate' | 'submit' | 'key' | 'focus' | 'app-switch'; // NEW: app-switch
  target?: {
    selector?: string;     // browser only: stable CSS selector (data-testid > aria-label > path)
    role?: string;
    label?: string;        // accessible name / visible text, max 80 chars
  };
  value?: string;          // REDACTED: never from password fields; text max 200 chars
  key?: string;            // only modifier combos, e.g. 'Meta+C'; never plain typing
  rowRef?: { sheet: string; row: number; col: string }; // set for Excel copies (via AppleScript selection)
};

// ---- Recall: a repeated task the brain found ----
export type Step = {
  action: 'navigate' | 'click' | 'type' | 'copy' | 'paste' | 'submit' | 'wait'
        | 'read-cell' | 'write-cell';      // NEW: Excel actions
  app: CaptureEvent['app'];
  selector?: string;       // browser steps
  cell?: { col: string; rowFrom: 'row' }; // NEW: Excel steps, row comes from the current lead
  goal?: string;           // NEW: plain-language goal for computer use, e.g. "Open Jan Weber's profile at Acme"
  label?: string;
  valueFrom?: string;      // template, e.g. 'lead.name' or 'message'
  uncertain?: boolean;     // executor goes straight to computer use and/or asks
};

export type Pattern = {
  id: string;
  name: string;
  confidence: number;      // 0..1
  repetitions: number;     // >= 2 to suggest
  evidenceEventIds: string[];
  variables: { name: string; source: string }[]; // { name: 'lead.name', source: 'leads.xlsx!A' }
  steps: Step[];
  remainingRows: number[];
};

// ---- Computer use (NEW) ----
export type ActRequest = { goal: string; app: CaptureEvent['app']; screenshot: string /* base64 PNG */; previousResponseId?: string };
export type ActResponse =
  | { kind: 'action'; action: { type: 'click' | 'double_click' | 'type' | 'keypress' | 'scroll' | 'wait'; x?: number; y?: number; text?: string; keys?: string[] }; responseId: string }
  | { kind: 'done'; responseId: string }
  | { kind: 'ask'; question: string; responseId: string }; // includes OpenAI pending safety checks

// ---- Ask / Finish / Skill: unchanged from v1 (Suggestion, StepResult, RunReport, Skill) ----
// StepResult gains: via?: 'selector' | 'applescript' | 'computer-use'   // NEW: show in run log which lane did it
```

**IPC channels (main ⇄ pet), owned by T0007:** unchanged (`watch:toggle`, `watch:state`, `pet:suggest`, `pet:choice`, `run:progress`, `run:paused`, `run:resume`, `run:done`, `skills:list`).

**Brain HTTP API, owned by T0008:**
| Endpoint | In | Out |
|---|---|---|
| `POST /events` | `CaptureEvent[]` | `{ ok }` |
| `POST /detect` | `{ sessionId }` | `Pattern \| null` |
| `POST /plan` | `{ pattern, rows, messageTemplate? }` | `{ steps, drafts: Record<row, string> }` |
| **`POST /act`** (NEW) | `ActRequest` | `ActResponse` (calls `computer_step()` in `ai/llm.py`, model `gpt-6.3-astra`, max 15 actions per step) |
| `POST /explain` | `RunReport` (without summary) | `{ summary, sopMarkdown }` |
| `GET/POST /skills` | – / `Skill` | `Skill[]` / `{ ok }` |

## 6. When the pet helps and when it stays quiet (our answer to the judging hint)
Deterministic rules in the main process, not the LLM:
- **Watching is opt-in.** Tray toggle and `Cmd+Shift+.`; a visible dot on the pet when it records. Off = nothing captured, **clipboard and window watchers stopped too**.
- **Two full repetitions** before any suggestion (`pattern.repetitions >= 2`), and `confidence >= 0.75`.
- **Only at a break:** after a `submit`, `navigate` or **an Excel write ("Sent")**, and no input for 2 s. Never while the user types.
- **Back off:** "Not now" mutes that pattern for 10 minutes; "Never" mutes it for good. Max one bubble per 5 minutes.
- **Ask before the uncertain step:** the first drafted message is shown for approval ("Send like this?"); a row with no clear match pauses and asks instead of guessing. **Any OpenAI safety check from the computer tool is shown as a pause too; we never auto-acknowledge it.**
- **Computer use has a budget:** max 15 actions per step, then it stops and asks. Every computer-use step is shown in the run log ("👀 looked at the screen").
- **Hand back control:** the user can grab the mouse or press `Esc` at any time; the executor stops after the current action and reports. (With nut.js moving the real mouse, this matters more: the pet window shows a big "Stop" button during a run.)

## 7. Privacy
- **Capture runs only in two places: Microsoft Excel and our own browser tabs, and only while watching is on.** Clipboard text is recorded only when Excel or our LinkedIn tab is the active window; everything else is dropped before it is written.
- Password and `autocomplete="cc-*"` fields are never recorded; typed text is capped, keys only as modifier combos.
- Events stay on disk locally (`~/Library/Application Support/pet/events.jsonl`).
- **Screenshots** are sent to OpenAI **only during a computer-use step**, only of the target window (Excel or the LinkedIn tab, cropped via `desktopCapturer` window source), never of the full desktop, and are not stored by default.
- Langfuse shows exactly what went to the model, which we show on stage.

## 8. Modules in detail
### T0007 Notice: shell + capture (`app/src/main`, `app/src/preload/capture.ts`, `app/src/shared`)
- Forge + Vite + TS scaffold; **one browser window with the mock LinkedIn tab** (the leads sheet tab is dropped); frameless always-on-top pet window bottom-right; tray icon with watch toggle.
- `capture.ts` in preload: unchanged from v1 for the LinkedIn tab.
- Main: capture bus merges DOM events with T0011's desktop events → `events.jsonl` → batch `POST /events` every 2 s → after each `submit`/`navigate`/Excel write, `POST /detect` → quiet rules (§6) → `pet:suggest`.
- Add `@nut-tree/nut-js` to `app/package.json` (need from T0011).
- **Done when:** with watch on, doing one lead by hand (Excel + LinkedIn) writes ~12 clean events to `events.jsonl` with `rowRef` on the Excel copy, and they show up in the brain.

### T0008 Recall: brain (`brain/`, `ai/prompts/`)
- As v1, plus:
- Detection tokens include desktop events: `(app, type, source)` for Excel, `(app, type, selector)` for the browser.
- LLM part also writes a `goal` sentence for every step (used if computer use takes over).
- **`/act`:** wraps `computer_step()` from `ai/llm.py`; keeps `previousResponseId` per step so the model sees its own history; returns `ask` on safety checks or after 15 actions. `@observe(name="computer-step")`.
- **Done when:** the fixture returns a correct `Pattern` (incl. Excel read/write steps) with confidence ≥0.75 and 8 remaining rows, and `/act` returns a sensible click for a saved screenshot of the mock profile page.

### T0009 Ask: pet UI (`app/src/pet/`)
- As v1, plus: run log shows the lane per step (`selector` / `Excel` / `👀 computer use`), and a big **Stop** button while a run is active.

### T0010 Finish: executor core + browser lane + demo (`app/src/executor/`, `app/src/preload/actuator.ts`, `demo/`)
- `demo/mock-linkedin/`: as v1 (own styling, no LinkedIn brand assets, stable `data-testid`s, hard cases: two people with the same name, one lead with no profile).
- `demo/leads.xlsx`: 10 fictional leads (name, company, role, note, **sent**). Opened in real Excel for the demo. `demo/fixtures/two-leads.jsonl`: recorded events of two hand-done leads **including Excel events**.
- Executor core: for each row × step, pick the lane: browser steps → CDP (as v1), Excel steps → T0011's desktop lane. **If a step fails (selector missing, wrong page) or is `uncertain`, call the computer-use loop** (T0011's client) with the step's `goal`, then continue with the next step.
- Pause on ambiguity or `ask` → `run:paused`, resume on `run:resume`; `Esc`/Stop stops.
- **Done when:** given a `Pattern` and 8 rows, it reads each name from Excel, messages all 8 on the mock page, writes "Sent" back to Excel, resolves at least one step through computer use, pauses once on the ambiguous lead, and returns a `RunReport`.

### T0011 Desktop lane (NEW) (`app/src/desktop/`)
- **Watchers:** poll clipboard (`clipboard.readText()`, 300 ms) and the active window title/app (`osascript` or `active-win`); on a copy while Excel is active, read the selected cell via AppleScript (`tell application "Microsoft Excel" to get address of selection` + `value`) → `CaptureEvent{app:'excel', source:'clipboard', rowRef}`.
- **Excel bridge (reliable path):** `readCell(sheet,row,col)`, `writeCell(...)`, `selectRow(row)`, `activateExcel()` via `osascript`.
- **Actuator (visual path):** `nut.js` mouse move/click/type at screen coordinates; scale screenshot coordinates to screen points (Retina = 2x).
- **Computer-use loop client:** `runGoal(goal, app)`: capture target window (`desktopCapturer`, window source) → `POST /act` → perform action (nut.js for Excel, CDP for the LinkedIn tab, via T0010's adapter) → repeat until `done` / `ask` / budget.
- **Done when:** with watch on, a copy in Excel produces a correct `rowRef` event; `runGoal("Type Sent in column E of row 4", 'excel')` works on the demo laptop.

## 9. Milestones (Munich time)
| When | Milestone | Proof |
|---|---|---|
| **Fri 23:30** | **M0 walking skeleton:** app opens; one click in mock LinkedIn **and one copy in Excel** reach the brain; brain returns a dummy suggestion; pet shows a bubble. `/detect` goes through `ask_json` and appears in Langfuse. **macOS permissions granted on the demo laptop.** | 30-s screen recording, tag `demo-ok-0` |
| **Sat 10:00** | **M1 notice + recall:** live capture of two leads across Excel + LinkedIn → `Pattern` → real suggestion. `/act` returns a correct click for one screenshot. | Fixture test green |
| **Sat 12:00** | **Scope freeze.** Decide: computer-use clicks in Excel stay, or Excel is AppleScript-only (cut item 3). | `PROGRESS.md` decision line |
| **Sat 16:00** | **M2 end-to-end:** suggest → approve first draft → 8 leads done (Excel read + LinkedIn message + Excel "Sent") → one computer-use recovery → one pause → explanation → skill saved. | Tag `demo-ok-1` |
| **Sat 20:00** | **Feature freeze.** Bugs, polish, `LLM_CACHE=on` rehearsal (note: computer-use screenshots differ every run, so `/act` is **not** cached; rehearse live), backup recording, README, Langfuse video. | `DEMO.md` checklist |
| **Sat 23:30** | **Submit.** | |

## 10. Demo script (draft for T0005)
1. Watch is off. Excel with 10 leads on the left, browser with LinkedIn on the right. "Sarah messages each lead on LinkedIn and ticks them off in Excel. 3 minutes per lead."
2. Turn watch on (dot appears). Do lead 1 and lead 2 by hand: copy name in Excel → search → profile → message → send → type "Sent" in Excel.
3. Pet waits until "Sent" is typed for lead 2, then: "You messaged 2 leads the same way. Should I do the other 8?" Choices: **Do all 8 · Just the next one · Edit the message · Not now**.
4. "Do all 8". First drafted message for approval. The pet reads row 4 in Excel, works through LinkedIn, writes "Sent" back in Excel; the audience sees both apps change.
5. A lead's profile page looks different → run log shows "👀 looked at the screen", computer use finds the right button and continues.
6. Pauses on "Jan Weber: two profiles found, which one?" User picks. It continues.
7. Done card: "Messaged 8 leads, 1 fixed by looking at the screen, ~22 min saved." Save as skill → SOP in the drawer.
8. 10 s Langfuse trace: the cheap model for planning, `gpt-6.3-astra` with a screenshot for the one hard step, and what each cost.

## 11. Cut list (in this order if we are late)
1. Skills drawer "Run again" (keep save + SOP text).
2. Ambiguous-lead pause (keep first-message approval).
3. **Computer-use clicks in Excel → Excel via AppleScript only** (keep computer use for the browser fallback).
4. Cursor highlight animation (keep progress list).
5. **Computer use entirely** (selectors + AppleScript only; mention it as "next step" in the pitch).
6. Live capture → replay `two-leads.jsonl` through the same pipeline on stage.

## 12. Stretch (only after M2)
Post-content use case; voice cue; after-review video from per-row screenshots; time-saved KPI dashboard; Windows support (Excel COM instead of AppleScript); OpenAI's rumoured native desktop agent if it ships before the demo (do not plan on it).

## 13. Open questions for the team
- Team size and handles: fill the `owner` of T0007–T0011.
- Demo laptop: macOS with Microsoft Excel installed? Can we grant Screen Recording + Accessibility to the Electron app (and to Terminal for dev)?
- OK to add `computer_step()` to `ai/llm.py` (T0006) and use `gpt-6.3-astra` for that one call? Cost is small (only failed/uncertain steps).
- Submission format (ask organisers).
- Langfuse: who records the 1-minute video, and do we target the side prize from M1 on (recommended)?

## 14. Langfuse side track: "Best use of observability and evals" (NEW)
Judged on **(1) fit to our problem** and **(2) real improvement** of the app or UX. Deliverable: a **1-minute recording**. Judge's focus (Annabell, T0006): agent failures and wrong behavior: broken tool loops, wrong tool use, false success claims.

**Our story in one line:** "Langfuse is how the pet learned *when to stay quiet*, and how we caught its computer-use loop clicking the wrong Jan Weber and claiming success."
That ties Langfuse to the main track's judging hint (§6) instead of being a bolt-on.

### 14.1 Trace structure (get this right first)
One **session** = one watch-on period (`sessionId`). Inside it, one **trace per pet decision or run**:
```
session: watch-on 18:02
 ├─ trace "detect-pattern"        (every /detect call; output: Pattern | null, spoke: yes/no)
 └─ trace "run-pattern"           (one per "Do all 8")
     ├─ span "plan-run" → generation "draft-messages" (terra)
     ├─ span "lead-row-4"
     │   ├─ span "step-search"   lane=selector      ok
     │   ├─ span "step-open-profile" lane=computer-use
     │   │   ├─ generation "computer-step" #1 (astra, screenshot) → click(412,230)
     │   │   └─ generation "computer-step" #2 → done
     │   └─ span "step-mark-sent" lane=applescript ok
     └─ generation "explain-run" (terra)
```
- Tags: `lane:selector|applescript|computer-use`, `app:excel|linkedin`, `demo`.
- Metadata on every step: `rowIndex`, `goal`, `actionsUsed`. Screenshots attached as media on `computer-step` only.
- Owner: T0008 (brain spans/generations), T0010/T0011 send step results to the brain so lanes appear in the same trace (`POST /events` or a `trace_id` passed along). Helper (`computer_step()`, trace id propagation) via a need to T0006.

### 14.2 Scores (the signals that prove "when to help")
| Score | Type | Source | Attached to |
|---|---|---|---|
| `suggestion-response` | categorical: `run_all` / `run_one` / `edit_message` / `not_now` / `never` | User clicks in the pet (T0009 → brain) | `detect-pattern` trace |
| `draft-approved-unchanged` | boolean | First-message approval vs edit | `draft-messages` generation |
| `row-success` | boolean | Executor result per lead | `lead-row-*` span |
| `computer-use-rescue` | boolean | Did the computer-use fallback finish the step? | step span |
| `user-stopped` | boolean | Esc / Stop pressed | `run-pattern` trace |
| `false-success` | boolean | **LLM judge** (below) | `computer-step` that returned `done` |

### 14.3 Evals (offline, before the demo)
1. **"Should the pet speak?" dataset, 50 cases** (angle "Test 50 real cases"): recorded event windows from `events.jsonl` + synthetic ones. ~20 real repetitions (speak), ~30 traps (one repetition only, user still typing, similar-but-different tasks, random browsing). Expected output: `speak: true/false`, task name. Experiment: `/detect` prompt v1 vs v2 (and `terra` vs `luna`), metric = precision/recall of speaking. **This is our "real improvement" number.**
2. **Message quality judge** (`gpt-6-luna`, Langfuse LLM-as-a-judge): personalised with the right first name and company? no invented facts about the lead? under 300 chars? Run on all `draft-messages` outputs.
3. **False-success judge** (agent failure template from Langfuse, judge's focus): given the step `goal` and the final screenshot, did the computer-use loop really reach the goal? Catches "clicked the wrong Jan Weber, said done".
4. **Tool-loop check** (code, no LLM): flag `computer-step` chains with >8 actions or repeated identical clicks.

### 14.4 Cost (angle "Make it cheaper")
- Dashboard: cost per lead, split by lane. Expected finding: selector/AppleScript steps cost ~0, computer-use steps cost most.
- Improvement to show: after the first run, steps that needed computer use get a **learned selector** saved into the skill, so run 2 uses computer use less → cost per lead drops. Show the before/after bar.

### 14.5 Dashboard (one screen for the recording)
Suggestion acceptance rate · "Not now/Never" rate · detect precision (from experiment) · cost per lead by lane · computer-use rescue rate · false-success count.

### 14.6 The 1-minute recording (script)
1. (10 s) The trace of a demo run: Excel → LinkedIn → Excel, lanes visible, one `computer-step` with its screenshot.
2. (15 s) Failure we caught: false-success judge flagged "Jan Weber, wrong profile" → we added the ambiguity pause (§6). Show the before/after trace.
3. (15 s) Experiment: `/detect` prompt v1 vs v2 on the 50-case dataset; precision of "speak" went from X to Y, fewer annoying bubbles.
4. (10 s) Cost: cost per lead before/after learned selectors.
5. (10 s) Dashboard + "the pet now knows when to help, and we can prove it."

### 14.7 Who does what
| Piece | Owner |
|---|---|
| `computer_step()`, trace-id propagation, judges + evaluator setup, dashboard, recording | T0006 (@Duysburg) |
| Span/trace names in brain, scores via API, 50-case dataset + experiment script | T0008 |
| Send user choices (`pet:choice`, edit, Stop) to the brain as scores | T0009 (+ T0007 IPC) |
| Step results with `lane` + `rowIndex` to the brain | T0010 / T0011 |

### 14.8 Timeline hooks
- **M0 (Fri 23:30):** one `detect-pattern` trace visible. ✔ already planned.
- **M1 (Sat 10:00):** trace tree as in 14.1, scores `suggestion-response` + `row-success` arrive. Ask Annabell (on site ~10:00-12:00) for feedback on the trace structure.
- **Sat 14:00:** 50-case dataset + first experiment run; judges switched on.
- **M2 (Sat 16:00):** second experiment run after prompt fix → the "real improvement" numbers.
- **Sat 20:00:** dashboard frozen, record the 1-minute video.
