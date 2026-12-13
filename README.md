# Pet: a desktop coworker that finishes your repetitive tasks

Built at the CSEE × OpenAI hackathon (Munich, 11–12 Dec 2026) for the **Marble Cognition** track ("Task autocomplete for knowledge work"), with a **Langfuse** side track (observability and evals).

**What it does.** A small pet sits in the MacBook notch. While Assist me is on, it watches your work (never in a password manager, `sensor/deny.py`) and turns every screen event into a probability per stored workflow (`recipes/workflows/`). As soon as a workflow is a candidate (10 %) it lists the two most likely in the notch, with "Other" below them for your own words; from 80 % it offers to finish one, and an agent does the rest in your real apps. Demo: Lea, office manager at ACME, opens an invoice PDF and starts typing it into the ERP: the pet offers to book the other invoices. Then she sends one connection request to an applicant by hand: the pet offers to contact the others and fill the Excel sheet.

- **You stay in control:** one OK per offer, X shows the other likely workflows, a steer field changes the steps in words, and Esc is the emergency stop of a running agent.
- **It is honest:** a workflow without an agent says "I can't do this one yet" and asks to be shown once.
- **It is observable:** every LLM call is traced in Langfuse, with evals and scores per suggestion and run.

Details: [docs/handoff.md](docs/handoff.md) (product and how it works), [DEMO.md](DEMO.md) (pitch and live script), [docs/demo-video-storyline.md](docs/demo-video-storyline.md), [docs/langfuse-handoff.md](docs/langfuse-handoff.md), [evals/README.md](evals/README.md).

## How it fits together
| Part | Folder | Role |
|---|---|---|
| Pet UI | `app/` | Electron overlay (TypeScript/React). Talks to the brain over WebSocket. |
| Brain | `brain/` | One Python process: pet WebSocket (:8787), sensor, pattern mining, LLM steps, executor. |
| Sensor / Executor | `sensor/`, `executor/` | Observe Excel and Chrome; run the routine (API → selector → vision fallback) and verify each step. |
| Review | `review/` | After a run: explain it, refine the SOP, suggest new routines. |
| LLM layer | `ai/` | The only place that talks to a model: `ask()` / `ask_json()`, with demo cache, guard against prompt injection, Langfuse tracing. |
| Demo data | `demo/` | ERP "ACME Finanzen" (Next.js, :8792) with invoice PDFs, recruiting site recruit.demo (:8793) with `demo/applicants.xlsx`, start scripts. |
| Evals | `evals/` | Langfuse evaluators, 50-lead dataset, prompt experiment. |

## Run it (macOS with a notch, Excel and Google Chrome installed)

