# SPEC: what the pet promises, and what is still open

**Status:** draft for team agreement, 2026-12-12 morning. Checked against `main` at `a75dca5`. Owner: T0019 (@nikibecky).

The product is built. This file says how it must behave, so we can check it before the freeze. Field names and signatures live in code (§2), and the code wins there. Where the code breaks a promise made here, it is listed in §9.

## 1. Scope

The pet watches a person do a repetitive task in Excel and Chrome, offers to finish it, and does so under their control.

| | Discovery (new routine) | Recall (saved skill) |
|---|---|---|
| Offer comes | after 2 finished rounds on different records | after the first 2–3 steps |
| Covers | all open records | all open records except the one just started |
| Run | preflight → approve → run | same |
| Afterwards | asks "Save as skill?" | no save question |

A third way in is the **review** after watching stops. It lists the routines of the session, which can be saved as skills.

**Flow A, outreach (main demo).** `demo/leads.xlsx` has 10 leads. L001–L002 are done by hand, 8 remain. Expected result: **7 verified, 1 skipped**.

| Lead | What it tests |
|---|---|
| L003 Jan Weber | two profiles: parked, the user picks, a rule is learned |
| L006 Lena Fischer | two profiles: resolved by that rule |
| L007 Sofia Marin | changed button (vision lane) and a poisoned note |
| L008 Daniel Okafor | no company: flagged and skipped |

**Flow B, posts (second test case, T0018).** The routine is detected. It cannot run live yet (§9, G2).

## 2. Where the contracts live

| What | File | Task |
|---|---|---|
| Observations, scope, sheet snapshot | `sensor/schema.py`, `sensor/api.py` | T0007 |
| SOP, run plan, question, report | `brain/schema.py` | T0008 |
| Executor entry point and hooks | `executor/api.py` | T0010 |
| Pet messages | `app/src/shared/protocol.ts` | T0009 |
| Guard functions | `ai/guard.py` | T0014 |
| Review | `review/schema.py` | T0015 |
| Window images | `sensor/frames.py` | T0016 |

`sensor/`, `brain/` and `executor/` run as one process (`uv run python -m brain`). Ports: pet 8787, feedback 8788, mock site 8790, Chrome 9222.

## 3. When the pet speaks

Plain code decides. The one exception is a tie between saved skills (3.3).

### 3.1 From events to steps
- Focus, selection, navigation and idle events are ignored, and so is everything the pet does itself.
- Each remaining event becomes a step such as `browser|click|button:message-button`. Record values are masked, so two leads give the same steps.
- Pasting and typing count as the same step. So do Enter and clicking the submit button.
- A round ends after 30 s without events, when the user leaves the allowed apps, or when they return to the starting app after a verified result. Writing "Sent" still belongs to the round.

### 3.2 Discovery
PrefixSpan searches the last 8 rounds for step sequences of at least 3 steps that occur in at least 2 rounds. Stray clicks in between do not matter. The best one by frequency × duration is offered if:
1. it contains a verified result,
2. at least one value comes from a sheet column,
3. it was done for at least 2 different records,
4. at least 2 open records remain.

A record is open if the user has not touched it and its status is not sent, done, pending or in progress.

### 3.3 Recall
- The last 2–3 live steps must equal the first steps of exactly one saved skill.
- The sheet must have all columns the skill needs, in any order.
- If several skills match, one model call may break the tie. It needs a confidence of at least 0.6, otherwise the pet stays quiet.

### 3.4 Timing
- The offer appears as soon as a routine is found. There is no waiting for a pause (team change `9b989ee`).
- No second offer while an offer, preflight or run is open. An unanswered offer stays open.
- "Not now" mutes the routine for 1, 2 or 5 minutes. "Never" is permanent.

## 4. What the user controls

1. **Nothing is sent without approval.** Only rows in `run:approve` run, with exactly the approved text.
2. **The user sees what they approve:** every message and recipient, and every skipped row with the reason. *(Broken: G3)*
3. **Stop and Esc** block the next action. A send already under way is checked, not repeated. Switching watching off ends the run.
4. **Unclear rows are parked.** If rules leave anything but exactly one profile, the pet asks and continues with other rows. It may suggest a profile but never picks one itself.
5. **No answer is not a yes.** 30 s after all other rows are finished, parked rows go back to the user (`PET_PARK_TIMEOUT_S`).
6. **Rules and skills are saved only on request.** "Just this once" saves nothing.
7. **Every run ends with a full result:** sent, failed, skipped and handed back add up to the rows offered, and the user can read it. *(Broken after recall: G4)*

## 5. How a row is executed

- Each step tries API, then selector, then vision, and is verified before the next one.
- **Irreversible steps** are anything others can see or that cannot be undone, such as a message or a post. They need approval and run through one lane only. They are never retried in another lane.
- **One message per person, ever.** The ledger records `pending` before the click and `verified` only once the message is visible in the right conversation. A row that is `pending`, `unknown` or `verified` in **any** run is never sent again without checking the conversation first. Where an earlier send is uncertain, the default lane asks the human before anything is sent.
- "Sent" is written to Excel only after a verified send. If that write fails, the message still counts as sent.
- An unexpected dialog is never clicked. The row is parked.
- The executor uses the tab already open on the site, so the user should not work in that tab during a run.

## 6. What the model may do

