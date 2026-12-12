# SPEC: what we build against

**Status:** draft for team agreement, 2026-12-12. Owner: T0016 (@nikibecky).

This file settles the interfaces, the trigger and the acceptance checks. The plans (`PLAN_Reconciled_V1.md`, `PLAN_Reconciled_V2.md`) stay as background. Once the team agrees, this file wins where they differ.
"Must" = needed for the P0 demo. Open decisions are in §10.

## 1. Scope

The pet watches a person do a repetitive task in Excel and Chrome, offers to finish it, and does so under their control.

| | Discovery (new routine) | Recall (saved skill) |
|---|---|---|
| Offer after | 2 verified leads done by hand | 1 lead, once the message box is open |
| Run | preflight → approve → run | same |
| Afterwards | asks "Save as skill?" | no save question |

**P0:** both flows, ambiguous lead is parked, verified sends, `"Sent"` written to Excel, explicit save, Langfuse traces.
**P1:** learned rule, cursor over Excel cells, computer-use recovery, screenshot pass for the SOP writer (V2).
**Out:** other apps, continuous screen recording, an LLM that decides when to interrupt.

**Demo data:** 10 leads. Leads 1–2 are done by hand, 8 remain. Lead 9 has no company, so it is flagged and skipped. Jan Weber (4) and Lena Fischer (6) each have two profiles. A fully answered run ends with 7 verified and 1 skipped.

## 2. Components

```
sensor/ (T0007) ──Observation, Snapshot──▶ brain/ (T0008) ◀──WebSocket §5──▶ app/ (T0009)
                                              │ RunPlan ▼  ▲ Progress, Question, RunReport
                                           executor/ (T0010)
```

- `sensor/`, `brain/` and `executor/` are one asyncio process (`uv run python -m brain`). Only `app/` is separate.
- Ports: pet WebSocket 8787, Chrome CDP 9222, mock site 8790.
- The brain owns all state and all decisions. The pet only displays and answers.
- All LLM calls go through `ai/llm.py`.

## 3. Data shapes: the code is the source of truth

This file does not repeat the schemas. Change a field in its owner's file, never here.

| What | File | Owner |
|---|---|---|
| `Observation`, `Scope`, `SourceSnapshot` | `sensor/schema.py` | T0007 |
| `Sensor`, `ExcelSource` | `sensor/api.py` | T0007 |
| `Sop`, `SopNode`, `Rule`, `RunPlan`, `Progress`, `Question`, `RunReport` | `brain/schema.py` | T0008 |
| `Run`, `RunHooks` | `executor/api.py` | T0010 |
| Pet messages | `app/src/shared/protocol.ts` | T0009 |

**What the types do not say**
- The record's ID is the sheet's `LeadID`. `SourceRecord.id` may fall back to the row number for watching, but a run needs a real `LeadID`, because sorting the sheet changes row numbers.
- `rowId` in pet messages is this record ID.
- A copied or typed spreadsheet value carries `record_ref {source_id, record_id, field}`. `clip_hash` links the copy to the paste.
- `ExcelSource.snapshot()` is synchronous. Call it with `asyncio.to_thread`, otherwise a slow Excel blocks Stop and the pet socket. Read the range in one call, not cell by cell.
- `Sensor.stop()` unsubscribes. It does not just hide events.
- `Sop.trigger_prefix` holds the tokens from §4.5.

| Executor side | Pet message |
|---|---|
| `Progress.screen_point` | `target`, as fractions (§5) |
| `Progress.label` + `name` | `label`: `"<label> · <name>"` |
| `Question.options[].title`, `matched` | `options[].label`, `evidence` |
| `RunReport.unknown_ids` + `handed_back_ids` | `handedBack` |
| `origin: "discover"` | `origin: "discovery"` |

## 4. Trigger (code only, no LLM)

### 4.1 Filter
Drop `actor="agent"`, then `focus`, `selection`, `navigate`, `key_command` and `idle`. They may help link a record, but they never become tokens.

### 4.2 Tokens
Each remaining observation, except `outcome`, becomes one string:

`app | domain | verb | role | label | slot`

