# How a workflow is stored, so we can spot it live and take over (DB mock-up)

Research note, 2026-12-12. Not committed, no code. Mock-up for discussion. Builds on
`three-workflows.md`. Example throughout: **invoices from a folder into the ERP**.

## The idea in one paragraph

**Recipes are given.** They are already learned and stored; this project does not learn them, it
only reads them to spot when one is being done and to continue it. Next to them we store:
1. **Recipes** (read-only input): how a workflow goes, and **when** it usually happens (§ Context).
2. **Items**: the work to do: every PDF in the folder, every lead row.
3. **Guesses**: live, "the user is doing recipe X on item Y and has filled fields A and B".
4. **Runs**: the agent taking over, with its questions to the user.

Matching compares live steps to the recipe. Continuing is possible because the guess knows *exactly
which fields of which item are already done*, and the item already holds the values for the rest.

## Where it lives

One local SQLite file (e.g. `.pet/pet.sqlite`) next to the CUA agent's existing LangGraph checkpoint
file (`executor/.cua/checkpoints.sqlite`). A run's id is also its LangGraph thread id, so a paused agent
run resumes from its checkpoint. The current `skills/<id>/` folders become an export of the `recipe`
table (or stay as is for the demo).

## Tables

```sql
-- 1. RECIPE: one row per workflow version. GIVEN: already learned and stored; read-only here.
CREATE TABLE recipe (
  id            TEXT,             -- 'invoice-to-erp'
  version       INTEGER,
  name          TEXT,             -- 'Enter invoices into the ERP'
  when_to_use   TEXT,             -- card text for the AI double-check
  not_for       TEXT,
  item_source   JSON,             -- where the items come from (see example)
  fields        JSON,             -- what is carried from item to target, and how to read it
  steps         JSON,             -- the steps, with how to recognise and how to do each
  telling_step  TEXT,             -- earliest step that tells this recipe apart from the others
  offer_rules   JSON,             -- thresholds, when to offer, what to ask (human in the loop)
  stats         JSON,             -- avg seconds per item, times run, accept rate
  status        TEXT,             -- draft | live
  PRIMARY KEY (id, version)
);

-- 2. RECORDING: past executions that came with the recipe (given). Used for replay tests and,
--    through their timestamps, to seed each recipe's rhythm (when it usually happens).
CREATE TABLE recording (
  id TEXT PRIMARY KEY, recipe_id TEXT, item_ref TEXT,
  started_at INTEGER, ended_at INTEGER, event_ids JSON, note TEXT
);

-- 3. ITEM: the work queue. One row per PDF / per lead row, found by scanning the source.
CREATE TABLE item (
  id            TEXT PRIMARY KEY, -- 'inv:9f2c…' (hash of the file content: renames don't matter)
  recipe_id     TEXT,
  source_ref    TEXT,             -- '~/Invoices/INV-0117.pdf'  or  'leads.xlsx!Leads#row5'
  values        JSON,             -- read from the source: {supplier, number, date, amount, vat}
  value_keys    JSON,             -- keyed hashes of those values, for matching what the user types
  read_quality  TEXT,             -- text | ocr | unreadable
  status        TEXT,             -- todo | user_working | agent_working | done | skipped | needs_human
  done_proof    TEXT,             -- 'ERP bill 4411' / 'CRM contact 88' / 'Status=Sent'
  updated_at    INTEGER
);

-- 4. EVENT: every observed step, masked. Append-only. Feeds matching and replay tests.
CREATE TABLE event (
  id TEXT PRIMARY KEY, ts INTEGER, seen_ts INTEGER,
  app TEXT, window TEXT,           -- 'Preview' / 'ERP (Chrome)'; window = file path or URL pattern
  action TEXT,                     -- open | click | type | paste | copy | save | focus_out
  element TEXT,                    -- 'text field' / 'button'
  label TEXT,                      -- 'Invoice number' (field label, never the value)
  value_key TEXT,                  -- keyed hash of the typed / pasted value
  value_shape TEXT,                -- number | date | money | name | text
  item_id TEXT                     -- filled once we know which item this belongs to
);

-- 5. GUESS: live "user is doing recipe X on item Y". Many can be open at once (one per item).
CREATE TABLE guess (
  id TEXT PRIMARY KEY, recipe_id TEXT, item_id TEXT,
  state        TEXT,               -- watching | likely | offered | paused | handed_over | finished | dropped
  score        REAL,               -- how sure the matcher is
  step_reached TEXT,               -- 'form open'
  fields_done  JSON,               -- {supplier: 'user, matches PDF', number: 'user, matches PDF'}
  evidence     JSON,               -- the few events that made us sure (for the AI and for debugging)
  started_at INTEGER, last_seen INTEGER, offered_at INTEGER
);

-- 6. RUN: the agent working, after the user said yes. Id = LangGraph thread id.
CREATE TABLE run (
  id TEXT PRIMARY KEY, guess_id TEXT, recipe_id TEXT,
  scope        JSON,               -- {current: 'inv:9f2c', then: [...]}; grows after the user says "all"
  plan         JSON,               -- what is left on the current item, then the queue
  status       TEXT,               -- running | waiting_for_user | done | stopped
  results      JSON,               -- per item: done + proof | skipped + why | needs_human
  started_at INTEGER, ended_at INTEGER
);

-- 7. QUESTION: every time we ask the user (human in the loop), and the answer.
CREATE TABLE question (
  id TEXT PRIMARY KEY, run_id TEXT, guess_id TEXT,
  kind     TEXT,                   -- take_over | do_the_rest | missing_value | approve_save | duplicate
  text     TEXT, options JSON, answer TEXT, asked_at INTEGER, answered_at INTEGER
);

-- 8. FEEDBACK: what we learn from. One row per signal.
CREATE TABLE feedback (
  id TEXT PRIMARY KEY, guess_id TEXT, recipe_id TEXT,
  signal   TEXT,                   -- accepted | not_now | never | ai_said | agent_verified | user_did_it
  at_step  TEXT,                   -- how far the user was when this happened
  context_key TEXT, detail JSON, at INTEGER
);

-- 9. RHYTHM: when each recipe usually happens, for this user. Seeded from the given recordings'
--    timestamps, updated after every verified run. One row per recipe per kind of cue.
CREATE TABLE rhythm (
  recipe_id TEXT,
  cue       TEXT,                  -- weekday_hour | day_of_month | after_new_items | after_event | gap_since_last
  counts    JSON,                  -- e.g. weekday_hour: {"Fri-17": 6, "Thu-17": 4, "Mon-09": 1}
  total     INTEGER,
  updated_at INTEGER,
  PRIMARY KEY (recipe_id, cue)
);
```

