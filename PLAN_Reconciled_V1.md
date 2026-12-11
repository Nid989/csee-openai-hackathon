# PLAN Reconciled V1: "Pet", a desktop coworker that autocompletes repetitive tasks

> **Marble Cognition track** ("Task Autocomplete for knowledge work") + **Langfuse side track** ("Best use of observability and evals").
> **Demo due:** Sat 12.12, 23:59 (submit 23:30).
> **Status:** Reconciled build plan merging [PLAN_Gerrit.md](PLAN_Gerrit.md), [nidhir/PLAN.md](nidhir/PLAN.md), and [tasks/T0011-langfuse-online-evals-video.md](tasks/T0011-langfuse-online-evals-video.md). [PLAN.md](PLAN.md) remains the original reference. Rules from [AGENTS.md](AGENTS.md) apply.

---

## 0. Reconciliation Summary (What We Kept, Merged, and Cut)

| Decision | Source | Why |
|---|---|---|
| **Python-unified backend** (`sensor/`, `brain/`, `executor/`) + **thin Electron Pet UI** (`app/`, WebSocket) | `PLAN_Gerrit.md` | Single language for all data, schemas, Playwright, AppleScript, and `ai/llm.py`. Zero TS↔Python schema mirroring; full pipeline testable in `pytest` without Electron. |
| **Real Chrome (Playwright CDP) + Real Excel (AppleScript)** | `PLAN_Gerrit.md` | Credible "real computer use" for Marble without rebuilding a browser in Electron or relying on fragile OS-wide mouse hooks. |
| **Code-only trigger while watching (0 tokens)** | `nidhir/PLAN.md` | Deterministic, <50 ms, avoids LLM over-triggering, and gives a clear Langfuse cost/precision win ("code trigger vs. LLM trigger"). |
| **Two required flows: Discovery + Recall (reordered columns) + Explicit Save vs. Just-this-once** | `PLAN_Gerrit.md` | Directly answers *"use traces of past runs"* and trust without needing an artificial 4-level autonomy ladder. |
| **Typed SOP (`EXECUTE` / `DECIDE` / `GENERATE` + `Check[]`)** | `nidhir/PLAN.md` | Deterministic replay with pre/post checks; isolates LLM calls to drafting, text generation, and bounded recovery. |
| **Preflight card + Parked non-blocking questions with evidence ticks + Per-skill rule learning (`/sop/patch`)** | `nidhir/PLAN.md` | High-impact coworker UX: surfaces missing inputs early, parks ambiguous rows without halting the batch, and learns a scoped rule to auto-resolve the second namesake. |
| **DOM outcome verification + local action ledger** | `PLAN_Gerrit.md` | Never infers success from a click; verifies outgoing message before Excel `"Sent"` write-back and prevents duplicate sends on resume/retry. |
| **Bounded computer-use recovery (`gpt-6.3-astra`)** | `nidhir/PLAN.md` | P1 fallback lane on failed checks only (never the happy path), capped at 15 actions, isolated so `LLM_CACHE=on` still covers the main flow. |
| **Strict alignment with shipped [T0006](tasks/T0006-langfuse-tracing-evals.md) / [T0011](tasks/T0011-langfuse-online-evals-video.md)** | `T0011` (`@Duysburg`) | Keeps shipped `ai/llm.py` helpers, trace names (`pet-suggestion`, `explain-run`), and 8 fixed score names. Resolves task ID collisions (`T0011` stays Langfuse, `T0012` stays Plan). |
| **Cut from scope** | Both | Swift `petwatch` binary (use Python adapters + optional PyObjC probes instead), 4-level trust ladder, `nut.js` real-mouse hijacking, Electron browser tab for LinkedIn. |

---

## 1. Product & Two Core Flows

While watching is on, the pet observes work in allowlisted apps with **plain code (0 LLM tokens)**, recognizes a saved skill or discovers a new routine, confirms scope and drafts before acting, verifies every outcome, parks ambiguous rows so work keeps moving, learns scoped rules from user answers, and saves a routine only when explicitly approved.