- `paste` and `text_commit` both become verb `input`, so typing a value counts the same as pasting it.
- Any label or value equal to a field of the current record becomes `{Column}`. Comparison ignores case and surrounding spaces. Substrings do not count.
- `slot`: `{Column}` if bound, `const:<value>` for a spreadsheet status value, otherwise `gen`.
- Row numbers, IDs, selectors and raw values never appear in a token.

The outreach routine is 8 tokens:

| # | Token |
|---|---|
| 1 | `spreadsheet\|leads\|copy\|cell\|name\|{Name}` |
| 2 | `browser\|site\|input\|textfield\|search\|{Name}` |
| 3 | `browser\|site\|submit\|form\|search\|` |
| 4 | `browser\|site\|click\|link\|{Name}\|` |
| 5 | `browser\|site\|click\|button\|message\|` |
| 6 | `browser\|site\|input\|textfield\|message\|gen` |
| 7 | `browser\|site\|submit\|button\|send\|` |
| 8 | `spreadsheet\|leads\|input\|cell\|status\|const:Sent` |

Tokens 7 and 8 are **consequential** (a send or a sheet write).

### 4.3 Instances
- An instance belongs to one `record_id`. It opens when a value of that record is copied, or is typed into the browser and matches exactly one record.
- Later browser actions attach to it while the same tab shows that record. Anything unlinked is dropped.
- Switching to another record suspends the instance. Returning resumes it.
- It is **complete** once it has a verified `outcome`. It still accepts the sheet write for the same record.

### 4.4 Discovery
Offer when all hold for the last two complete instances A and B:

1. Different `record_id`s.
2. `LCS(A, B) / max(len(A), len(B)) ≥ 0.75` (LCS = longest common subsequence of tokens; `rapidfuzz.distance.LCSseq.normalized_similarity` is this formula).
3. The consequential tokens are identical, in the same order, and there is at least one.
4. At least one `{Column}` slot is the same in both.
5. At least 2 eligible records remain: status empty, not in progress, not in the ledger (§6).
6. No saved skill matches. Recall goes first.

### 4.5 Recall
- `trigger_prefix` = the skill's tokens up to the first token that shows intent, **without `copy` tokens**. For outreach that is tokens 2–5, ending at "Message".
- Offer when the live instance contains the whole prefix in order, ends on its last token, and has at most 2 extra tokens (`copy` not counted).
- The sheet must contain every `required_columns` header, in any order.
- If two skills match, stay quiet.
- The user finishes the lead they started. The offer covers the others.

### 4.6 Timing
Show the offer only after 2 s without any observation, with no open dialog and no text in the compose box. Check the conditions again right before showing it.

| After | Same routine stays quiet for |
|---|---|
| Accepted | no limit |
| Offer ignored for 30 s | 5 min |
| Not now | 10 min |
| Never | permanently |

### 4.7 Required test cases
The first eight were run on hand-written token sequences with a small prototype, 2026-12-12. No live capture has been tested.

| Case | Expected |
|---|---|
| Two identical leads | offer (1.00) |
| One / two stray clicks in the second | offer (0.89 / 0.80) |
| Three stray clicks | quiet (0.73) |
| Second lead typed instead of copied | offer (0.88) |
| Second lead not yet marked "Sent" | quiet, then offer once it is |
| Profile browsing only, twice | quiet (no consequential token) |
| Recall with 0–2 stray clicks | offer |
| Recall with 3 stray clicks, or profile opened but no "Message" | quiet |
| Recall, name typed instead of copied | offer |
| Recall, columns reordered | offer |
| A → B → A interleaved | two instances, no mix-up |

## 5. Pet ↔ brain messages

**`app/src/shared/protocol.ts` (T0009) is the source of truth for field names.** T0008 mirrors it in Pydantic. `ws://127.0.0.1:8787/pet?token=…`, one JSON object per frame. The brain rejects a wrong token and ignores messages with a stale ID.