Why each table matters later:

| Need | Answered by |
|---|---|
| "Which workflow is this?" | `event` stream compared with `recipe.steps`; strongest proof: a typed value's key equals a key in some `item.value_keys` |
| "Which invoice?" | the open PDF's path → `item.source_ref`; or the value match tells us |
| "How far is the user?" | `guess.fields_done` |
| "What's left to do?" | `recipe.fields` − `guess.fields_done`, values from `item.values` |
| "What else is there?" | `item` rows with `status = todo` for the same recipe |
| "Can we continue after a break?" | `guess.state = paused` keeps everything; `run` resumes from its LangGraph checkpoint |
| "Is it really done?" | `item.done_proof`, checked in the ERP, not taken from the agent's word |
| "Is it the usual time for this?" | `rhythm`: e.g. invoices on the 1st-3rd of the month, hours at 17:00 on weekdays |
| "Get faster next time" | `feedback` + `rhythm` → offer earlier where this user always accepts, or at their usual time; ask the AI less. Recipes themselves are never changed |

**Privacy.** Invoice values stay in the local `item` table. Events never store values, only a keyed
hash (like today's `clip_hash`) and the shape. That is enough to see that "what was typed equals the
invoice number in INV-0117.pdf" without logging the number. Langfuse gets the masked event only.

## The invoice recipe, as stored

```json
{
  "id": "invoice-to-erp", "version": 3, "status": "live",
  "name": "Enter invoices into the ERP",
  "when_to_use": "User copies details from invoice PDFs in the Invoices folder into a new vendor bill in the ERP",
  "not_for": "Paying invoices, editing existing bills",

  "item_source": {
    "kind": "folder", "path": "~/Invoices", "pattern": "*.pdf",
    "item_id": "content hash",
    "read_with": "pdf text, OCR if scanned",
    "already_done_if": ["file moved to ~/Invoices/Done", "ERP has a bill with this invoice number"]
  },

  "fields": [
    {"name": "supplier", "read": "supplier name on the invoice", "target_label": "Vendor",         "shape": "name",
     "write_as": "pick from the ERP's vendor list; fall back to typing the name"},
    {"name": "number",   "read": "invoice number",                "target_label": "Bill Reference", "shape": "text",  "key_field": true,
     "write_as": "as printed, e.g. 2024-117"},
    {"name": "date",     "read": "invoice date",                  "target_label": "Bill Date",      "shape": "date",
     "source_format": ["DD.MM.YYYY", "D.M.YYYY", "YYYY-MM-DD"], "write_as": "DD.MM.YYYY", "example": "01.12.2026"},
    {"name": "amount",   "read": "total incl. VAT",               "target_label": "Total",          "shape": "money",
     "source_format": ["1,190.00", "1.190,00", "1190"], "write_as": "plain number, 2 decimals, dot", "example": "1190.00",
     "check": "equals net + vat"},
    {"name": "vat",      "read": "VAT amount",                    "target_label": "Tax",            "shape": "money",
     "write_as": "plain number, 2 decimals, dot", "example": "190.00", "check": "about 19% of net"}
  ],
  "_formats_note": "One field spec serves both lines. Matching uses 'shape' to normalise (1.12.2026 = 01.12.2026, 1190 = 1,190.00). The agent uses 'write_as' and 'example' to type values the way this ERP expects; both come from the stored recordings and the form's own placeholder text.",

  "steps": [
    {"id": "open_pdf",  "app": "Preview",            "action": "open",  "match": {"window": "~/Invoices/*.pdf"},
     "binds": "item", "how_to_do": "open the next todo PDF"},
    {"id": "open_form", "app": "ERP",                "action": "click", "match": {"element": "button", "label": "New bill|Create"},
     "check": "form 'Vendor Bill' visible", "how_to_do": "Purchases > Bills > New"},
    {"id": "fill",      "app": "ERP",                "action": "type|paste", "any_order": true, "repeat_for": "fields",
     "match": {"element": "text field", "label": "{field.target_label}", "value_equals": "item.{field.name}"},
     "how_to_do": "type item.{field.name} into {field.target_label}"},
    {"id": "save",      "app": "ERP",                "action": "click", "match": {"element": "button", "label": "Save|Confirm"},
     "review": true, "check": "bill appears in list with number = item.number",
     "how_to_do": "click Save, then confirm the bill is listed"},
    {"id": "file_away", "app": "Finder", "action": "move", "optional": true,
     "match": {"to": "~/Invoices/Done"}, "how_to_do": "move the PDF to Done"}
  ],

  "telling_step": "open_pdf (only this recipe starts from ~/Invoices)",

  "offer_rules": {
    "offer_when": "same recipe + item known + at least 2 fields match the PDF",
    "offer_at": "between two fields, or when the user leaves the ERP",
    "first_offer": "finish this invoice",
    "after_first_item": "ask: do the other todo invoices too?",
    "always_ask_before": ["save if a value was read by OCR", "an invoice number the ERP already has"]
  },

  "stats": {"avg_seconds_per_item": 95, "runs": 14, "accept_rate": 0.82, "median_offer_at_field": 2}
}
```

The recipe is read three ways:
- **Recognising**: each step's `match` (and the `value_equals` link to the item's values) is what the matcher compares live events against.
- **Doing**: each step's `how_to_do` and `check` are what the agent follows and verifies.
- **Offering**: `offer_rules` say when to offer and what to ask.