| | **Recall a saved skill** | **Discover a new routine** |
|---|---|---|
| **Trigger (code only)** | 1 round (or prefix up to a distinguishing action) aligns with one saved skill, and sheet headers satisfy `required_columns` | 2 completed, verified task instances on distinct records align step by step with copy→paste data flow, and no saved skill matches |
| **Ask** | *"Use your saved outreach routine for the remaining leads?"* | *"You messaged 2 leads the same way. Should I do the other 8?"* |
| **Preflight & approval** | Confirm scope, drafts, and flagged issues (e.g. missing company) | Confirm inferred steps, scope, drafts, and flagged issues |
| **During run** | Execute via typed SOP; park ambiguous rows; apply learned rules | Same executor; user answers can propose a scoped rule for the skill |
| **After run** | Report verified/failed/skipped/handed-back counts; **no save prompt** | Report counts, then ask *"Remember this routine for next time?"* |
| **Memory** | Keep existing skill (or increment version if a new rule was approved) | **Save as skill** persists `sop.json` + `SKILL.md`. **Just this once** or dismiss discards candidate. |

**Primary demo use case:** A sales rep has a 10-lead list open in **Microsoft Excel** (`demo/leads.xlsx`). For each lead they copy the name, search it in **real Chrome** on our mock networking site (fictional people, no brand assets), open the profile, click "Message", send a first-name greeting, and mark `"Sent"` in Excel. The list includes **two namesakes** (Jan Weber, Lena Fischer — the first triggers a parked question + learned rule, the second is auto-resolved by the rule) and **one row with a missing company** (caught in preflight).

**Stretch transfer test (P2):** Run the same detector/executor on Marble's invoice desk in Chrome (branching on *"reminder or schedule?"* as a `DECIDE` node).

---

## 2. Stack Decision

| Layer | Choice | Why |
|---|---|---|
| **Sensor, Brain, Executor** | **Python** (single `uv` project) | One language for schemas, Playwright (`connect_over_cdp`), Excel AppleScript (`osascript`/xlwings), optional PyObjC probes, optional Cua Driver, and `ai/llm.py`. |
| **Pet Window** | **Electron + TypeScript + React** (`app/`) | Frameless, always-on-top window (`showInactive` — never steals keyboard focus), tray icon, global shortcut `Cmd+Shift+.`. Thin UI talking JSON over localhost WebSocket. |
| **Observation & Execution Lanes** | **Lane 1:** AppleScript (Excel) · **Lane 2:** Playwright CDP (Chrome) · **Lane 3 (P2):** Cua Driver (generic macOS AX) · **Lane 4 (P1):** OpenAI Computer Use (`/act`, `gpt-6.3-astra`) | Most precise tool first. Lanes 1–3 cost 0 tokens and do not hijack the user's mouse; Lane 4 runs only on failed checks or explicit `uncertain` steps. |
| **LLM Layer** | **`ai/llm.py`** (all calls traced in Langfuse, cacheable via `LLM_CACHE=on`) | Single entry point per `AGENTS.md`. No OpenAI SDK clients in TypeScript. |

### Model Routing (via `ai/llm.py`)
| Step | Model | Frequency |
|---|---|---|
| Watching & `/detect` (trigger + skill filter) | **None (code only)** | Every boundary event (<50 ms, 0 tokens) |
| Skill match tie-break | `gpt-6-luna` | Only when ≥2 saved skills pass the code filter |
| `/sop/draft`, `/plan`, `/sop/patch`, `/explain` | `gpt-6.1-terra` | Once per new routine / run / saved rule |
| `/act` (computer-use recovery, P1) | `gpt-6.3-astra` | Failed checks only (max 15 actions/step) |

**Needs to T0006 (`@Duysburg`) for `ai/llm.py`:**
- Add optional `model: str | None = None` override to `ask()` / `ask_json()` (for `gpt-6-luna` tie-break).
- Add `computer_step()` helper (for P1 `gpt-6.3-astra` `/act` recovery). Not blocking P0.

---

## 3. Architecture & State Machine

