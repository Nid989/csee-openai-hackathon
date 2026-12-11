# PLAN v3 (proposed by @nidhir): "Pet", a desktop coworker that autocompletes repetitive tasks

> Marble Cognition track, "Task Autocomplete for knowledge work". Demo due **Sat 12.12, 23:59** (we submit 23:30).
> This is a **proposal** on top of `/PLAN.md`. Nothing here is live until the team agrees and the owners of T0007–T0010 update their task files. Rules from `AGENTS.md` still apply.
> **Grounding:** every research-backed choice is tagged `[R1]`…`[R13]`. The evidence and sources for each tag are in [RESEARCH.md](RESEARCH.md). The previous version of this file is in [archive/PLAN-v2.md](archive/PLAN-v2.md).

## 0. What changed (read this first)

Marble judges four things (one-pager): **timing** (help at the right moment, stay quiet otherwise), **trust** (ask instead of surprising), **depth** (real computer use), **fit** (fits into someone's day). They also say: *"Use traces of past runs to teach your agent."* v3 is built around those lines.

### 0.1 Kept from v2
| Kept | Sections |
|---|---|
| Real Microsoft Excel + a browser tab with the mock LinkedIn page | 1, 3, 10 |
| Electron + TypeScript app, Python brain, every LLM call through `ai/llm.py` | 2 |
| Pet UI: bubble, choices, run log, done card, skills drawer | 8 (T0009) |
| OpenAI computer use (`/act`, `gpt-6.3-astra`) as the fallback "eyes" | 2, 8 |
| Fast lanes: CDP for our browser tab, AppleScript for Excel | 3, 8 |
| Langfuse side-track plan | 14 |

### 0.2 New in v3
| # | Change | Why | Tag | Sections |
|---|---|---|---|---|
| 1 | **The trigger is plain code. No LLM runs while the pet watches.** | A code trigger beat LLM triggers at "when to act" and costs 0 tokens. This is our answer to *timing* | R1 | 3, 6.1, 8 |
| 2 | **Generic desktop observer:** app/window switches, clicks with the clicked element's accessibility label, a few keys, clipboard. Works in any allow-listed app. Excel (AppleScript) and our browser tab (preload) become *enrichers* | "Real computer use" must not depend on our own tab. Also the only way to see "typed Sent in Excel" | R2 | 3, 5, 8 (T0011) |
| 3 | **Better detector:** split "what you did" from "the data you did it on"; require new data each round and a copy→paste flow | Fewer false bubbles than plain n-grams | R3 | 8 (T0008) |
| 4 | **SOP writer is its own background step** and writes a **typed SOP**: EXECUTE (plain step), DECIDE (bounded choice), GENERATE (text), each with a check | Typed SOPs replay without a model; checks catch drift | R4, R5 | 5, 8 |
| 5 | **Skill library with matching:** a saved skill is recognised after **one** round, and the right one is picked among several | "Use traces of past runs". Wrong-skill picks are the main failure with many skills | R6 | 5, 6.1, 8 |
| 6 | **Engine checks the screen before and after every step**; the model is called only for choices, text, or when a check fails | Cheaper, faster, and it stops instead of blundering on | R7 | 8 (T0010) |
| 7 | **Cua Driver replaces nut.js** as the generic desktop lane (acts through accessibility, in the background, does not move the user's mouse). nut.js stays as fallback | Partner tech (Marble's starter is Cua); user keeps the mouse | R8 | 2, 3, 8 |
| 8 | **Ask loop:** code decides when to ask; options come with evidence; unclear rows are parked and the run continues; a preflight asks early | Agents almost never ask on their own. This is our answer to *trust* | R9 | 5, 6.2, 8 |
| 9 | **Learn:** "Remember for similar cases" updates **that one skill** with a small rule, as a new version | General memory over-applies answers | R10 | 6.3, 8 |
| 10 | **Trust ladder per skill:** suggest → step → auto → auto-start | People give control gradually | R11 | 6.4 |
| 11 | **Safety:** screen text is data, never instructions; unexpected dialogs are never clicked | Fake pop-ups fool agents most of the time | R12 | 7 |
| 12 | **Evals extended:** code trigger vs LLM trigger, silent-guess rate, SOP step precision/recall | The "real improvement" numbers for Langfuse | R13 | 14 |

### 0.3 Build tiers (so v3 does not sink the demo)
| Tier | What | Needed for |
|---|---|---|
| **P0** | Capture through enrichers + global key/click hook · code detector · SOP writer (typed SOP) · offer rules · preflight card · engine with checks on CDP + AppleScript lanes · one question with options · done card · skill saved | M2 (Sat 16:00) |
| **P1** | Learn a rule from an answer · recognise a saved skill after one lead · accessibility labels from any app (`petwatch`) · Cua Driver lane · one computer-use recovery | Sat 18:30 |
| **P2** | Auto-start countdown · keyframes for the SOP writer · fake pop-up hard case · second workflow (invoice follow-up) | only after P1 |

### 0.4 Open decisions for the team
- Demo laptop: macOS with Microsoft Excel and Xcode command-line tools (`swiftc`)? Can we grant **Accessibility, Input Monitoring, Screen Recording and Automation (Excel)** to the Electron app, and to Terminal for dev?
- OK to install **Cua Driver** on the demo laptop (30-minute spike, go/no-go at M1)?
- Who owns T0007–T0011? As of Fri 23:00, T0007–T0010 are `@unassigned`, T0011 has no task file yet, and no `app/` or `brain/` exists. So M0 (Fri 23:30) needs a new time.

---

## 1. What we build, in one sentence
A small desktop pet that watches what you do (only while switched on), notices **with plain code** when you repeat the same task across **Excel and the browser**, writes the steps down as a skill (SOP), asks in a DM-style bubble whether it should take over, finishes the rest, **stops and asks when it is unsure**, learns from your answer, and recognises the same task next time.

**Demo use case:** a sales rep has a lead list open in **Microsoft Excel**. For each lead they copy the name from Excel, search it on LinkedIn in the browser, open the profile, click "Message", paste a cold message with the first name, send, then **mark the row "Sent" in Excel**. After two leads by hand, the pet offers to do the other eight. Two leads share a name with someone else, and one row has no company.

**How each judging line is answered:**
| Marble asks | Our answer | Section |
|---|---|---|
| Timing: right moment, quiet otherwise | Code trigger, two rounds, only at a break, a budget for bubbles | 6.1 |
| Trust: ask instead of surprising | Preflight, questions with evidence, parked rows, trust ladder, Stop | 6.2–6.5 |
| Depth: real computer use | Real Excel, accessibility events from any app, Cua Driver, computer-use recovery | 3, 8 |
| Fit: fits into someone's day | The pet never takes keyboard focus or the mouse; skills are remembered | 6.5, 8 |

## 2. Stack decision: Electron + TypeScript (not Tauri)
| | Electron | Tauri |
|---|---|---|
| Web engine | Chromium on every OS | System WebView (WKWebView on macOS) |
| Inject capture into pages we open | `preload` script on any `BrowserWindow` / `WebContentsView` | Possible, but per-platform and less documented |
| Drive the page (execute) | `webContents.debugger` (Chrome DevTools Protocol), `sendInputEvent`, `executeJavaScript` | No CDP on macOS WebView |
| Screenshot a window | `desktopCapturer` built in | Plugin needed |
| Backend language | Node/TypeScript, same as the UI | Rust |
| Partner fit | **Marble builds its own desktop app in Electron** (their README) | none |

**Decision:** Electron + TypeScript, scaffolded with Electron Forge (Vite + TypeScript template), React for the pet UI.

**Watching the desktop (new).** A small Swift command-line helper, `petwatch`, started by the Electron main process. It prints one JSON line per event: app switch, window title change, click (with the accessibility role and label of the clicked element), a few keys (Return, Tab, Esc, Cmd combos), clipboard change (hash and shape only). About 200 lines; built with `swiftc`. `[R2]`
- Fallback if Swift slips: `uiohook-napi` (global click/key hook) + `get-windows` (active window). No accessibility labels, so tokens are coarser.

**Acting on the desktop: use the most precise tool first.** `[R8]`
| Order | Lane | Used for | Model calls |
|---|---|---|---|
| 1 | **AppleScript** | Excel cells: read, write, select | none |
| 2 | **CDP** | Our own browser tab | none |
| 3 | **Cua Driver** (`cua-driver call …`) | Any other app, through accessibility, in the background | none |
| 4 | **Computer use** (`/act`) | Only when a check fails or a step is marked uncertain | `gpt-6.3-astra` |

nut.js (moves the real mouse) is kept only as a fallback for lane 3.

**LLM calls stay in Python.** Every LLM call goes through `ai/llm.py`. The brain is a FastAPI service in `brain/` on `http://127.0.0.1:8787`. Nobody creates an OpenAI client in TypeScript.
| Call | Model | How often |
|---|---|---|
| `/detect` (trigger) | **none, code only** | every boundary event |
| Skill match tie-break | `gpt-6-luna` | only when 2+ saved skills fit |
| `/sop/draft`, `/sop/patch` | `gpt-6.1-terra` | once per new routine; once per saved rule |
| `/plan` (drafts), `/explain` | `gpt-6.1-terra` | once per run |
| `/act` (computer-use step) | `gpt-6.3-astra` | failed or uncertain steps only |

**Needs to T0006 (@Duysburg)** for `ai/llm.py`: `computer_step()` next to `ask_json()`; a `model=` override per call; optional `images=` on `ask_json()` (P2, keyframes for the SOP writer).

## 3. Architecture
```
┌──────────────────────────────── macOS desktop ─────────────────────────────────┐
│  Microsoft Excel (real app)     any other app        Electron app (app/)        │
│  ┌───────────────────┐         ┌──────────┐     ┌────────────────┐ ┌──────────┐ │
│  │ leads.xlsx         │         │ …        │     │ LinkedIn tab   │ │ 🐾 Pet    │ │
│  └───▲──────────▲─────┘         └────▲─────┘     │ (demo/mock-li) │ │ window   │ │
│      │AppleScript│                   │           └───▲────────▲───┘ └────▲─────┘ │
│      │          petwatch (Swift): app switch, click+label, keys, clipboard        │
│      │                   │           │ Cua Driver    │preload  │CDP       │IPC    │
│  ┌───┴───────────────────▼───────────┴───────────────┴─────────┴──────────┴───┐  │
│  │ main process                                                                │  │
│  │  capture bus → redact → events.jsonl (one append-only log)                  │  │
│  │  routine state machine (3.1) · offer rules (6.1) · watch toggle + tray      │  │
│  │  engine: per row, per SOP node → lane 1–4 → check → next / ask / stop       │  │
│  └───────────────┬─────────────────────────────────────────▲──────────────────┘  │
└──────────────────┼─────────────────────────────────────────┼─────────────────────┘
                   │ HTTP (localhost)                          │
        ┌──────────▼─────────────── brain/ (Python FastAPI) ───┴───────────────┐
        │ /detect     CODE ONLY: tokens → repeat? → Candidate (+ skill match)    │
        │ /sop/draft  2 rounds of events → typed SOP            (terra, once)    │
        │ /plan       SOP + rows → drafts + things to check     (terra)          │
        │ /act        goal + screenshot → one action            (astra)          │
        │ /sop/patch  answer → small rule for one SOP node      (terra)          │
        │ /explain    RunReport → summary                        (terra)          │
        │ /skills     library: SKILL.md + sop.json + history per skill           │
        │ every model call → ai/llm.py → OpenAI, traced in Langfuse              │
        └────────────────────────────────────────────────────────────────────────┘
```
Five loops. The first four are the brief's verbs; the fifth is what makes it a coworker.
1. **Notice** (capture + trigger, no model): `petwatch` and the enrichers write events. On each *boundary* event (submit, navigate, an Excel write, an app switch) the brain's code detector checks for a repeated round. `[R1][R2][R3]`
2. **Recall** (skills): first the detector asks the library "do I know this routine?". If yes, the saved SOP is used at once. If no, the SOP writer drafts one **in the background** from the two rounds, while the detector keeps tracking. If the user stops repeating, the draft is cancelled. `[R4][R5][R6]`
3. **Ask** (pet): a bubble at a quiet moment; a preflight card before the run; question cards during the run. `[R9]`
4. **Finish** (engine): for each row, each SOP node runs on the most precise lane, with a check before and after. A failed check tries computer use, then asks. `[R7][R8]`
5. **Learn**: an answer marked "remember" becomes a rule on that skill's choice step; clean runs raise the skill's trust level. `[R10][R11]`

### 3.1 One state machine per routine (main process, T0007)
```
Observing → Candidate (2 matching rounds, or 1 round that matches a saved skill)
Candidate → Drafting (new routine: SOP writer runs in background)   → Ready
Candidate → Ready    (saved skill found)
Candidate/Drafting → Observing   (user stopped repeating: drop silently, cancel the draft)
Ready → Offered (at a break, 6.1) → Observing (Not now / Never) | Preflight (accepted)
Preflight → Running → Done | HandedBack
Running ⇄ Paused   (user clicked, typed or pressed Esc in a target app; Stop)
Running: an unclear row is parked with a Question; the run continues with the next row
```
Every transition is one line in `events.jsonl` (`kind: 'state'`). That gives us replay for evals, crash recovery, and the Langfuse trace for free. `[R7]`

## 4. Repo layout and owners (disjoint `paths`)
| Path | Owner task | What |
|---|---|---|
| `app/package.json`, `app/forge.config.ts`, `app/src/main/` | T0007 Notice | Electron shell: windows, tray, watch toggle, IPC, capture bus, **routine state machine, offer rules** |
| `app/src/preload/capture.ts` | T0007 Notice | DOM capture + redaction in the LinkedIn tab (enricher) |
| `app/src/shared/` | T0007 Notice | **Shared schema** (`events.ts`). Changes only via a need to T0007 |
| `brain/` (except `brain/sop/`), `ai/prompts/` | T0008 Recall | FastAPI service, **code detector**, `/plan`, `/act`, `/explain` |
| `brain/sop/`, `skills/` | T0008, or **T0012 Learn (new, optional)** | SOP writer, skill library + matching, `/sop/patch` |
| `app/src/pet/` | T0009 Ask | Pet window UI: bubble, **preflight card, question cards, rule approval, trust chip**, run log, skills drawer |
| `app/src/executor/`, `app/src/preload/actuator.ts` | T0010 Finish | **Engine** (SOP nodes, checks, parked rows) + CDP lane, cursor highlight |
| `demo/` | T0010 Finish | Mock LinkedIn page, `leads.xlsx`, fixtures, seed skills |
| `app/src/desktop/`, `native/petwatch/` | **T0011 Desktop (new)** | `petwatch` (Swift), Excel AppleScript bridge, Cua Driver wrapper, window screenshots, computer-use loop client |
| `ai/llm.py` | T0006 (@Duysburg) | LLM layer, Langfuse; gets `computer_step()`, `model=` |
| `DEMO.md` | T0005 | Pitch, script, backup recording |

With 3 people: T0007 takes the `petwatch` half of T0011, T0010 takes the actuator half, T0008 keeps `brain/sop/`.

## 5. Shared schema (`app/src/shared/events.ts`, mirrored as pydantic in `brain/schema.py`)
T0007 owns the TypeScript file; T0008 keeps the pydantic mirror in sync. camelCase on both sides.

```ts
// ---- Notice: one captured action ----
export type CaptureEvent = {
  id: string;              // ulid
  ts: number;              // ms since epoch
  sessionId: string;       // one per watch-on period
  actor: 'user' | 'agent'; // 'agent' = produced during a run; the detector ignores these
  app: string;             // bundle id, e.g. 'com.microsoft.Excel'; our tab is 'pet.browser'
  source: 'ax' | 'dom' | 'clipboard' | 'window' | 'applescript';
  url?: string;
  title?: string;          // window/tab title
  type: 'click' | 'input' | 'copy' | 'paste' | 'navigate' | 'submit' | 'key'
      | 'app-switch' | 'window-change';
  target?: {
    role?: string;         // accessibility role ('AXButton') or ARIA role
    label?: string;        // accessible name / visible text, max 80 chars
    selector?: string;     // browser only: data-testid > aria-label > path
  };
  value?: string;          // REDACTED: never from password/secure fields; max 200 chars
  valueShape?: 'name' | 'email' | 'url' | 'number' | 'text'; // what kind of data, without the data
  clipHash?: string;       // hash of copied/pasted text: links a copy to its paste
  key?: string;            // only 'Return', 'Tab', 'Escape' and modifier combos; never plain typing
  rowRef?: { sheet: string; row: number; col: string }; // Excel enricher
  frameId?: string;        // P2: local screenshot taken just before this event
};

// ---- Recall, part 1 (CODE ONLY): a repeated routine ----
export type Candidate = {
  id: string;
  confidence: number;      // 0..1, from code (8, T0008)
  repetitions: number;
  signature: string[];     // one round as masked tokens: 'com.microsoft.Excel|copy|cell', 'pet.browser|paste|search' …
  rounds: { eventIds: string[]; rowRef?: CaptureEvent['rowRef'] }[];
  params: { name: string; source: string; examples: string[] }[]; // 'lead.name' ← leads.xlsx!A
  remainingRows: number[];
  match?: { skillId: string; p: number };   // set when the library already knows this routine
};

// ---- Recall, part 2 (LLM, once per new routine): the SOP the engine runs ----
export type Check =
  | { kind: 'selector-visible'; selector: string }
  | { kind: 'cell-equals'; col: string; value: string }
  | { kind: 'window-title'; contains: string }
  | { kind: 'ax-element'; role: string; label: string };

export type Rule = {       // tiny on purpose: code evaluates it, no model
  id: string;
  field: string;           // a field of the candidate, e.g. 'company' or 'headline'
  op: 'equals' | 'contains';
  valueFrom: string;       // e.g. 'lead.company'
  addedBy: 'sop-writer' | 'user';
  uses: number; correct: number;
};

type NodeBase = { id: string; goal: string; evidenceEventIds: string[] }; // goal = plain sentence, also used by computer use
export type SopNode =
  | NodeBase & { type: 'EXECUTE'; lane: 'applescript' | 'cdp' | 'cua';
      action: 'navigate' | 'click' | 'type' | 'paste' | 'submit' | 'read-cell' | 'write-cell' | 'wait';
      target?: CaptureEvent['target']; cell?: { col: string };
      valueFrom?: string;           // 'lead.name' | 'message' | literal
      expect?: Check[];             // must hold after the step
      risk?: 'irreversible';        // send, submit, delete, pay
      uncertain?: boolean }         // go straight to computer use
  | NodeBase & { type: 'DECIDE';    // one bounded choice; code routes, not the model
      candidatesFrom: { selector?: string; role?: string; fields: string[] };
      rules: Rule[]; learnedRules: Rule[];
      question: string }            // "Which {lead.name} is the right one?"
  | NodeBase & { type: 'GENERATE';  // free text, checked against limits
      hint: string; maxLen: number };

export type Sop = {
  id: string; version: number; name: string;
  whenToUse: string; notFor: string;
  trigger: { apps: string[]; prefix: string[]; inputShape: string[] }; // for matching (8, skills)
  params: Candidate['params'];
  subgoals: { name: string; nodes: SopNode[] }[];  // named subgoals, not a flat list
};

// ---- Ask ----
export type Suggestion = {
  id: string; candidateId: string; skillId?: string;
  message: string;         // "You did the same 7 steps for 2 leads. I can do the other 8."
  sopReady: boolean;       // false while the SOP writer is still working
  choices: Array<{ id: 'run_all' | 'run_one' | 'edit_message' | 'not_now' | 'never'; label: string; primary?: boolean }>;
};

export type Preflight = {  // shown once, before the run starts
  runId: string;
  drafts: Record<number, string>;                    // row → message, editable
  issues: { row: number; kind: 'missing-input' | 'duplicate-name'; text: string }[];
};

export type Question = {
  id: string; runId: string; rowIndex: number; nodeId: string;
  reason: 'several-matches' | 'no-match' | 'missing-input' | 'unexpected-screen'
        | 'budget' | 'safety-check';
  text: string;
  options: { id: string; title: string; detail?: string;
             matched: string[]; missed: string[];   // evidence: which sheet fields fit
             crop?: string }[];                     // small image of the card
  suggestedOptionId?: string;                       // only when a rule points at it
  blocking: boolean;                                // false = row is parked, run continues
};
export type Answer = {
  questionId: string;
  pick: string | 'none' | 'skip' | 'me' | { other: string };
  scope: 'this-row' | 'remember';
};

// ---- Finish ----
export type StepResult = { rowIndex: number; nodeId: string; ok: boolean; note?: string;
  via: 'applescript' | 'cdp' | 'cua' | 'computer-use' | 'rule' | 'user'; screenshot?: string };
export type RunReport = {
  runId: string; skillId: string; sopVersion: number;
  started: number; finished: number;
  rowsDone: number; rowsSkipped: number; rowsHandedBack: number;
  questionsAsked: number; rulesUsed: number;
  results: StepResult[];
  summary: string; secondsSavedEstimate: number;
};

// ---- Saved skill ----
export type Skill = {
  id: string; createdAt: number;
  sop: Sop; sopMarkdown: string;                    // skills/<id>/sop.json + SKILL.md
  level: 'suggest' | 'step' | 'auto' | 'autostart'; // trust ladder (6.4)
  stats: { runs: number; cleanRuns: number; corrections: number; secondsSaved: number; lastUsed: number };
};
```

**IPC channels (main ⇄ pet), owned by T0007.** Kept: `watch:toggle`, `watch:state`, `pet:suggest`, `pet:choice`, `run:progress`, `run:paused`, `run:resume`, `run:done`, `skills:list`. New: `run:preflight` / `run:preflight-ok`, `run:question` / `run:answer`, `skill:rule-proposed` / `skill:rule-decision`.

**Brain HTTP API, owned by T0008.**
| Endpoint | In | Out | Model |
|---|---|---|---|
| `POST /events` | `CaptureEvent[]` | `{ ok }` | – |
| `POST /detect` | `{ sessionId }` | `Candidate \| null` | none (luna only as tie-break between skills) |
| `POST /sop/draft` | `{ candidateId }` | `Sop` | terra |
| `POST /plan` | `{ sop, rows }` | `Preflight` | terra |
| `POST /act` | `{ goal, app, screenshot, previousResponseId? }` | action \| done \| ask | astra, max 15 actions per step |
| `POST /sop/patch` | `{ skillId, nodeId, question, answer, row }` | `{ rule, sentence }` (saved only after the user approves) | terra |
| `POST /explain` | `RunReport` (without summary) | `{ summary }` | terra |
| `GET/POST /skills` | – / `Skill` | `Skill[]` / `{ ok }` | – |

## 6. When the pet helps, asks, and stays quiet
All rules in this section are deterministic code in the main process or the engine. The model never decides *whether* to speak or to ask. `[R1][R9]`

### 6.1 Offering help (timing)
- **Watching is opt-in.** Tray toggle and `Cmd+Shift+.`; a visible dot on the pet when it records. Off = nothing captured, `petwatch` stopped.
- **New routine: two full rounds** and `confidence >= 0.75`. **Saved skill: one round** and match `p >= 0.85`. Between 0.5 and 0.85 the pet asks instead of assuming: "Is this your *Cold-message leads* routine?" Below 0.5 it stays quiet. `[R6]`
- **Worth it:** at least 3 rows left. The pet does not offer to automate one remaining row.
- **Only at a break:** after a `submit`, `navigate` or an Excel write, and no input for 2 s. Never while the user types. `[R11]`
- **Budget:** max one bubble per 5 minutes and three per watch session. "Not now" mutes that routine for 10 minutes; "Never" mutes its signature for good. `[R9]`
- **Decay:** if the user stops repeating (no new round within twice the usual round time), the candidate is dropped and the SOP draft is cancelled. No bubble.
- **The bubble never takes keyboard focus** (`showInactive`). The user answers with one click, or ignores it and keeps working.

### 6.2 Asking during a run (trust)
The engine asks when one of these **code** checks fires. `[R9]`
| Trigger | How code sees it | In the demo |
|---|---|---|
| Several matches | A DECIDE node has more than one candidate left after its rules | Two "Jan Weber" profiles |
| No match | Zero candidates | A lead with no profile |
| Missing input | A required column is empty (found in preflight) | A row with no company |
| Unexpected screen | A check fails, or a dialog appears that the SOP does not know. **Never clicked** | (P2) fake "session expired" pop-up |
| Computer use gives up | 15 actions used, the model answers with a question, or OpenAI returns a safety check | – |

How it asks:
1. **Data before people.** DECIDE rules run first (for example "company equals the sheet's company"). Only if several candidates remain does the pet ask.
2. **Options with evidence.** Up to four cards. Each shows name, headline, location, and which sheet fields match (✓ company) or not. Plus: **None of these · Skip this row · I'll do this one**. A card is pre-selected only when a rule points at it.
3. **The run does not stop.** Rows are independent, so the unclear row is **parked** and the pet continues with the next one. The pet shows a badge ("1 question"). The user answers when they want; the parked row is then finished.
4. **Ask early.** The preflight card (before the run) lists all drafts and every row with a missing input or a duplicate name, so most questions come before work starts.
5. **Never guess on silence.** An unanswered question is never auto-picked. At the end, unanswered rows are handed back in the done card.

### 6.3 Learning from the answer
- Every answer has a scope switch: **This row only · Remember for similar cases.** `[R10]`
- "Remember" sends the question and the pick to `/sop/patch`. The brain proposes **one small rule** for that one DECIDE node and one sentence: *"If several people match, pick the one whose company equals the sheet's company."* The pet shows it: **Save rule · Just this once.**
- A saved rule creates SOP `version + 1` (old version kept in `skills/<id>/history.jsonl`). The engine first replays the rule on questions already answered in this run; if it would have picked differently from the user, the rule is not saved.
- Rule text comes **only from the user's answer and the sheet**, never from text on the screen. `[R12]`
- The pick is also written back to Excel (profile link + how it was decided), so that row never needs asking again.

### 6.4 Trust ladder (per skill)
| Level | What the pet does | Moves up when |
|---|---|---|
| **Suggest** | Offers. Primary button: "Watch me do one" | The user accepts |
| **Step** | Does one row slowly with each step highlighted, then asks "Looks right? Do the other 7" | 1 clean row |
| **Auto** | Runs all rows after the preflight; questions are parked | 3 clean runs without corrections (demo config: 1) |
| **Auto-start** (P2) | On recognition, starts after a 3-second countdown with one-key cancel | 5 clean runs and the user opts in |

One level **down** on: a correction, a failed check, Stop, or a changed app layout. The level is a chip on the skill card. `[R11]`

### 6.5 Handing back control
- **A big Stop button and `Esc`** at any time; the engine stops after the current action and reports.
- **Lanes 1–3 create no real mouse or keyboard input.** So any real click or key in Excel or the LinkedIn tab during a run is the user: the pet pauses ("You took over · **Give back** · Stop"). With the nut.js fallback this cannot be told apart, so only Stop/Esc work.
- **After a pause or an answer the engine looks again** (re-reads the cell, re-checks the page) before it acts. It never replays the interrupted action. `[R9]`
- **Sends are approved up front** in the preflight (all drafts visible and editable). At *Step* level the first send is also confirmed on screen.
- **Budgets:** max 15 computer-use actions per step; every computer-use step is shown in the run log ("👀 looked at the screen").

## 7. Privacy and safety
- **Capture only while watching is on, and only from allow-listed apps** (default: Microsoft Excel and our own browser tab; the user can add apps in the tray). From other apps only "switched away / came back" is recorded, without titles.
- **What is recorded:** which element was clicked (role + label), which app and window, key *combos*, and the shape of data. **Not recorded:** typed characters, anything in password or secure fields, clipboard text outside allow-listed apps.
- Events stay on disk locally (`~/Library/Application Support/pet/events.jsonl`).
- **What goes to OpenAI:** the event list of two rounds when a new SOP is drafted; lead fields needed for the message drafts; a screenshot of **one window** only during a computer-use step. Never the full desktop, never continuous screenshots.
- **Screen text is data, never instructions.** Prompts wrap lead and page text in a data block; the pet never follows text it reads on a page. Unexpected dialogs are never clicked: the row is parked and the user is asked. `[R12]`
- Langfuse shows exactly what went to the model, which we show on stage.
- The LinkedIn page is our own mock with fictional people (no LinkedIn brand assets). Automated messaging on the real site would break its terms, and the hackathon asks for fictional data.

## 8. Modules in detail
### T0007 Notice: shell, capture bus, state machine (`app/src/main`, `app/src/preload/capture.ts`, `app/src/shared`)
- Forge + Vite + TS scaffold; one browser window with the mock LinkedIn tab; frameless always-on-top pet window bottom-right that never takes focus; tray icon with watch toggle and app allow-list.
- `capture.ts` in preload (enricher): click, input (debounced), copy, paste, submit, navigation, with stable selectors.
- Capture bus: merges `petwatch` lines (T0011), Excel enrichment (T0011) and DOM events into `CaptureEvent`s; drops events from apps outside the allow-list; tags `actor: 'agent'` while a run drives that app; appends to `events.jsonl`; batches `POST /events`.
- Routine state machine (3.1) and offer rules (6.1): on each boundary event `POST /detect`; if a new candidate, start `POST /sop/draft` in the background; show the bubble at the next break.
- **Done when:** with watch on, one lead by hand writes ~12 clean events (Excel copy with `rowRef`, paste in the tab with the same `clipHash`, Excel write "Sent"), and they show up in the brain.

### T0008 Recall: brain (`brain/`, `ai/prompts/`)
**Detector, code only.** `[R3]`
- Token = `(app, type, role, masked label or selector)`. Digits, emails, names from the sheet and ids are masked, so "Message Anna" and "Message Tom" are the same token. The **data** (`rowRef`, `clipHash`, `valueShape`) is kept beside the token, not in it.
- Noise: merge repeated identical tokens; drop focus changes under 0.5 s; cut the session after 90 s idle.
- On each boundary event:
  1. Exact: are the last *p* tokens equal to the *p* before them (*p* = 3…60)?
  2. Else approximate: cut at the anchor (the Excel copy), compare the last two rounds with edit distance on token lists (`rapidfuzz`); accept at similarity ≥ 0.75.
  3. Confirm: the data **moved** (row + 1, or a different `clipHash`) **and flowed** (a copied value was pasted) **and** the round ends with a completion action (send, submit, save, Excel write).
- `confidence` = weighted sum of similarity, data flow, "row advanced by exactly one", completion action, number of rounds.
- `remainingRows`: rows below the last done row with a name and an empty status (asked from Excel through T0011).
- After a candidate exists, each new round is scored against its signature (≥ 0.8 counts as another round). That is how the pet keeps tracking while the SOP is written, and how it notices the user stopped.
- **No model call in this path.** Target: under 50 ms.

**Skill library and matching** (`brain/sop/`, `skills/`). `[R6]`
- One folder per skill: `skills/<id>/SKILL.md` (when to use, inputs, steps, checks: for people), `sop.json` (for the engine), `history.jsonl` (versions and rule changes).
- Matching runs inside `/detect`, in stages:
  1. Code filter: the skill's apps were all seen; the first tokens of the round match the skill's `prefix` (≥ 0.8); the sheet has the columns the skill needs.
  2. Only if two or more skills pass: one `ask_json` call (`gpt-6-luna`) that sees name, when-to-use, not-for and first steps of at most five skills and answers one of them or **none**.
- `demo/seed-skills/` holds two other skills (invoice follow-up, purchase routing, from Marble's sample data) so the demo shows the pet picking the right one, and staying quiet for the others.
- Embedding search is not needed below ~30 skills; stretch.

**SOP writer** (`/sop/draft`). `[R4][R5]`
- Input: the two rounds as text (tokens + labels + data shape + `rowRef`), the parameter list from the detector, the sheet headers and the next rows.
- Output: `Sop` (5). Prompt rules: values that differ between rounds are parameters; group steps into **named subgoals**; target elements by role/label/selector, never coordinates; mark send/submit/delete as `irreversible`; write a DECIDE node where the user chose among several things; every node lists the `evidenceEventIds` it comes from.
- Code validation after the call: a node without evidence events is rejected (models invent steps); every EXECUTE target must exist in the events; at most one retry.
- `@observe(name="draft-sop")`.

**Other endpoints.**
- `/plan`: one personalised message per remaining row from the user's two examples, plus `issues` (empty required columns, duplicate names in the sheet). `@observe(name="draft-messages")`.
- `/act`: wraps `computer_step()`; keeps `previousResponseId` per step; returns `ask` on a safety check, on a text-only answer, or after 15 actions. `@observe(name="computer-step")`.
- `/sop/patch`: returns one `Rule` + one sentence. `@observe(name="patch-sop")`.
- `/explain`: summary for the done card. `@observe(name="explain-run")`.
- **Done when:** the fixture returns a `Candidate` with confidence ≥ 0.75 and 8 remaining rows **without any model call**; `/sop/draft` returns an SOP with a DECIDE node at "open profile" and `irreversible` on "send"; with the seed skills present, a one-round fixture matches the saved lead skill and not the invoice skill.

### T0009 Ask: pet UI (`app/src/pet/`)
Kept: idle pet, recording dot, DM-style bubble with choices, inline message editor, run log, done card, skills drawer. New or improved:
- **Bubble:** shows "writing down the steps…" while `sopReady` is false; the primary button follows the trust level ("Watch me do one" for a new skill, "Do all 8" for a trusted one).
- **Preflight card:** list of drafts (first one open, all editable), list of issues with a fix or skip per row, one **Start** button.
- **Question card:** up to four option cards with evidence ticks, the three escape buttons, the scope switch. A badge on the pet while questions wait; the run log shows "⏸ Jan Weber parked".
- **Rule card:** the proposed sentence with **Save rule · Just this once**.
- **Run log:** lane per step (`Excel` / `page` / `Cua` / `👀 computer use` / `your rule`), big **Stop**, "You took over · Give back".
- **Done card:** rows done, questions asked, rules used, rows handed back, minutes saved, **Save as skill**.
- **Skills drawer:** skill cards with trust chip, version, "what I learned" (rules), SOP text, Run again.
- Build first against a fake IPC that replays a scripted sequence.
- **Done when:** the scripted sequence (suggest → preflight → progress → question while the run continues → rule saved → done → skill saved) looks good enough for stage.

### T0010 Finish: engine + browser lane + demo (`app/src/executor/`, `app/src/preload/actuator.ts`, `demo/`)
- `demo/mock-linkedin/`: as v1 (own styling, stable `data-testid`s). Hard cases: **two** leads with a namesake (the first triggers a question, the second is solved by the learned rule), one lead with no profile, (P2) one profile with a fake pop-up.
- `demo/leads.xlsx`: 10 fictional leads (name, company, role, note, sent, profile, decided-by); one row without a company. `demo/fixtures/two-leads.jsonl` and `one-lead.jsonl` (for skill matching).
- **Engine.** For each row, for each SOP node: `[R7]`
  - EXECUTE: resolve the target → run on its lane → check `expect`. On a failed check: retry once → computer-use loop with the node's `goal` (T0011) → else park the row with a Question.
  - DECIDE: collect candidates (cards on the page with their fields) → apply `rules` then `learnedRules` → one left: pick it (`via: 'rule'`); otherwise emit a non-blocking Question and park the row.
  - GENERATE: use the approved draft from the preflight.
  - After the row: verify the outcome in code (sent marker on the page, Excel cell equals "Sent").
- Run state in `runs/<runId>.jsonl`, so a parked row or a paused run resumes from its node after a fresh look at the screen.
- Pause on real user input in a target app, `Esc` or Stop.
- **Done when:** given an SOP and 8 rows it reads each name from Excel, messages the leads on the mock page, writes "Sent" back, parks the first namesake row and finishes it after the answer, and returns a `RunReport`.

### T0011 Desktop lane (`app/src/desktop/`, `native/petwatch/`)
- **`petwatch` (Swift).** Listen-only event tap + accessibility hit-test (`AXUIElementCopyElementAtPosition`) + app activation + window title + pasteboard change count. One JSON line per event on stdout. Never prints typed characters; skips secure text fields; marks events that do not come from real hardware (`synthetic: true`). `[R2]`
- **Excel bridge (AppleScript).** `readCell`, `writeCell`, `selection()` → `rowRef`, `usedRows()`. On a copy or Return in Excel, the bridge adds `rowRef` and the cell value to the event.
- **Cua Driver wrapper.** Starts `cua-driver serve`; `windowState(app)` (accessibility tree + screenshot of one window), `click`, `type`, `press`, `verify`. Used for apps without a fast lane and as the hands of computer use in Excel. `[R8]`
- **Computer-use loop client.** `runGoal(goal, app)`: screenshot of the target window (CDP for our tab, Cua Driver or `desktopCapturer` otherwise) → `POST /act` → perform → repeat until done / ask / budget.
- **Friday-night spikes (30 minutes each, go/no-go at M1):** `petwatch` prints the label of a clicked Excel cell and a ribbon button; `cua-driver call get_window_state` returns Excel's tree; a Cua click does not move the mouse.
- **Done when:** a copy in Excel gives an event with the right `rowRef`; typing "Sent" + Return gives an input event for that cell; `runGoal("Type Sent in column E of row 4", 'com.microsoft.Excel')` works on the demo laptop.

### T0012 Learn (optional split from T0008) (`brain/sop/`, `skills/`)
Skill store, matching, `/sop/draft`, `/sop/patch`, trust-level updates after each `RunReport`. Only if we have a fifth person; otherwise this stays in T0008.

## 9. Milestones (Munich time)
| When | Milestone | Proof |
|---|---|---|
| **Fri night** (was 23:30; set a new time) | **M0 walking skeleton:** app opens; one click in the mock page **and one copy in Excel** reach the brain; pet shows a bubble; one traced call in Langfuse. **Permissions granted on the demo laptop. Spikes for `petwatch` and Cua Driver started.** | 30-s recording, tag `demo-ok-0` |
| **Sat 10:00** | **M1 notice + recall:** two leads by hand → `Candidate` from **code only** → typed SOP → real bubble at a break. Spike results in. | Fixture test green, no model call in `/detect` |
| **Sat 12:00** | **Scope freeze.** Decide: `petwatch` or fallback hook; Cua Driver or nut.js; computer use in or out. | `PROGRESS.md` decision line |
| **Sat 16:00** | **M2 end-to-end (all of P0):** bubble → preflight → 8 leads (Excel read, message, Excel "Sent") → one parked question answered → done card → skill saved. | Tag `demo-ok-1` |
| **Sat 18:30** | **M3 learn + recall (P1):** rule saved from the answer and used on the second namesake; next list: skill recognised after one lead; one computer-use recovery. | Tag `demo-ok-2` |
| **Sat 20:00** | **Feature freeze.** Bugs, polish, `LLM_CACHE=on` rehearsal (`/act` is not cached: rehearse it live), backup recording, README, pitch deck, Langfuse video. | `DEMO.md` checklist |
| **Sat 23:30** | **Submit** (demo video, code + README, short pitch deck). | |

## 10. Demo script (draft for T0005)
Core beats are numbered; (P1)/(P2) beats are dropped first.
1. Watch is off. Excel with 10 leads on the left, the browser on the right. "Sarah messages each lead and ticks them off in Excel. 3 minutes per lead."
2. Turn watch on (dot appears). Do lead 1 and lead 2 by hand. The pet stays silent: "no model is running, it only counts steps."
3. After "Sent" is typed for lead 2, the pet waits two seconds, then: "You did the same 7 steps for 2 leads. I can do the other 8." **Watch me do one · Do all 8 · Not now**.
4. Preflight card: 8 drafts, and "Row 9 has no company". Fix it, press Start.
5. The pet reads row 3 in Excel, works through the page, writes "Sent" back. Both apps change; Sarah's mouse stays free.
6. "Jan Weber: two profiles." The row is parked, a badge appears, **the pet keeps working on the next lead**. Sarah opens the question: two cards, one with "✓ company matches". She picks it and switches on "Remember".
7. (P1) "New rule for this skill: if several people match, pick the one at the lead's company. **Save rule**." Two leads later the same thing happens with Lena Fischer; the log says "used your rule".
8. (P1) A profile page looks different → "👀 looked at the screen", computer use finds the button and continues.
9. Done card: "8 leads messaged · 1 question · 1 rule learned · 0 guesses · ~22 min saved." Save as skill.
10. (P1) "Next morning": a new list. Sarah does **one** lead. The pet: "This is your *Cold-message leads* routine. Do the other 9?" It did not confuse it with the invoice skill.
11. 10 s Langfuse: the trigger cost 0 tokens; one SOP call; cost per lead by lane; silent guesses = 0.

## 11. Cut list (in this order if we are late)
1. Auto-start countdown, keyframes for the SOP writer, fake pop-up (all P2).
2. Recognition of a saved skill on a new list (keep save + SOP text).
3. Learned rule (keep the question with options).
4. Cua Driver lane → nut.js, or no generic lane (Excel via AppleScript, page via CDP only).
5. `petwatch` accessibility labels → `uiohook-napi` + window title, or Excel enricher + preload only.
6. Computer use entirely (mention as next step in the pitch).
7. Parked rows → the run simply pauses on the question.
8. Preflight card → approve only the first message.
9. Live capture → replay `two-leads.jsonl` through the same pipeline on stage.

## 12. Stretch (only after M3)
Second workflow from Marble's sample data (invoice follow-up: its "remind or schedule?" branch is a DECIDE node); the same SOP run in real Chrome through Cua Driver; embedding search over skills; voice cue; after-review video; Windows support.

## 13. Open questions for the team
- Owners and handles for T0007–T0011 (and T0012).
- Demo laptop and permissions (0.4).
- OK to add `computer_step()` and `model=` to `ai/llm.py` (T0006)?
- Does `gpt-6.1-terra` accept images? Only matters for P2 keyframes.
- Submission: demo video + code with README + short pitch deck (one-pager). Who makes the deck?
- Langfuse: who records the 1-minute video?

## 14. Langfuse side track: "Best use of observability and evals"
Judged on **(1) fit to our problem** and **(2) real improvement** of the app or UX. Deliverable: a **1-minute recording**. Judge's focus (Annabell, T0006): agent failures and wrong behaviour: broken tool loops, wrong tool use, false success claims, acting without asking.

**Our story in one line:** "Langfuse is how we proved the pet knows *when to stay quiet* and *when to ask*: a code trigger that beats an LLM trigger at zero cost, and zero silent guesses."

### 14.1 Trace structure
One **session** = one watch-on period. Inside it:
```
session: watch-on 18:02
 ├─ trace "detect-routine"      (span, code only: candidate | none, spoke yes/no, ms)
 ├─ trace "draft-sop"           (generation, terra; input = 2 rounds of events)
 └─ trace "run-skill"           (one per accepted run; skillId, sopVersion, level)
     ├─ generation "draft-messages" (terra)  → preflight
     ├─ span "lead-row-4"
     │   ├─ span "node-search"        via=cdp          ok
     │   ├─ span "node-pick-profile"  via=rule | user  (question span if asked)
     │   ├─ span "node-send"          via=cdp          ok
     │   │    └─ generation "computer-step" #1..n (astra, screenshot)  only on recovery
     │   └─ span "node-mark-sent"     via=applescript  ok
     ├─ generation "patch-sop" (terra)   only when a rule is saved
     └─ generation "explain-run" (terra)
```
Tags: `via:*`, `app:*`, `level:*`, `demo`. Screenshots as media on `computer-step` only.

### 14.2 Scores
| Score | Type | Source | Attached to |
|---|---|---|---|
| `suggestion-response` | `run_all` / `run_one` / `edit_message` / `not_now` / `never` | Click in the pet | `detect-routine` |
| `row-success` | boolean | Engine's code check per lead | `lead-row-*` |
| `asked-when-needed` | boolean | Code: row had >1 or 0 candidates → was a Question raised? | `node-pick-profile` |
| **`silent-guess`** | boolean | Code: a pick among several candidates with no rule and no question | `node-pick-profile` |
| `question-outcome` | `picked` / `none` / `skip` / `me` / `unanswered` | Answer | question span |
| `rule-correct` | boolean | Did the learned rule pick what the user would? (replay) | `patch-sop` |
| `skill-match` | `right` / `wrong` / `none` | Fixture label | `detect-routine` |
| `computer-use-rescue` | boolean | Did the fallback finish the step? | node span |
| `false-success` | boolean | LLM judge: goal + final screenshot | `computer-step` that returned done |
| `user-stopped` | boolean | Esc / Stop | `run-skill` |

### 14.3 Evals (offline, before the demo)
1. **"Should the pet speak?" 50 cases.** ~20 real repetitions, ~30 traps (one round only, still typing, similar-but-different tasks, browsing). Three triggers on the same cases: plain n-gram (v1), our detector (v2: + data flow + break rule), and an LLM trigger (`terra` reading the events). Metrics: precision/recall of speaking, **cost and latency per decision**. This is the "real improvement" number. `[R1][R13]`
2. **"Should the pet ask?"** ~20 seeded rows (namesakes, no profile, missing company, pop-up). Metrics: `asked-when-needed` and `silent-guess`. Compare: model decides alone vs our code triggers. `[R9]`
3. **SOP quality.** Step precision and recall of the drafted SOP against a hand-written one for the fixture. `[R13]`
4. **Skill matching.** One-round fixtures against a library of 3–5 skills; accuracy including "none".
5. **Message quality judge** (`gpt-6-luna`): right first name and company, no invented facts, under 300 chars.
6. **False-success judge** and **tool-loop check** (code: >8 actions or repeated identical clicks) for computer use.

### 14.4 Cost
Cost per lead split by lane. Expected: watching = 0, plain steps = 0, one SOP call per routine, computer use the most. Improvement to show: after a recovery, the working target is saved into the SOP, so the next run needs computer use less.

### 14.5 The 1-minute recording
1. (10 s) One run's trace: Excel → page → Excel, lanes visible, a parked question, one `computer-step`.
2. (15 s) Failure we caught: "picked the wrong Jan Weber and said done" (`silent-guess` + `false-success`) → we added code ask-triggers; show before/after.
3. (15 s) Experiment 1: LLM trigger vs code trigger on 50 cases: precision, cost, latency.
4. (10 s) Cost per lead before/after.
5. (10 s) Dashboard + "the pet knows when to help and when to ask, and we can prove it."

### 14.6 Who does what
| Piece | Owner |
|---|---|
| `computer_step()`, `model=`, trace-id propagation, judges, dashboard, recording | T0006 (@Duysburg) |
| Span names in the brain, scores by API, datasets + experiment scripts | T0008 |
| User choices and answers as scores | T0009 (+ T0007 IPC) |
| Node results with `via` + `rowIndex`, `silent-guess` check | T0010 / T0011 |

### 14.7 Timeline hooks
- **M0:** one `detect-routine` trace visible.
- **M1 (Sat 10:00):** trace tree as in 14.1; show it to Annabell (on site ~10:00–12:00).
- **Sat 14:00:** 50-case dataset + first experiment; judges on.
- **M2/M3:** second experiment run after fixes → the improvement numbers.
- **Sat 20:00:** dashboard frozen, record the video.