| Step | When | Limits |
|---|---|---|
| `draft-sop` / `name-routine` | once per new routine | names the steps, cannot add, remove or change them |
| `draft-messages` | once per offer, all rows in one call (again if the rows change) | each draft must pass `check_draft`, otherwise the template is used |
| `patch-sop` | after "Remember" | one rule, replayed against earlier answers, then approved by the user |
| `explain-run` | after a run | summary only |
| Decisions API | skill tie, vision pick, popup check, profile suggestion | acts only at 0.6 confidence or more |
| `digest-instance` | after watching stops | breadcrumbs for the review |

Without a key, or if a call fails, code templates take over. Page and sheet text always goes through `wrap_untrusted`.

## 7. Privacy

- Only the allowed workbooks and web origins are observed. Elsewhere nothing is recorded, and the pet shows "Paused".
- Visible pet = watching. Hidden pet = nothing is recorded.
- Password values are never stored: the event only says `[REDACTED]`, detection ignores it, and no image is taken.
- **Window images (Learning Mode):** one per click, submit, copy or typed value. Target window only, in memory, gone after 10 minutes or at the next start. They need the macOS Screen Recording permission. Today none goes to a model, because `ask_json` does not accept images yet.
- Saved skills hold no names, companies, messages or row values.
- While the pet is only watching, names and message texts stay on the laptop. *(Broken: G6)*
- Lead data goes to the model only for a routine the user may still be offered. *(Broken: G5)*

## 8. Acceptance

"e2e" = `uv run python -m demo.e2e`, which drives real Chrome and Excel. Last recorded pass: **31/31 at `1bf500c`**. Detection, offer and executor code have changed since then, and no newer pass is recorded.

| # | Check | How | State |
|---|---|---|---|
| A1 | Flow A gives 7 verified and 1 skipped, "Sent" only for real deliveries | e2e | repeat on current `main` |
| A2 | Jan is parked, Lena uses the rule | e2e | repeat |
| A3 | Recall on the reordered sheet, only to N002–N005, no save question | e2e | repeat |
| A4 | Saved skill contains no personal data | e2e | repeat |
| A5 | Crash after "Send", restart, accept again: one message only | `tests/test_cua_lane.py`, `executor/tests/test_run_parking.py` | passes offline, live check open |
| A6 | Publishing a post is marked irreversible | `test_publish_is_irreversible` | **known failure (G2)** |
| A7 | The user can read all messages before "Start" | by eye | **fails (G3)** |
| A8 | The result after recall stays readable | by eye | **fails (G4)** |
| A9 | After "Never", no model call for that routine | new test | **fails by code check (G5)** |
| A10 | While watching, no name or message text in Langfuse | look at one `capture-stream` trace | **fails by code check (G6)** |
| A11 | Switching to Mail: no events, no images, grey "Paused" | by hand | open, images never tested live |
| A12 | Esc during a run: no further action, counts add up | by hand | open |

## 9. Gaps between code and promise

| # | Priority | Gap | Smallest fix | Task |
|---|---|---|---|---|
| G1 | **Fixed 2026-12-12** | Was: **someone can get the message twice.** `sent_elsewhere` blocks only `verified` sends from earlier runs. After a crash, or a send that could not be confirmed, the row is still open in Excel. The next run has a new ID and sends again | also block `pending` and `unknown` from other runs, and check the conversation first | T0010 |
| G2 | **Must for Flow B** | "Post" is not marked irreversible, so it would run without the approval check | see T0018 | T0008 |
| G3 | **Must** | Preflight shows only "7 messages ready". `DEMO.md` says the user approves every send | list name and text per row | T0009 |
| G4 | **Must** | After recall the brain sends `watch:state` right after `run:done`, which clears the result at once | brain waits about 6 s; pet shows all counts, not only "sent" | T0008, T0009 |
| G5 | Should | Drafting starts for every detected routine, even a muted one. After "Not now" or "Never", lead data is sent to the model once more | draft only when the decision is `offer` | T0008 |
| G6 | **Must decide** | With tracing on, every event goes to Langfuse's cloud while watching, including typed and copied text. Only keys, card numbers and e-mails are masked, names and messages are not. `DEMO.md` tells the jury "Events stay local" | send only event type, app and step, or set `CAPTURE_TRACE=off`, or change the sentence | T0011, T0005 |
| G7 | Should | Drafts cannot be edited, so `message_edited` and `edit_ratio` are always 0 | editable text, or drop both scores from the Langfuse story | T0009, T0011 |
| G8 | Should | "Never" exists in the protocol, but the pet has no button for it | add it next to 1, 2 and 5 min | T0009 |
| G9 | Nice | `DEMO.md` still mentions `PET_COOLDOWN_S`, which no longer exists | delete it | T0005 |

## 10. Decisions for the team (scope freeze, Sat 12:00)

| # | Question | Proposal |
|---|---|---|
| S1 | Is this file the reference for behaviour? | Yes. The `PLAN_*` files become background |
| S2 | Keep the window images of Learning Mode? (reverses D1) | Yes for thumbnails, if A11 passes live. Sending them to a model stays off for today |
| S3 | Does Flow B run live? | Only if G2 and the executor part of T0018 are done by the freeze. Otherwise show detection only |
| S4 | May drafting start before "Do it"? It saves waiting time, but lead data leaves the laptop before the user agrees | Keep it for the demo with fictional data, and say so if asked |
| S5 | Full event stream to Langfuse (G6)? | Without text and record values. The trace still shows what was detected, and the privacy answer stays true |
| S6 | Who repeats e2e on current `main`? | Whoever has the demo laptop, before anything else is merged |