```text
 User's Real Apps (allowlisted)                Pet (Electron + React, thin UI)
 ┌──────────────────┐  ┌──────────────────┐    ┌────────────────────────────────┐
 │ Real Chrome      │  │ Real Excel       │    │ 🐾 Bubble / Preflight / Parked │
 │ (demo profile,   │  │ (leads.xlsx)     │    │    Questions / Run Log / Skills│
 │  mock site)      │  │                  │    └───────────────▲────────────────┘
 └────────┬─────────┘  └────────┬─────────┘                    │ WebSocket (JSON)
          │ CDP                 │ AppleScript                  │ ws://127.0.0.1:8787/pet
 ┌────────▼─────────────────────▼─────────── sensor/ (Python) ─┼────────────────┐
 │ Scoped Chrome DOM observer + Excel selection/inventory/poll │                │
 │ Optional PyObjC focus/takeover probe → redact → Observation │                │
 └──────────────────────────────┬──────────────────────────────┼────────────────┘
                                │ in-process queue             │
 ┌──────────────────────────────▼─────────── brain/ (Python) ──┴────────────────┐
 │ L1 Normalize + Value Provenance (code)                                       │
 │ L2 Segment into TaskInstances per record ID (code)                           │
 │ L3 Code Detector & Skill Matcher (0 tokens) → Candidate / Matched Skill      │
 │ L4 Deterministic Gate: decide(state) → quiet | offer (traced in Langfuse)    │
 │ LLM (on candidate/run only): /sop/draft, /plan, /sop/patch, /explain, /act   │
 │ Skill store: skills/<id>/sop.json + SKILL.md + history.jsonl                 │
 └──────────────────────────────┬───────────────────────────────────────────────┘
                                │ Approved RunPlan (Typed SOP + drafts)
 ┌──────────────────────────────▼────────── executor/ (Python) ─────────────────┐
 │ Per row × SopNode: EXECUTE (CDP / AppleScript / Cua) | DECIDE | GENERATE     │
 │ Pre/post Check[] → failed check → P1 /act recovery → else park Question      │
 │ DOM outcome verification + action ledger → Excel "Sent" write-back           │
 └──────────────────────────────────────────────────────────────────────────────┘
```

### Routine State Machine (owned by `brain/`)
```text
Observing ──(2 verified rounds, or 1 round + skill match)──▶ Candidate
Candidate ──(new routine: /sop/draft in background)────────▶ Drafting ──▶ Ready
Candidate ──(saved skill matched)──────────────────────────▶ Ready
Candidate / Drafting ──(decay: user stops repeating)───────▶ Observing (silent drop)
Ready ──(break + 2s idle + cooldown ok)────────────────────▶ Offered
Offered ──(Not now / Never)────────────────────────────────▶ Observing
Offered ──(Accept)─────────────────────────────────────────▶ Preflight
Preflight ──(Approve)──────────────────────────────────────▶ Running ──▶ Done | HandedBack
Running ⇄ Paused  (Esc / Stop / human takeover / scope loss)
Running: ambiguous DECIDE or unrecovered check parks the row (Question) and continues remaining rows.
```
Every state transition is appended to the session log (`runs/<runId>.jsonl`) for replay, pause/resume, and evals.

---

## 4. Repo Layout & Owners (Disjoint `paths`, No Task Collisions)

| Path | Owner Task | Responsibility |
|---|---|---|
| `sensor/` | **T0007 Notice** | Scoped Chrome CDP observer, Excel AppleScript inventory/polling, optional PyObjC focus/takeover probe, redaction, `sensor/schema.py` |
| `brain/`, `ai/prompts/`, `skills/`, `pyproject.toml`, `uv.lock` | **T0008 Recall** | Normalization, provenance, segmentation, code detector, skill matcher, typed SOP writer, `/plan`, `/sop/patch`, `/explain`, `/act`, WebSocket + feedback server, `brain/schema.py` |
| `app/` | **T0009 Ask** | Electron + React Pet UI: bubble, preflight card, parked question cards with evidence, rule approval card, run log, done card, skills drawer, tray + watch toggle |
| `executor/`, `demo/` | **T0010 Finish** | Typed SOP engine, Playwright Chrome lane, AppleScript Excel lane, DOM outcome verifier, action ledger, P1 computer-use loop client, mock networking site, `leads.xlsx`, Chrome launcher, recorded fixtures |
| `ai/llm.py`, `smoke.py`, `tests/test_llm.py` | **T0006** (`@Duysburg`) | Shared LLM entry point, Langfuse tracing/scoring helpers, optional `model=` & `computer_step()` |
| `evals/`, `docs/langfuse-learnings.md` | **T0011** (`@Duysburg`) | Online evaluators, offline eval datasets & experiments, dashboard, 60-second Langfuse video |
| `DEMO.md` | **T0005** | Pitch, stage script, backup recording |

*Note: `T0011` remains Langfuse and `T0012` remains Plan. If a 6th split is ever needed for `brain/sop/`, create `T0014`.*

---

## 5. Shared Schemas (`sensor/schema.py`, `brain/schema.py`) & Contracts

All schemas live in Python (Pydantic v2, `camelCase` JSON aliases for WebSocket payloads). `app/` consumes JSON without maintaining a parallel backend contract.