Fields can be filled in **any order**. So progress is "which fields are done", not "step 3 of 5", which is what makes taking over mid-form simple.

## Context: time, day and other cues

What you do on screen is the main evidence. **When** you do it is a second, cheaper clue. It makes
the matcher more willing (offer one field earlier) or less willing (stay quiet), but it never makes an
offer on its own, with one exception: a gentle "usual time" hint (below).

Realistic cues for our workflows:

| Cue | Example | Strongest for |
|---|---|---|
| **Time of day + weekday** | logging working hours at ~17:00, Mon–Fri; weekly timesheet on Friday | hours, outreach |
| **Day of month** | invoices piled up for month-end close: last 2 and first 3 working days | invoices → ERP |
| **New items arrived** | 6 new PDFs landed in *Invoices* since yesterday; 20 new rows in the leads sheet | invoices, leads → CRM |
| **After an event** | the Monday after a trade fair (calendar), lots of new leads to enter | leads → CRM |
| **Gap since last time** | outreach every Tue/Thu morning; last done 2 days ago, so it's "due" | outreach |
| **What came just before** | opened the leads sheet right after the CRM, or the PDF right after the email with attachments | all |
| **Nothing to do** | no todo items left for a recipe → that recipe is ruled out, whatever the time | all |

The last cue is not about time, but it is the most useful one: it removes whole recipes from the race.