```json
{"type":"watch:state","watching":true}
{"type":"pet:suggest","suggestionId":"s-1","origin":"discovery","skillId":null,"sopReady":true,"message":"You did this for 2 leads. Do the other 8?","eligibleCount":8,"traceId":"t-1","choices":["accept","not_now","never"]}
{"type":"pet:shown","suggestionId":"s-1","traceId":"t-1"}
{"type":"pet:choice","suggestionId":"s-1","traceId":"t-1","choice":"accept"}
{"type":"run:preflight","runId":"r-1","draftVersion":1,"drafts":[{"rowId":"L004","name":"Jan Weber","text":"Hi Jan, …"}],"flagged":[{"rowId":"L009","issue":"Row 9 has no company"}]}
{"type":"run:approve","runId":"r-1","draftVersion":1,"drafts":[{"rowId":"L004","name":"Jan Weber","text":"Hi Jan, …"}],"skippedIds":["L009"]}
{"type":"run:progress","runId":"r-1","done":0,"total":7,"label":"Message · Mia Schulz","target":{"fx":0.8,"fy":0.68},"parked":0}
{"type":"run:question","runId":"r-1","questionId":"q-1","rowId":"L004","prompt":"Which Jan Weber?","options":[{"id":"p1","label":"Jan Weber · Kontor AG","evidence":["company matches"]},{"id":"p2","label":"Jan Weber · Freelance","evidence":[]},{"id":"skip","label":"Skip this lead","evidence":[]}]}
{"type":"run:answer","runId":"r-1","questionId":"q-1","pick":"p1","scope":"remember"}
{"type":"skill:rule-proposed","runId":"r-1","ruleId":"rule-1","text":"Several matches: pick the one at the sheet's company."}
{"type":"skill:rule-decision","runId":"r-1","ruleId":"rule-1","decision":"save"}
{"type":"run:pause","runId":"r-1","reason":"esc"}
{"type":"run:paused","runId":"r-1","reason":"esc"}
{"type":"run:resume","runId":"r-1"}
{"type":"run:cancel","runId":"r-1"}
{"type":"run:done","runId":"r-1","verified":7,"failed":0,"skipped":1,"handedBack":0,"canSave":true}
{"type":"skills:decision","runId":"r-1","decision":"save"}
{"type":"pet:muted","untilMs":1797034200000}
{"type":"watch:toggle","watching":false}
```

**Rules for the brain, taken from how the app behaves today**
- Send `run:progress` with `done: 0` right after `run:approve`. Without it there is no Stop button, and a question card renders empty.
- `drafts` includes the flagged rows. The app subtracts them to get the message count, and always skips them. So `flagged` is only for rows that cannot run. Namesakes do **not** go there.
- One open question at a time. A second one overwrites the first, so queue it.
- The card has no Skip button. Always add the option `{"id":"skip"}`, which `Run.answer` already accepts. Ignore `scope` when the pick is `skip`.
- Do not send `watch:state` during a run, because it clears the view. Send it 6 s after `run:done`, or after `skills:decision` if `canSave` is true.
- `label` is `<step> · <name>`.
- `target` is a fraction of the primary display's full size: `fx = x / width`, `fy = y / height`. The brain converts `Progress.screen_point`. Omit it if unknown.
- `verified + failed + skipped + handedBack` equals the number of drafts.
- `canSave` is true only for discovery with at least one verified send and a passing `check_skill`.

## 6. Run and safety

1. **Approval is binding.** Only the drafts and rows in `run:approve` run. A wrong `draftVersion` is ignored.
2. **The executor uses its own browser window** in the demo profile, never the user's tab. During recall the user still has a message open.
3. **Ambiguity is parked.** A `DECIDE` step applies its rules in code. Exactly one candidate left → continue. None or several → send a `Question`, park the row, go on with the next one. Never pick silently.
4. **Sends are verified.** Write `pending` to the ledger before clicking. The ledger key is `source_id + record_id + "send"`, **not** the run ID, and it is kept on disk. Mark it `verified` only when the new message is visible in the right person's conversation. Never resend a `pending` or `unknown` row, including after a restart.
5. **Excel comes last.** Write `"Sent"` only after a verified send, after checking that the row still has this `LeadID`, then read it back. If the write fails, the send still counts as verified and the note says so. It must never trigger a resend.
6. **Stop and Esc** block the next action, wait for an in-flight send to be reconciled, then send `run:paused`.
7. **Unknown is never success.** `unknown` rows and unanswered questions count as `handedBack`.
8. **Speed:** no LLM call per row on the normal path, no fixed sleeps, one sheet read per run plus the single-row check before each write.

## 7. LLM calls