```python
# ---- sensor/schema.py ----
class AppRef(BaseModel):
    bundle_id: str                     # "com.google.Chrome", "com.microsoft.Excel"
    name: str
    app_class: Literal["browser", "spreadsheet", "mail", "chat", "docs", "other"]

class Target(BaseModel):
    role: str                          # button, textfield, link, cell, listitem, tab, other
    label: str | None = None           # accessible name / visible text, max 80 chars
    landmark: str | None = None        # enclosing form/pane/heading
    selector: str | None = None        # CSS selector / AX path (replay hint)
    via: Literal["dom", "app", "ax", "vision"]

class Observation(BaseModel):
    id: str; ts: int; session_id: str
    actor: Literal["human", "agent"]   # agent observations go to verification only
    kind: Literal["focus", "click", "text_commit", "key_command", "copy", "paste",
                  "selection", "navigate", "submit", "outcome", "idle"]
    app: AppRef
    context_id: str                    # session-scoped tab or workbook context
    url: str | None = None
    doc_ref: str | None = None
    target: Target | None = None
    text: str | None = None            # redacted, max 200 chars
    clip_hash: str | None = None       # session-keyed digest linking copy → paste
    value_shape: Literal["name", "email", "url", "number", "text"] | None = None
    key: str | None = None             # commands only: Cmd+C/V/S/Z, Enter, Tab, Esc
    cell: dict | None = None           # {book, sheet, record_id, row, col, header}
    outcome: dict | None = None        # {state: verified|failed|unknown, record_id, evidence}

# ---- brain/schema.py ----
class ValueRef(BaseModel):
    kind: Literal["binding", "constant", "generated", "unknown"]
    source: str | None = None          # e.g. "Leads!header=Name"
    transform: str | None = None       # identity | first_name | lower

class Candidate(BaseModel):            # CODE-ONLY detector output
    id: str
    confidence: float                  # 0..1 deterministic score
    repetitions: int
    signature: list[str]               # masked tokens: "spreadsheet|copy|cell", "browser|paste|search"
    evidence_instance_ids: list[str]
    params: list[dict]                 # [{name, source, examples}]
    remaining_entities: list[str]      # eligible record IDs not done / not in progress
    matched_skill_id: str | None = None
    match_score: float | None = None

class Check(BaseModel):
    kind: Literal["selector_visible", "cell_equals", "url_contains", "dom_message_sent"]
    selector: str | None = None
    col: str | None = None
    value: str | None = None

class Rule(BaseModel):                 # Evaluated in code, never by LLM
    id: str
    field: str                         # e.g. "company", "headline"
    op: Literal["equals", "contains"]
    value_from: str                    # e.g. "lead.company"
    added_by: Literal["sop_writer", "user"]
    uses: int = 0; correct: int = 0

class SopNode(BaseModel):
    id: str; goal: str; evidence_event_ids: list[str]
    type: Literal["EXECUTE", "DECIDE", "GENERATE"]
    lane: Literal["applescript", "cdp", "cua"] | None = None
    action: str | None = None          # navigate, click, type, paste, submit, read_cell, write_cell, wait
    target: Target | None = None
    cell: dict | None = None           # {header: "Status"}
    slot: ValueRef | None = None
    expect: list[Check] = []
    risk: Literal["irreversible"] | None = None
    uncertain: bool = False
    # DECIDE fields
    candidates_from: dict | None = None
    rules: list[Rule] = []
    learned_rules: list[Rule] = []
    question: str | None = None
    # GENERATE fields
    hint: str | None = None
    max_len: int | None = None

class Sop(BaseModel):
    id: str; version: int; name: str
    when_to_use: str; not_for: str
    trigger_apps: list[str]; trigger_prefix: list[str]; required_columns: list[str]
    params: list[dict]
    subgoals: list[dict]               # [{name, nodes: list[SopNode]}]
    message_template: str

class Preflight(BaseModel):
    run_id: str; draft_version: int
    drafts: dict[str, str]             # record_id -> editable message
    issues: list[dict]                 # [{record_id, kind: missing_input|duplicate_name, text}]
    recipients: list[dict]             # [{record_id, name, company}]

class Question(BaseModel):
    id: str; run_id: str; record_id: str; node_id: str
    reason: Literal["several_matches", "no_match", "missing_input", "unexpected_screen", "budget", "safety_check"]
    text: str
    options: list[dict]                # [{id, title, detail, matched: [...], missed: [...]}]
    suggested_option_id: str | None = None
    blocking: bool = False             # False = row parked, run continues

class RunReport(BaseModel):
    run_id: str; origin: Literal["recall", "discover"]; skill_id: str | None
    started: int; finished: int
    verified_ids: list[str]; failed_ids: list[str]; unknown_ids: list[str]
    skipped_ids: list[str]; handed_back_ids: list[str]
    questions_asked: int; rules_used: int
    results: list[dict]                # per-step {record_id, node_id, ok, via, note}
    summary: str; seconds_saved_estimate: int
```

