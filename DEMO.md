# Demo

> The jury scores the demo, not the code. Owner: T0005. Rehearse twice, once with `LLM_CACHE=on`.

## What wins (patterns from past winners)
Juries score technical implementation, design/UX, impact and the quality of the idea (OpenAI Build Week 2026, 8 winners out of 8,000 projects). The winners share a shape:
- **One real user, one narrow pain, one measurable before/after.** Not a platform.
- **A deterministic core, the LLM does one constrained job** (extract, explain, draft). Scoring, geometry, rules stay in code.
- **A confirm step when the model is unsure:** the human picks, edits or retries.
- **Understand the challenge yourselves** before you prompt any agent (T0001 is a human task). Otherwise you build what everyone builds.
- **Use the sponsors in the core flow:** their API or data, plus a visible trace and one eval score (Langfuse).
- **Ambitious idea, small build:** one "wow" moment in the live script, nothing else on stage.

## Pitch (2-3 min)
| Part | Time | Content |
|---|---|---|
| Problem | 20 s | A sales rep messages 10 leads a day by hand: copy name from Excel, search, open profile, message, mark "Sent". ~1 min per lead, 100% repetitive, and nobody writes the routine down. |
| Solution | 15 s | Pet: a cat in the MacBook notch that watches your allowlisted apps with plain code, notices the routine after two leads, and offers to finish the rest in your real Chrome and Excel, with you approving every send. |
| Live demo | 90 s | The script below: discovery, preflight, a parked namesake, a learned rule, recall on a new sheet. |
| Why it matters | 20 s | 8 leads done in ~40 s instead of ~8 min, every send verified in the page before Excel says "Sent". The routine is saved as a skill and comes back on a reordered sheet after 2–3 steps. |
| What's next | 15 s | Same detector and executor on any allowlisted web app (invoice desk, CRM): the SOP speaks steps, not Excel or LinkedIn. |

## Setup (30 min before, presenting laptop)
1. `uv sync && (cd app && npm install)`; `.env` has the OpenAI key, `LLM_MODEL` empty, Langfuse keys of project `app`.
2. `uv run python -m demo.reset --clean` (fresh `demo/leads.xlsx`), `uv run python -m demo.site` (mock network, :8790), `demo/chrome.sh` (Chrome with CDP :9222, tab on the mock site).
3. Open `demo/leads.xlsx` in Excel, left half of the screen; Chrome right half.
4. `uv run python -m brain` (WebSocket :8787), then `cd app && npm start` (the cat appears next to the notch).
5. Dry run once with `LLM_CACHE=on`: `uv run python -m demo.e2e` must print 31/31 (it drives the whole flow and resets after).

## Live script
1. **Start state:** Excel with 10 leads, Chrome on the mock network, the cat sits next to the notch (visible cat = it is watching; Cmd+Shift+. hides it and nothing is recorded).
2. **Input:** I do lead 1 and 2 by hand: copy the name, search, open the profile, "Message", type "Hi Anna, …", send, write "Sent" in Excel.
3. **Wow 1, discovery:** the marble slides out of the notch: *"You messaged 2 leads the same way. Should I do the other 8?"* → ✓. Preflight card: 8 drafts, one row flagged (missing company), one poisoned lead note shown as a clean draft (T0014). Approve.
4. **Wow 2, it works in the real apps:** the marble cursor clicks through Chrome, each message is checked in the page, then Excel gets "Sent". Jan Weber has two profiles → parked question with evidence ticks; I pick "company matches" and save it as a rule. Lena Fischer (second namesake) resolves itself: "used your rule".
5. **Result:** "7 sent, 1 waiting for you". *"Remember this routine?"* → Save.
6. **Wow 3, recall:** open `leads-fresh-reordered.xlsx` (columns in another order), do 3 steps of the first lead → *"Use your saved outreach routine for the remaining leads?"* It maps columns by name, not position.
7. **Langfuse (10 s):** the session with one trace per suggestion, scores `user_choice`, `run_success_rate`, cost per run.

## Jury questions (one-line answers)
- **Different from RPA / macros?** Nobody records anything: the routine is mined from normal work (PrefixSpan over semantic events), and the plan is approved before it runs.
- **When the model is wrong?** The LLM only names the routine and drafts text. Each step runs API → selector → vision and is verified in the page; unsure rows are parked, irreversible sends need approval, Stop works at any time.
- **Prompt injection?** Lead notes and page text go into prompts as data only (`ai/guard.py`); drafts with foreign links or other leads' data are parked; poisoned SOP steps are removed before a skill is saved.
- **Data?** Events stay local (`skills/`, ledger); passwords are filtered; only redacted, approved columns reach the model; Langfuse traces are masked.
- **Cost?** Watching and detection are code (0 tokens). One run = naming + 8 drafts on `gpt-6.1-terra`/`gpt-6-luna`, a few cents, visible per trace in Langfuse.
- **Built here?** All of it in 36 h: sensor, PrefixSpan miner, executor lanes, Electron notch pet, Langfuse evals. Given: OpenAI models, Langfuse, Playwright.

## Backup plan (assume the WiFi dies)
- **Cache:** rehearse with `LLM_CACHE=on`. On stage, the same inputs are answered from `.llm-cache/`, offline and identical.
- **Recording:** a screen recording of the working flow on the presenting laptop, ready to play.
- **One laptop** runs the demo. Its `.env`, cache and browser tabs are prepared 30 min before.
- **Traces:** if it helps the story, show the Langfuse trace of the demo call (Langfuse is a partner).

## Jury questions (prepare one-line answers)
- How is this different from what the partner already does?
- What happens when the model is wrong? Who catches it?
- What data does it need, and where would that come from in production?
- What does one run cost, and how does it scale?
- What did you build in these 36 hours, and what was given?