| Trace step | When | Model returns | Code then checks |
|---|---|---|---|
| `label-steps` | once per new routine | skill name, goal per step, message template | one goal per existing node; placeholders are real columns |
| `draft-messages` | once per run, all rows in one call | text per `record_id` | `check_draft`; same set of IDs |
| `explain-run` | once after a run, does not delay `run:done` | short summary | counts match the report |

- **Code builds the `SopNode`s from the tokens.** The model only names them. It cannot add a step, target, domain or recipient.
- A click on `{Column}` text becomes a `DECIDE` node. An `input` with slot `gen` becomes `GENERATE`. Everything else is `EXECUTE`.
- The offer does not wait for `label-steps`. If it fails, the goals fall back to the token labels, and the template comes from the first hand-written message with `{Name}` replaced.
- All three use the default model, so P0 needs no change in `ai/llm.py`.

**Langfuse (T0011 names stay fixed).** Session = one watch period. Trace `pet-suggestion` for every offer decision, including quiet ones with the reason. `user_choice` maps `accept` → `do_all`; `not_now` and `never` stay as they are. `next_one` is not used. `message_edited` is true if an approved draft differs from the sent preflight.

## 8. Privacy

- Only the workbook, sheet and origins in `Scope` are observed. Anything else produces no event.
- No screenshots while watching. Password and card fields are never read.
- Observations stay in memory. Run logs and the send ledger (`runs/ledger.jsonl`, needed after a restart) go to `runs/`, which must be in `.gitignore`.
- A saved skill holds the trigger prefix, nodes, headers, the template and rules. `params[].examples` must be emptied before saving. It holds no names, messages or row values.

## 9. Acceptance (P0 is done when all pass)

| # | Check | Owner |
|---|---|---|
| A1 | One lead by hand yields the 8 tokens in §4.2 and one verified outcome | T0007, T0008 |
| A2 | Another tab or app yields zero observations | T0007 |
| A3 | All cases in §4.7 pass as unit tests, with no LLM call | T0008 |
| A4 | Every JSON example in §5 parses in both Pydantic and the app | T0008, T0009 |
| A5 | 8 leads: 7 verified, 1 skipped, Jan Weber parked while others continue | T0010, T0008 |
| A6 | Kill the brain after "Send" is clicked, restart: no duplicate message | T0010 |
| A7 | Esc during a run: no further action, correct counts after End run | T0010, T0009 |
| A8 | Save, restart, open the reordered sheet: recall offers after one lead's "Message", and asks no save question | T0008 |
| A9 | "Just this once" leaves `skills/` unchanged | T0008 |
| A10 | A live session is one Langfuse session with the choice scored on the right trace | T0008, T0011 |

**Measure first (about an hour, T0007 + T0010):** Excel read and write times through Apple Events, Chrome event delay, time for one full lead. None of these numbers exist yet.

## 10. Open decisions and changes needed

| # | Question | Proposal | Who |
|---|---|---|---|
| S1 | Is this file the reference? | Yes, plans become background | all |
| S2 | Can someone take T0010 or T0007 from Erik? | Yes. **Top risk:** one person now owns all four core tasks. `executor/` and `demo/` split off most easily, since `executor/api.py` is fixed | all |
| S3 | Screenshots for the SOP writer (V2, D1 in T0015) | P1, off by default, decided at scope freeze | Nidhir, Duy |
| S4 | Offer after 2 or 3 leads? | 2. The research suggests 3, but we also require verified outcomes and the same data flow | Gerrit |

**Changes needed in the app (T0009)**

| Priority | Change | Why |
|---|---|---|
| Must | Never start the scripted demo after a live brain was connected. Show "disconnected". Make the script opt-in | If the brain crashes on stage, the pet plays a fake run with fake successes |
| Must | Show the drafts in preflight | Today the card shows only "7 messages ready", so people approve text they cannot see |
| Must | Show skipped, failed and handed-back counts when `canSave` is false | After recall only the number sent is visible |
| Should | Let people edit a draft | `message_edited` and the planned Langfuse video depend on it |
| Should | Add a "Never" control | The protocol has it, the card does not |

**Change needed in the executor (T0010)**

| Priority | Change | Why |
|---|---|---|
| Must | Key the ledger by `source_id + record_id + "send"` | `executor/api.py` plans `run_id + record_id`. A restart or a second run gets a new run ID, so the same person could be messaged twice |