### Source Contract (`T0007`)
`snapshot(scope) → {revision, columns, records: [{id, row, fields, status}]}`.
- Uses a unique record ID column (or stable header-mapped key) and workbook/sheet identity; matches columns by **header name** (so reordered columns work).
- Excludes completed (`Sent`), pending, unresolved, and in-progress records. Never infers unseen rows from clipboard history.

### WebSocket Contract (`ws://127.0.0.1:8787/pet`, per-launch auth token)
- **Watch:** `watch:toggle` (scope: workbook, sheet, Chrome profile/origin) ↔ `watch:state`
- **Offer & Feedback:** `pet:suggest` (`suggestionId`, `origin`, `skillId?`, `sopReady`, `message`, `eligibleCount`, `traceId`, `choices`) → `pet:shown` → `pet:choice` (`suggestionId`, `traceId`, `choice`, `editedText?`)
- **Preflight & Run:** `run:preflight` → `run:approve` (`runId`, `draftVersion`, `drafts`, `skippedIds`) → `run:progress` · `run:question` ↔ `run:answer` (`questionId`, `pick`, `scope: this_row|remember`) · `run:paused` ↔ `run:resume` · `run:cancel` · `run:done`
- **Learn & Skills:** `skill:rule-proposed` ↔ `skill:rule-decision` (`save` | `once`) · `skills:decision` (`save` | `once`, only after completed discovery with ≥1 verified send) · `skills:list`

---

## 6. Timing, Asking, Learning & Control (Deterministic Code)

The LLM **never** decides whether to speak or whether to ask.

### 6.1 When to Offer (Timing)
- **Opt-in watching:** Tray toggle and `Cmd+Shift+.` with visible recording dot. Off = sensor unsubscribed.
- **Recall first:** 1 round (or prefix up to a distinguishing action, e.g. opening Message on a profile — copy + search alone could be research) matching one saved skill (`match_score >= 0.85`, compatible headers). If 2+ skills match, `gpt-6-luna` tie-breaks (with `"none"` allowed); ties stay quiet.
- **Discovery:** 2 verified rounds on distinct record IDs, copy→paste data flow, token similarity ≥ 0.75, ≥ 2 remaining eligible records.
- **Natural break only:** After a verified outcome / submit / Excel write (or empty compose panel for recall) + **2 s idle**. Never while typing or when a modal/dialog is open.
- **Cooldown & non-intrusive UI:** Max 1 bubble per 5 min; *"Not now"* mutes routine for 10 min; *"Never"* stores a permanent suppression key across both modes. Pet uses `showInactive` so it never steals keyboard focus.

### 6.2 When to Ask During a Run (Trust)
Code triggers a `Question` whenever:
1. `DECIDE` leaves **>1 candidate** after `rules` + `learned_rules` (e.g. two Jan Webers) or **0 candidates** (no profile).
2. Preflight finds a **missing required column** (e.g. empty company).
3. A post-step `Check` fails and recovery fails, or an **unexpected dialog/pop-up** appears (**never clicked**).
4. Computer-use hits its 15-action budget, asks a text question, or returns an OpenAI safety check (**never auto-acknowledged**).

**How it asks:** Up to 4 option cards with evidence ticks (`✓ company matches`), plus **None · Skip · I'll do this one**. Because rows are independent, the unclear row is **parked** (badge on pet) while the executor continues with the remaining rows. Unanswered questions are **never auto-picked** — they are handed back in the Done card.

### 6.3 Learning from Answers (`/sop/patch`, P1)
- Every answer has a toggle: **This row only · Remember for similar cases**.
- *"Remember"* calls `/sop/patch` (`gpt-6.1-terra`), which proposes **one small scoped `Rule`** for that `DECIDE` node + a plain-English sentence (*"If several people match, pick the one whose company equals the sheet's company"*).
- Before showing the approval card (**Save rule · Just this once**), code replays the rule against prior answers in this run; if it disagrees, it is rejected.
- Rules are derived **only from the user's answer and sheet columns**, never from untrusted page text. Approved rules increment `sop.version` and append to `skills/<id>/history.jsonl`.