### One-time setup
1. Install [uv](https://docs.astral.sh/uv/) and a recent Node.js (22 or newer).
2. Run the setup (safe to run again, for example after a new dependency):
   ```bash
   ./setup.sh                # or: ./setup.sh @your-github-username
   ```
   It runs `uv sync` and `npm install` in `app/` and `demo/erp/`, sets your handle (`git config hackathon.handle`), installs the hooks (gitleaks + ruff before each commit, task board after each pull), creates `.env` from `.env.example`, runs `uv run smoke.py` once a key is set, and prints the board.
3. Put your keys in `.env` (never commit it): set `OPENAI_API_KEY`, leave `LLM_MODEL` empty. The `LANGFUSE_*` keys are optional (empty = tracing off). Then check: `uv run pytest -q` (offline) and `uv run smoke.py` (expect `[openai] ok`).
4. macOS will ask for permissions on first run (Automation for Excel, Accessibility and Screen Recording for the terminal and Electron). Allow them.

### Every time: start the demo (one command)
```bash
demo/start_both_demo.sh
```
It stops an old brain, pet and agent, starts the ERP (:8792) and recruit.demo (:8793) and resets both, copies the 6 invoice PDFs fresh to `~/Desktop/Invoices`, seeds four "Not contacted" people in `demo/applicants.xlsx`, arranges Chrome (two windows, right half), Finder (left half) and Excel, starts the pet (log: `recordings/pet.log`) and runs the brain in the terminal. Ctrl-C stops the brain and the pet. If a server does not come up in 60 s, the script prints the end of its log (`recordings/*.log`).

One workflow only: `demo/start_invoice_demo.sh` (ERP) or `demo/start_hr_demo.sh` (recruiting). Each script's header says what it resets and starts.

### Use it
1. Turn on Assist me: hover the notch and click "Assist me" (or press `Cmd+Shift+.`).
2. **Invoices:** open a PDF from Finder, in the ERP window click "+ Neue Rechnung" and start typing. The notch lists the likely workflows; once it is sure, it offers "Supplier invoice into the ERP". Accept: the agent books the open invoices (it skips the one with no total).
3. **Applicants:** take a "Not contacted" name from Excel, in recruit.demo go People → search → profile → Connect. The pet offers to do the others the same way. Accept: the agent connects them and fills Status, Last contact and Notes.
4. **Other:** in the list, type what you want ("the first one, but only Nordlicht", "send Jonas a thank-you message") and press Enter. The pet offers that workflow changed by your words, or a new task ("New: …") that the generic agent does on yes.
5. After an answer or a run, recognition starts again from zero.

Keys: `Cmd+Shift+.` toggles watching, `Esc` stops a running agent (emergency stop). Tray icon: watching on/off, choose pet, restart, quit.

**Earlier prototype:** the first flow (message 10 leads from `demo/leads.xlsx` on a mock network at :8790) still runs with `uv run python -m demo.reset --clean`, `uv run python dev.py site`, `demo/chrome.sh`, `uv run python dev.py brain` and `cd app && npm run dev` (hot reload). It is not what we demo.

### Rehearse and test
| Command | What it does |
|---|---|
| `uv run python -m demo.check_hr_recogniser` | Scripted check of the workflow recogniser on the real recruiting site (stop the HR site first: it needs :8793). Exit code 1 if a workflow is offered wrongly. |
| `uv run python -m demo.e2e` | Earlier prototype (leads flow): full scripted run against its own brain. Must end with `31/31 checks passed`. |
| `LLM_CACHE=on demo/start_both_demo.sh` | Replays recorded LLM answers from `.llm-cache/` (the agent's own CUA calls are not cached). Rehearse once with it on. |
| `uv run pytest -q` | Python tests (offline). |
| `cd app && npm test` | Pet UI engine tests. |
| `cd app && npm run fake-brain` | Scripted fake brain on ws://127.0.0.1:8787/pet for UI work. |
| `uv run ruff check . && uv run ruff format --check .` | Lint (also run by CI). |

### Troubleshooting
- **Port 8787, 8792, 8793 or 9222 already in use:** the start scripts stop an old brain, pet and agent and restart recruit.demo; the ERP and Chrome are reused. If something still hangs, stop it by hand and start again.
- **Edit or pull not picked up:** the start scripts do not hot-reload. A running brain keeps the code it started with: run the script again. (Hot reload is `dev.py` of the earlier prototype.)
- **Pet does not react:** the brain must be running before or after the app; check the tray icon says "Watching".
- **No keys / offline:** set `BRAIN_LLM=off` to run without LLM calls, or use `LLM_CACHE=on` after one rehearsal.
- **An agent is stuck:** press `Esc` (emergency stop), then run the start script again: it resets the ERP, the PDFs and the applicant sheet.

## The LLM layer
```python
from ai.llm import ask, ask_json

text = ask("Summarize this ticket: ...", system="You are a terse support engineer.")
offer = ask_json("Extract the offer: ACME sells 100 bolts for 42 EUR.", OfferModel)  # a pydantic model
```
Never create SDK clients elsewhere: provider switch, demo cache and Langfuse tracing live in `ai/llm.py`.

| `.env` switch | Effect |
|---|---|
| `LLM_PROVIDER` | `openai` (default) or `anthropic`. |
| `LLM_MODEL` | Model id. Empty = `gpt-6.1-terra` (cheap tier); `gpt-6-luna` for high-volume work. |
| `LLM_CACHE=on` | Stores answers in `.llm-cache/` and serves repeats from disk. |
| `LANGFUSE_*` | Traces every call. Empty = tracing off. |

## Team workflow
Work is split into one file per task in `tasks/` with exactly one owner; agents and humans follow [AGENTS.md](AGENTS.md). Team state is in [PROGRESS.md](PROGRESS.md); `uv run board.py` prints the task board. Onboarding: [BRIEFING.md](BRIEFING.md). `notify.py` posts new needs and blocked/done tasks to the team's Discord after each push (see `.github/workflows/notify.yml`). Secrets live only in `.env`; install the commit hooks with `uvx pre-commit install` (gitleaks + ruff).
