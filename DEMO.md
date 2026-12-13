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
Updated 2026-12-13 to the flow the code runs (`demo/start_both_demo.sh`). The earlier leads pitch is in git history (before `d50be07`).

| Part | Time | Content |
|---|---|---|
| Problem | 20 s | Lea, office manager at ACME, books supplier invoices into the ERP and contacts applicants, one by one: open, copy, type, check, again. Nobody writes these routines down. |
| Solution | 15 s | A pet in the MacBook notch. While Assist me is on, it turns what she does into a probability per stored workflow. From 10 % it lists the two most likely (plus "Other" for her own words); from 80 % it offers to finish one, and an agent does it in her real apps. |
| Live demo | 90 s | The script below: invoices, then applicants. |
| Why it matters | 20 s | It acts from the moment it is sure, not after a fixed number of rounds, and it says so when it cannot do a workflow yet. |
| What's next | 15 s | More stored workflows from real routines (Marble's sensor data), and "Show me once" turning a watched round into a new agent. |

## Setup (30 min before, presenting laptop)
1. `./setup.sh` once; `.env` has the OpenAI key, `LLM_MODEL` empty (check `echo $LLM_MODEL` in the terminal too: product calls must run on `gpt-6.1-terra`), Langfuse keys of project `app`.
2. `demo/start_both_demo.sh`. It resets the ERP, the PDFs and the applicant sheet and starts everything; it prints what to try. Run it again before every take.
3. Rehearse once with `LLM_CACHE=on demo/start_both_demo.sh`. The agent's own computer-use calls are not cached: the WiFi must work for the agent.

## Live script
1. **Start state:** Finder with 6 invoice PDFs (left), Chrome with the ERP and recruit.demo (right), Excel with the applicant sheet. Turn on Assist me: the pet sits in the notch's left ear, in colour.
2. **Invoices, notice:** open a PDF, switch to the ERP. The notch shows the likely workflows with their odds.
3. **Invoices, offer:** click "+ Neue Rechnung" and type the supplier. From 80 %: *"This looks like: Supplier invoice into the ERP …"* with the steps. Optional: X shows the other likely workflows; the steer field changes the steps in words.
4. **Invoices, agent:** accept. The agent books the open invoices in the ERP, skips 05 (no total) and checks the IBAN for the two "Nordlicht GmbH" suppliers. Esc is the emergency stop ("Stop · Esc" in the ear).
5. **Applicants:** take a "Not contacted" name from Excel, recruit.demo: People → search → profile → Connect. The pet: *"You did one by hand. Shall I do the others the same way?"* Accept: the agent connects the others and fills Status, Last contact and Notes in Excel.
6. **Langfuse (10 s):** the session: which steps were a model call, which were code.

## Jury questions (one-line answers)
- **Different from RPA / macros?** Nobody records a macro: stored workflows are matched against normal work as probabilities, and the person says yes before an agent runs.
- **When the model is wrong?** Recognition is code over screen events (a small model only names an unknown document or screen). The offer needs one OK; the agent checks totals and IBANs, skips what it cannot book, never books an invoice twice; Esc stops it.
- **Prompt injection?** PDF text and sheet cells are data, not instructions (`ai/guard.py`); the poisoned invoices in `demo/injection/` are the test (`evals/invoice_injection.py`).
- **Data?** Password managers are never observed, not even their name (`sensor/deny.py`); Langfuse traces are masked.
- **Cost?** Watching and recognition cost almost no tokens; the agent's computer-use calls are the cost, visible per trace in Langfuse.
- **Built here?** All of it in 36 h: sensor, recogniser, agents, ERP and recruiting mocks, Electron notch pet, Langfuse evals. Given: OpenAI models, Langfuse, Playwright.

## Backup plan (assume the WiFi dies)
- **Cache:** rehearse with `LLM_CACHE=on`: recognition, search and steer answers replay from `.llm-cache/`. The agents need the network (their computer-use calls are not cached), so without WiFi play the recording.
- **Recording:** a screen recording of the working flow on the presenting laptop, ready to play.
- **One laptop** runs the demo. Its `.env`, cache and browser tabs are prepared 30 min before.
- **Traces:** if it helps the story, show the Langfuse trace of the demo call (Langfuse is a partner).