### 6.4 Control & Verification
- **Stop / `Esc` / Human takeover:** Immediately halts dispatch before the next action; reconciles any in-flight send before reporting. After pause or answer, re-reads page/cell state before acting.
- **Verified delivery & ledger (`executor/`):** Before sending, record `(scope, record_id, op)` as `pending` in a local ledger. After clicking Send, verify a matching outgoing message exists in the target conversation DOM. Only then mark `verified` and write `"Sent"` to Excel (verifying the row's record ID first). Never blindly resend a `pending` or `unknown` record.

---

## 7. Privacy & Scope

- **Strict allowlist:** Only the selected Excel workbook/sheet and the dedicated Chrome demo profile + permitted mock origin. Switching to any other tab/app emits only an anonymous context-loss pause; zero content is captured.
- **Redaction before storage:** Never read passwords, `autocomplete="cc-*"`, raw keystrokes, or global clipboard history. Associate copies only with confirmed in-scope source events.
- **No screenshots while watching:** Screenshots are captured **only** of the single target window during a P1 computer-use recovery step, never continuously and never of the full desktop.
- **Prompt-injection boundary:** Page and lead text are wrapped in explicit data blocks; screen text is data, never instructions. Unexpected dialogs are never clicked.
- **Clean skill persistence:** Saved skills store only reusable templates, headers, and rules — never recipient names, emails, row values, or one-off profile picks.

---

## 8. Modules in Detail

### T0007 Notice (`sensor/`)
- Excel adapter (AppleScript): `snapshot(scope)` (headers, stable IDs, rows, status), lightweight selection/copy/write polling to emit `copy` / `text_commit` with `cell` (`rowRef`) and `clip_hash`.
- Chrome adapter (Playwright CDP): attach to T0010's demo Chrome profile, inject scoped DOM observer on permitted origins only (`click`, `text_commit`, `paste`, `navigate`, `submit`, `outcome`), deduplicate events, redact before emitting.
- Route `actor="agent"` observations to verification only.
- Optional parallel probe: PyObjC frontmost-app / takeover / AX coverage.
- **Done when:** One manual lead across real Excel + real Chrome produces ~12 clean, redacted `Observation`s with `clip_hash` linking copy→paste and a verified `outcome`; switching to another Chrome tab produces zero content.

### T0008 Recall (`brain/`, `ai/prompts/`, `skills/`, `pyproject.toml`, `uv.lock`)
- L1–L2 (code): normalize observations, bind values via `clip_hash` + sheet headers, segment into `TaskInstance`s per `record_id` (handling interleaved A→B→A and abandoned drafts).
- L3 (code): deterministic detector (masked tokens, exact or `rapidfuzz` ≥ 0.75 similarity, copy→paste flow, verified completion) + skill matcher (apps + prefix + headers; `gpt-6-luna` tie-break only if ≥2 match). **0 LLM calls while watching.**
- L4 (code): `decide(state)` gate applying timing/cooldown rules, traced in Langfuse.
- LLM endpoints (all via `ai/llm.py`): `/sop/draft` (validates `evidence_event_ids` in code), `/plan` (drafts + preflight issues), `/sop/patch` (P1 rule learning), `/explain` (summary + `SKILL.md`), `/act` (P1 computer-use wrapper).
- WebSocket server (`/pet` on `8787`) + unified feedback scoring handler (`pet:choice` and `POST /feedback`).
- **Done when:** `two-leads` fixture produces a `Candidate` with **0 LLM calls** → valid typed `Sop` with a `DECIDE` node; `noisy` fixture returns `quiet`; after save + restart, `fresh-sheet-reordered` triggers recall with the saved `skill_id`.

### T0009 Ask (`app/`)
- Electron + Vite + React frameless pet window (`showInactive`), tray toggle, `Cmd+Shift+.`, recording dot.
- UI states: idle pet, DM-style suggestion bubble, Preflight card (editable drafts + flagged issues), active Run log (lane tags + big Stop button + parked-question badge), Question card (evidence ticks + `Remember` toggle), Rule approval card, Done card (verified/failed/skipped/handed-back + Save as skill on discovery only), Skills drawer.
- Develop first against a scripted fake WebSocket server.
- **Done when:** Scripted rehearsal passes discovery, decline, preflight edit, parked question + rule approval, stop/handback, explicit save, no-save, and recall without a repeat save prompt.

### T0010 Finish (`executor/`, `demo/`)
- `demo/mock-linkedin/`: clean custom-styled mock site with stable `data-testid`s, search, results, profile, message dialog, conversation list; hard cases: two namesakes (Jan Weber, Lena Fischer), one missing profile (separate negative fixture), one altered-selector profile (for P1 recovery), optional fake pop-up (P2).
- `demo/leads.xlsx` (10 fictional leads + unique `LeadID` + `Status` col, 1 missing company) + `demo/leads-fresh-reordered.xlsx` (5 new leads, reordered columns) + Chrome demo-profile launcher + recorded fixtures (`two-leads`, `noisy`, `fresh-sheet-reordered`).
- Typed SOP executor: Playwright CDP lane, Excel AppleScript lane (`write_cell` `"Sent"` only after DOM verification), `DECIDE` rule evaluator + row parking, local action ledger, `Esc`/Stop/takeover handling, P1 `/act` computer-use recovery client.
- **Done when:** Replays an approved SOP on 8 leads in real Chrome + real Excel, parks the first namesake, finishes the rest, resumes the parked row, writes `"Sent"` only for verified deliveries, and prevents duplicate sends on retry/cancel.

---

## 9. Build Tiers, Platform Probes & Milestones

### Platform Probes First (15–30 min on demo Mac, parallel with M0)
1. **Excel AppleScript (`T0007` + `T0010`):** Read selection, read headers/rows, write `"Sent"` without stealing focus. *Fallback:* `openpyxl` snapshot + clipboard watcher if AppleScript polling is flaky.
2. **Chrome CDP (`T0007` + `T0010`):** Launch demo profile with `--remote-debugging-port`, attach Playwright, observe + drive mock site.
3. **Optional (`T0007` / `T0010`):** PyObjC takeover detection; Cua Driver `get_window_state` on Excel (P2 only).

### Build Tiers
- **P0 (Core End-to-End):** Real Chrome + Real Excel adapters · code-only detector (0 tokens) · typed SOP · Discovery + Recall (reordered sheet) · Preflight card · parked question with evidence ticks · DOM verification + ledger + Excel `"Sent"` write-back · explicit Save vs. Just-this-once · `T0011` Langfuse traces & code/LLM scores.
- **P1 (Differentiators):** Per-skill rule learning (`/sop/patch`) auto-resolving 2nd namesake · bounded `gpt-6.3-astra` computer-use recovery on 1 altered selector · 50-case offline Langfuse eval (code trigger vs. LLM trigger + `silent_guess`).
- **P2 (Stretch):** Marble invoice desk transfer test in Chrome · fake pop-up safety demo · Cua Driver generic lane.

### Milestones (Munich Time)
| When | Milestone | Proof |
|---|---|---|
| **Fri night / Sat 01:00** | **M0 Walking Skeleton:** Platform probes done. Chrome + Excel observation proven; fixture flows `sensor → brain → WS → pet` with 1 `pet-suggestion` trace in Langfuse. | Tag `demo-ok-0` |
| **Sat 10:00** | **M1 Notice + Recall:** Live 2-lead capture → 0-token `Candidate` → typed `Sop` → real bubble. Show trace tree to Annabell (Langfuse, on site 10–12). | Fixture tests green |
| **Sat 12:00** | **First Live Run + Scope Freeze:** End-to-end live run on 1 unseen lead (Chrome send verified + Excel `"Sent"`). Lock P1 scope. | Verified send + Excel readback |
| **Sat 16:00** | **M2 Full P0 + Recall:** Discovery → Preflight → 8 leads → parked question → verified report → Save → Recall on fresh reordered sheet. | Tag `demo-ok-1` |
| **Sat 18:30** | **M3 P1 Complete:** Learned rule resolves 2nd namesake + 1 computer-use recovery + paired Langfuse eval run (before/after). | Tag `demo-ok-2` |
| **Sat 20:00** | **Feature Freeze:** Bug fixes, `LLM_CACHE=on` rehearsal (rehearse P1 `/act` live), backup recording, README, pitch deck, 60 s Langfuse video. | `DEMO.md` checklist |
| **Sat 23:30** | **Submit.** | |

---

## 10. Demo Script (Draft for T0005)

1. **Setup:** Watch off. Real Excel (`leads.xlsx`, 10 leads) on the left, real Chrome (mock networking site) on the right.
2. **Quiet watching:** Turn watch on (dot appears). Browse 2 profiles aimlessly — pet stays quiet (*"0 LLM tokens while watching; code-only trigger"*).
3. **Discover:** Do Lead 1 & Lead 2 by hand (copy name in Excel → search → profile → Message → send → mark `"Sent"` in Excel). At the 2 s break, pet offers: *"You did the same steps for 2 leads. Do the other 8?"*
4. **Preflight:** Pet shows 8 personalized drafts and flags *"Row 9 has no company"*. Fix or skip, press **Start**.
5. **Execute + Park + Learn:** Pet drives real Chrome and writes `"Sent"` in real Excel. On **Jan Weber** (2 profiles), the row is **parked** with a badge while the pet keeps messaging other leads. User opens the card (`✓ company matches`), picks the right profile, toggles **Remember**, approves the proposed rule. Two leads later, **Lena Fischer** (also 2 profiles) is auto-resolved (*"used your rule"*).
6. **Recovery (P1):** One profile has an altered button selector → run log shows `"👀 looked at the screen"` (`gpt-6.3-astra`), recovers, and verifies the send.
7. **Report + Explicit Save:** Done card shows verified deliveries, 0 silent guesses, ~22 min saved. User clicks **Save as skill** (separate rehearsal proves **Just this once** saves nothing).
8. **Recall:** Open `leads-fresh-reordered.xlsx` (5 new leads, reordered columns). Start 1 lead; at the empty compose panel, pet recognizes the saved skill and finishes the other 4 (no repeat save prompt).
9. **Langfuse (10 s):** Show session trace: 0-token trigger, `user_choice` + `false_success_claim` scores, and cost per lead by lane.

---

## 11. Cut List (In Order, Protecting P0)

1. P2 stretch (Marble invoice desk, fake pop-up, Cua Driver).
2. P1 computer-use recovery (`gpt-6.3-astra`) — mention as next step; keep deterministic lanes.
3. P1 rule learning (`/sop/patch`) — keep parked question with evidence ticks.
4. Parked non-blocking rows — pause on the ambiguous row instead of continuing in background.
5. Preflight card — approve first drafted message inline.
6. Live Excel polling — read `leads.xlsx` via `openpyxl` + clipboard copy.
7. Live capture — replay `two-leads.jsonl` as disclosed backup while keeping live execution & recall.

---

## 12. Langfuse Side Track (Reconciled with [T0011](tasks/T0011-langfuse-online-evals-video.md))

Preserves `@Duysburg`'s shipped helpers in [ai/llm.py](ai/llm.py) (`trace_context`, `current_trace_id`, `score`) and fixed score names so dashboards and online evaluators work out of the box.

### 12.1 Trace Structure
One **session** = one watch period (`session_id = sessionId`, `user_id = "demo-user"`).
- Trace **`pet-suggestion`** (root, every decision tick including quiet ones):
  - Span `detect-pattern` (code only: `candidate | matched_skill | quiet`, reason, ms)
  - Span `draft-sop` (generation `gpt-6.1-terra`, only on new candidate)
  - Span `draft-messages` (generation `gpt-6.1-terra`, preflight drafts)
- Trace **`run-skill`** (one per approved run):
  - Per-record spans `lead-<record_id>` with lane tags (`via:cdp|applescript|rule|computer_use`)
  - Optional generation `computer-step` (`gpt-6.3-astra`, window screenshot media attached only here)
  - Optional generation `patch-sop` (`gpt-6.1-terra`, when a rule is proposed)
- Trace **`explain-run`** (same session):
  - Generation `explain-run` (`gpt-6.1-terra`, input = `RunReport`, output = summary)

### 12.2 Scores (Fixed T0011 Names + Extensions)
All pet choices (`pet:choice` over WebSocket) route through the same brain scoring handler as `POST /feedback {traceId, choice, editedText?}`.

- **Core T0011 code scores (zero cost):** `user_choice` (`do_all|next_one|edit_message|not_now|never`), `message_edited` (bool), `edit_ratio` (numeric), `run_success_rate` (numeric), `executor_step_failed` (bool), `secret_in_prompt` (bool).
- **Core T0011 online LLM judges (`gpt-6-luna`):**
  - `false_success_claim` on `explain-run` (flags summaries claiming failed/skipped/unverified rows).
  - `message_personalised` on `draft-messages` (0–1, checks name/company/note, no `{placeholder}` leaks).
- **Extension scores (P1, in `evals/`):** `silent_guess` (bool — 0 when code ask-triggers are active), `computer_use_rescue` (bool), `rule_correct` (bool).

### 12.3 Offline Evals & 60-Second Video (`evals/`, T0011)
1. **"Should the pet speak?" (up to 50 cases in `evals/`):** Compare **plain n-gram / LLM trigger** vs. **our code-only trigger + provenance + break gate** on precision, recall, false-interruption rate, latency, and token cost.
2. **"Should the pet ask?" (~20 hard rows):** Compare model-decides-alone vs. code `DECIDE` triggers on `silent_guess` and `asked_when_needed`.
3. **60-second video:** (0–10 s) Pet suggestion + live session trace → (10–25 s) Real failure caught by score (`user_choice = edit_message`, `false_success_claim`, or `silent_guess`) → (25–40 s) Root cause in span + fix → (40–55 s) Paired before/after scores & cost (0-token watching) → (55–60 s) *"Users' reactions and verified outcomes are our eval loop."*
