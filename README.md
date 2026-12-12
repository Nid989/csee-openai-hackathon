# Pet: a desktop coworker that finishes your repetitive tasks

Built at the CSEE × OpenAI hackathon (Munich, 11–12 Dec 2026) for the **Marble Cognition** track ("Task autocomplete for knowledge work"), with a **Langfuse** side track (observability and evals).

**What it does.** A small cat sits beside the MacBook notch. While watching is on, it observes your work in allowlisted apps with plain code (no LLM tokens), notices when you repeat a routine, and asks whether it should do the rest. Demo: after you message two leads by hand (copy the name from Excel, search, open the profile, send a message, write "Sent"), the cat offers to do the other eight in your real Chrome and Excel.

- **You stay in control:** you approve a preflight card of drafts, every send is verified in the page before Excel says "Sent", unsure rows (e.g. two people with the same name) are parked as a question, and Esc stops it at any time.
- **It remembers:** a routine is saved as a skill only if you say so, and is recalled later even on a sheet with reordered columns.
- **It is observable:** every LLM call is traced in Langfuse, with evals and scores per suggestion and run.

Details: [DEMO.md](DEMO.md) (pitch and live script), [PLAN_Reconciled_V2.md](PLAN_Reconciled_V2.md) (design), [docs/demo-video-storyline.md](docs/demo-video-storyline.md), [evals/README.md](evals/README.md).

## How it fits together
| Part | Folder | Role |
|---|---|---|
| Pet UI | `app/` | Electron overlay (TypeScript/React). Talks to the brain over WebSocket. |
| Brain | `brain/` | One Python process: pet WebSocket (:8787), sensor, pattern mining, LLM steps, executor. |
| Sensor / Executor | `sensor/`, `executor/` | Observe Excel and Chrome; run the routine (API → selector → vision fallback) and verify each step. |
| Review | `review/` | After a run: explain it, refine the SOP, suggest new routines. |
| LLM layer | `ai/` | The only place that talks to a model: `ask()` / `ask_json()`, with demo cache, guard against prompt injection, Langfuse tracing. |
| Demo data | `demo/` | Mock "network" website (:8790), demo workbooks, reset and end-to-end scripts. |
| Evals | `evals/` | Langfuse evaluators, 50-lead dataset, prompt experiment. |

## Run it (macOS with a notch, Excel and Google Chrome installed)

### One-time setup
1. Install [uv](https://docs.astral.sh/uv/) and a recent Node.js (22 or newer).
2. Run the setup (safe to run again, for example after a new dependency):
   ```bash
   ./setup.sh                # or: ./setup.sh @your-github-username
   ```
   It runs `uv sync` and `npm install` in `app/`, sets your handle (`git config hackathon.handle`), installs the hooks (gitleaks + ruff before each commit, task board after each pull), creates `.env` from `.env.example`, runs `uv run smoke.py` once a key is set, and prints the board.
3. Put your keys in `.env` (never commit it): set `OPENAI_API_KEY`, leave `LLM_MODEL` empty. The `LANGFUSE_*` keys are optional (empty = tracing off). Then check: `uv run pytest -q` (offline) and `uv run smoke.py` (expect `[openai] ok`).
4. macOS will ask for permissions on first run (Automation for Excel, Accessibility and Screen Recording for the terminal and Electron). Allow them.

### Every time: start the demo in dev mode with hot reload (steps 2, 3, 5 and 6 each keep running, so use a separate terminal tab for each; run everything from the repo root, `app/` for step 6)
1. **Reset to a clean state** (nobody done yet, no saved skills, so the first routine is a discovery):
   ```bash
   uv run python -m demo.reset --clean
   ```
2. **Mock website** (port 8790):
   ```bash
   uv run python dev.py site
   ```
3. **Chrome** with remote debugging (port 9222), opened on the mock site:
   ```bash
   demo/chrome.sh
   ```
4. **Excel:** open `demo/leads.xlsx`. Put Excel on the left half of the screen and Chrome on the right half.
5. **Brain** (WebSocket on port 8787):
   ```bash
   uv run python dev.py brain
   ```
6. **Pet:**
   ```bash
   cd app && npm run dev
   ```
   The cat appears next to the notch.

**Hot reload:** save a file and the matching process picks it up, no manual restart.

| Terminal | What reloads | How |
|---|---|---|
| `dev.py brain` | `ai/`, `brain/`, `executor/`, `sensor/`, `review/` (`.py` files and `ai/prompts/*.md`) | Restarts the brain (about 1 s). A running routine ends, the pet reconnects by itself. |
| `dev.py site` | `demo/*.py`, `demo/mock-linkedin/people.json` | Restarts the mock site. Its state is kept in `demo/.site-state.json`. HTML, CSS and JS of the mock are read per request: just reload the Chrome tab. |
| `npm run dev` | `app/src/renderer` (React, CSS) | The pet window reloads. |
| `npm run dev` | `app/src/main`, `app/src/preload` | Electron restarts. |

For the stage or a plain run without reload, use `uv run python -m brain`, `uv run python -m demo.site` and `npm start` instead (`npm run dev -- --mode=stage` opens the mock desktop with reload).

### Use it
1. Do leads 1 and 2 by hand: copy the name, search, open the profile, "Message", send, write "Sent" in Excel.
2. The cat offers to do the other 8. Accept, review the preflight card, approve.
3. Answer the parked question if one appears (namesake), then save the routine when asked.
4. Optional recall test: open `demo/leads-fresh-reordered.xlsx` and start the first lead by hand. The cat offers the saved routine.

Keys: `Cmd+Shift+.` toggles watching, `Esc` stops a run. Tray icon: watching on/off, choose pet, restart, quit.

### Rehearse and test
| Command | What it does |
|---|---|
| `uv run python -m demo.e2e` | Full scripted demo against its own brain (needs nothing on port 8787). Must end with `31/31 checks passed`. |
| `LLM_CACHE=on uv run python dev.py brain` | Replays recorded LLM answers from `.llm-cache/`: the stage demo then runs offline and identically. Rehearse once with it on. |
| `uv run python -m demo.reset` | Reset with leads 1 and 2 already done (rehearsal state). `--clean` for nobody done. |
| `uv run pytest -q` | Python tests (offline). |
| `cd app && npm test` | Pet UI engine tests. |
| `cd app && npm run stage` | Mock desktop showing every pet state, no notch or brain needed (`npm run dev -- --mode=stage` for the same with hot reload). |
| `cd app && npm run fake-brain` | Scripted fake brain on ws://127.0.0.1:8787/pet for UI work. |
| `uv run ruff check . && uv run ruff format --check .` | Lint (also run by CI). |

### Troubleshooting
- **Port 8787, 8790 or 9222 already in use:** a previous brain, site or Chrome is still running. Stop it, then start again.
- **Edit not picked up:** the brain restarts on `.py` files and prompts only; data files such as `skills/` or the ledger never trigger a restart.
- **Cat does not react:** the brain must be running before or after the app; check the tray icon says "Watching".
- **No keys / offline:** set `BRAIN_LLM=off` to run without LLM calls, or use `LLM_CACHE=on` after one rehearsal.
- **A step is stuck:** press `Esc`, then `uv run python -m demo.reset --clean`.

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