**How it is used, in plain words.** For each recipe we keep a small count of when it happened (the
`rhythm` table): "Fridays 17:00: 6 times, Thursdays 17:00: 4, Monday 9:00: once". Right now
being a usual time gives that recipe a head start; an unusual time gives none (never a penalty large
enough to hide a clear match). Counts are smoothed so one odd day doesn't matter, and they drift
slowly to follow changing habits. Weekend, holiday and "away" days are their own bucket. This is the
same idea phones use to suggest the next app (time of day, weekday, last app used), and it costs nothing
at runtime.

**The "usual time" hint.** If a recipe is strongly tied to a time (e.g. 9 of the last 10 workdays at
17:00–17:15) **and** there is something to do, the pet may show a quiet ambient hint at that time,
when you're between tasks: "17:00, log today's hours?". It is never a pop-up, and it stops after one "Not
now" that day. Everything else waits for on-screen evidence.

**Privacy.** Time and day come from the clock. File counts come from the watched folders. Calendar use
is optional and only reads "an event ended", not its content.

## Your scenario, row by row

| # | What happens | What changes in the DB |
|---|---|---|
| 1 | User opens `INV-0117.pdf` in Preview | `event` (open, window = the path). Path matches `item_source` → `item` INV-0117 → `user_working`. New `guess` (invoice-to-erp, INV-0117, `watching`). In the background, the other PDFs in the folder are read: 11 more `item` rows, `todo` (2 already in the ERP → `done`, proof found) |
| 2 | Switches to the ERP, clicks *New bill* | `event`. `guess.step_reached = form open`, state `likely` |
| 3 | Types the supplier name | `event` (type, label *Vendor*, value_key). Key equals `item.value_keys.supplier` → `guess.fields_done.supplier`, score up |
| 4 | Types the invoice number, tabs to the next field | Second match. **Offer rule met** (2 fields match, between fields). `guess.state = offered`. `question` *take_over*: "I can finish this invoice: date, total, VAT left. Take over?" |
| 5 | User clicks *Yes* | `feedback` *accepted at field 2*. `run` created: scope = INV-0117; plan = fill date, total, VAT from `item.values`, then save (review). `item` → `agent_working` |
| 6 | Agent fills the 3 fields, user approves Save, agent checks the bill list | `run.results[INV-0117] = done, ERP bill 4411`; `item` → `done`, `done_proof` set. `guess` → `finished` |
| 7 | **Human in the loop** | `question` *do_the_rest*: "Done. 9 more invoices in ~/Invoices are not in the ERP yet (2 already are). Do all 9?" Options: *All 9 / Let me pick / Stop*. `run.status = waiting_for_user` |
| 8 | User picks *All 9* | `run.scope.then` = 9 items; the run resumes from its checkpoint. Each item: `agent_working` → `done` + proof. One scanned PDF read by OCR: `question` *approve_save* with the values shown. One unreadable file → `needs_human` |
| 9 | Run ends | `run.status = done`, results per item. `feedback` *agent_verified* ×9. `rhythm` records "invoices, 2nd of the month, Tue 10:00, 10 new PDFs". The recipe is not changed; the offer setting for this user learns that they accept at field 2, so next time the offer can come after field 1 (earlier still at month start, when invoices are expected) |

**If the user wanders off at row 3:** `guess.state = paused` and nothing is lost. When the user leaves, the pet can say "I can finish INV-0117 while you're away". When they come back to the ERP form or the PDF, it shows "you were on INV-0117, supplier done".

**If the user types a value that differs from the PDF:** the field is marked `user, differs from PDF`. The agent does not overwrite it; it asks.

## What this needs from the sensor (beyond today)

- The open document's file path from the accessibility system (Preview / Acrobat window), so we know which PDF.
- Field label and value key for every text field the user commits to, in any app (today: Excel and our demo site only).
- A "left the watched apps" event, for pausing.
- Reading PDFs: a text extractor, with OCR for scans, run in the background when the folder is first seen.

## Smallest next step

Load the stored recipes for the three workflows (invoices → ERP, leads → CRM, outreach) into the
`recipe` table. Seed `rhythm` from their recordings' timestamps. Create the tables in SQLite. Then replay one recorded session row by row (like the table above),
checking that the guess, items and offer appear at the right moments. No live demo needed.

## Sources (context cues)

- Context-based prediction of app usage (online learning from time, location, device state): https://arxiv.org/abs/1512.07851
- MISApp, next-app prediction with hour-of-day as context: https://arxiv.org/abs/2603.21653
- App dwell time varies by time of day: https://arxiv.org/abs/2106.01490
- App preloading by working day vs holiday and 4-hour time blocks (patent): https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11429880
