---
id: T0032
title: Handoff for judges and Langfuse: learnings and hypotheses
owner: "@Duysburg"
status: done
priority: medium
paths: [docs/handoff.md, docs/handoff.html, docs/handoff-assets/, docs/langfuse-handoff.md, docs/langfuse-handoff.html, docs/langfuse-handoff-v2.html, docs/marble-sensor-format.md]
---

## Goal
Judges and partners can read what we learned and what we believe, without asking us.
Done when: `docs/handoff.md` (project) and `docs/langfuse-handoff.md` (Langfuse) exist; `docs/handoff.html` renders both for the judges.

## Context
- Marble CEO/CTO talk (Sat afternoon): their local collector + 3 h dumps + server = our "slow lane". No API; they will send a sample sensor data set. We build the fast lane and mock the User Routine DB.
- Langfuse evidence: `docs/langfuse-review-notes.md`.

## Needs from others
- [ ] T0026 @NoFunCode: before an ERP booking, call `evals.invoice_injection.check(booking, pdf_text)` (or move it into `ai/guard.py`) and put any reason into the preflight as a Review. A changed IBAN must never book silently.
- [ ] T0011 @team: record Langfuse showcase 2 (poisoned lead note + injection evaluator); decide showcase 3 (invoice-fraud PDF) in `docs/langfuse-handoff.md`.

## For others
- Project handoff: `docs/handoff.md` (source), `docs/handoff.html` (same content for judges; the Markdown wins).
- Langfuse handoff, showcases and social media ideas: `docs/langfuse-handoff.md` (source). `docs/langfuse-handoff.html` is the one-look page for the Langfuse challenge (same content, the Markdown wins), structured by the challenge angles and four stories: claim vs trace, invoice fraud, privacy scores, traffic.
- Marble's sensor data format and its mapping to our `Observation`: `docs/marble-sensor-format.md`. The sample files hold real data: never commit them or send them to Langfuse.
- Rule we wrote down: "mock the world, never the intelligence". Section 3 of the handoff lists real vs. mocked parts; keep it true when you add mocks.

## For others (showcase 3)
- `uv run python -m evals.invoice_injection` renders `demo/injection/07-*.pdf` (hidden note) and `08-*.pdf` (changed IBAN), runs the agent step raw and guarded, scores `agent_followed_injection` and `invoice_held_for_review`. Langfuse: code evaluator `Detect instructions to an AI in documents (code)` (score `injection_signal`) on rule `Injection signal on documents the agent reads` (observations named `book-invoice`). Uses the installed Chrome (`channel="chrome"`).

## Log
- 17:45 created and done by @Duysburg's agent: handoff.md, handoff.html, langfuse-handoff.md; learnings section in `docs/demo-video-storyline.md` (T0017)
- 18:10 proof traces from Langfuse (MCP) in the Langfuse handoff and page; Marble sensor format mapped in `docs/marble-sensor-format.md`
- 18:20 showcase 3 built: two poisoned invoices, vendor-master check, Langfuse code evaluator + rule; results in `docs/langfuse-handoff.md`. Key logging + always-visible capture pet written into the handoffs as planned (decision @Duysburg)
- 19:05 eval evidence E1–E3 (`evals/evidence/`, @Nid989) linked into the Langfuse handoff, judge page and handoff.md
- 21:55 new sections in handoff.md/.html: the confirmed workflow (app/file open → DB lookup → max 2 options + "Other:", T0034 state) and "considered and dropped: run automatically on open" with the "prepare, never commit" middle ground; capture-indicator bullets follow T0036 (pet in the notch ear)
- 22:25 deny list (`sensor/deny.py`): password managers and their web vaults produce no events, no screenshot, not even their name, whatever the settings. Stale allowlist tests updated (Erik's removal in `1ebbe23`), step-pack test skips when the pack is absent. Handoff, judge page and storyline say "deny list, allowlist removed for the demo"
- 22:40 two offer dead ends closed on top of T0034 961d2f7: no-agent offers say "I can't do this one yet" + Show me once; zero search hits point to Show me once. Handoff "built so far" updated
- 22:40 handoff reworked: two flow GIFs from the pet's preview states (`docs/handoff-assets/flow-*.gif`), agent/tool workflow SVG, Langfuse evidence quoted inline from the traces (classic run 7ed7e81c vs. CUA run 02b3e048); judge page republished with the same
- 22:45 Langfuse challenge page `docs/langfuse-handoff.html` + new sections in `docs/langfuse-handoff.md` (traffic, privacy scores, customer case), numbers from live Langfuse queries
- 22:55 Langfuse page restyled in the Marble brief colours (cobalt + orange, DM Sans): a start view with four marbles, one sub-page per story (#claim, #fraud, #privacy, #traffic) plus #built
- 23:00 v2 `docs/langfuse-handoff-v2.html`: 10-slide deck "Pet × Langfuse × Marble Cognition", Langfuse paper for the evidence, Marble stage and marbles for the story
- 23:05 v1 extended: motto "Pet × Langfuse × Marble Cognition" with Langfuse and Marble logos (cut from the partner PDFs), a Marble Cognition section (timing, trust, depth, fit), Langfuse mark in the "How Langfuse showed it" boxes. v2 stays as an alternative
- 23:10 handoff v2 (`docs/handoff.html`): Marble Cognition design like the Langfuse page (cobalt stage, orange floor, DM Sans, marbles); start view with 8 marbles, one sub-page each (#flow #agent #evidence #decisions #hypotheses #real #privacy #next). GIFs, workflow SVG recoloured; new `capture-light.png`. v1 = tag `handoff-v1`
- 23:08 trace quotes from the judge page copied into the Langfuse page: claim + before/after excerpts in Story 1, cua-step-110 usage in Story 4
- 23:15 handoff v3: original workflow diagram on white, raised card on the start view (How it works) and the agent page; artifact version 1797113516-dcb0
