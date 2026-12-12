# AI hackathon starter

A starting point for a short team hackathon:
- **Coordination as Markdown:** one file per task with exactly one owner, plus a shared state file. Humans and coding agents read the same files and pass context through them, without merge conflicts.
- **One LLM entry point:** `ask()` for text, `ask_json()` for structured output. It works with OpenAI or Claude, is traced in Langfuse, and has a demo cache for offline replay.
- **Secret protection:** keys stay out of the repo.

It does not contain product code. The team chooses the product at kickoff. New here? Read `BRIEFING.md`.

| File | Purpose |
|---|---|
| `BRIEFING.md` | Team briefing: schedule, how we work, prep before the event, partners. |
| `AGENTS.md` | Project context, ownership rules and the task protocol. Claude Code (via `CLAUDE.md`), Cursor and Codex read it. |
| `tasks/` | One file per task: owner, status, priority, owned `paths`, needs, handoff. Copy `tasks/_TEMPLATE.md`. |
| `board.py` | Kanban from the task files, plus open requests to you. Prints itself after every `git pull` once hooks are installed. |
| `PROGRESS.md` | Team state: status, timeline, decisions, log, demo checklist. Append-only. |
| `DEMO.md` | Pitch structure, live script, backup plan, jury questions. |
| `ai/llm.py` | `ask(prompt, system=None) -> str` and `ask_json(prompt, Schema) -> Schema`. |
| `.claude/commands/` | Claude Code commands: `/task T####` (work on a task by the protocol) and `/sync @you`. |
| `notify.py` | Posts new needs and blocked/done tasks to the team's Discord channel after every push. Run by `.github/workflows/notify.yml`. |
| `smoke.py` | One live call through `ask()` to check keys, provider and tracing. |
| `tests/` | Offline tests (no keys, no network). |
| `.env.example` | Names of all keys and switches. Copy it to `.env`. Never commit `.env`. |

## Setup (5 min, needs [uv](https://docs.astral.sh/uv/))
```bash
uv sync
uv run pytest -q                  # offline, no keys needed
cp .env.example .env              # fill in keys + LLM_MODEL
uv run smoke.py                   # expect: [openai] ok
git config hackathon.handle @you  # your GitHub handle, used by board.py
uvx pre-commit install            # gitleaks + ruff before each commit, task board after each pull
```

## The LLM layer
```python
from pydantic import BaseModel

from ai.llm import ask, ask_json


class Offer(BaseModel):
    supplier: str
    price_eur: float


answer = ask("Summarize this ticket: ...", system="You are a terse support engineer.")
offer = ask_json("Extract the offer: ACME sells 100 bolts for 42 EUR.", Offer)
```

| Switch (`.env`) | Effect |
|---|---|
| `LLM_PROVIDER` | `openai` (Responses API) or `anthropic` (official SDK, default model `claude-opus-5-5`, server-side refusal fallback on) |
| `LLM_MODEL` | Model id. Empty = `gpt-6.1-terra` (cheap tier); `gpt-6-luna` for high-volume work. |
| `LLM_CACHE=on` | Stores every answer in `.llm-cache/` and serves repeats from disk. Rehearse once, then the stage demo runs offline with identical answers. |
| `LANGFUSE_*` | Traces every `ask()` / `ask_json()` call. Empty = tracing off. |

## Secrets
- Keep keys only in `.env`. Use one key per person, each with a spending limit set by its provider.
- The gitleaks pre-commit hook catches a key before the commit. **Required for every teammate:** this repo is private on a personal account, so GitHub push protection is not available here.

## Team chat notifications (Discord)
A push notifies nobody on GitHub. `.github/workflows/notify.yml` runs `notify.py` after every push to `main` that touches `tasks/` and posts to one Discord channel, only what someone must act on: **new needs, tasks that became blocked, tasks that became done**, one message per task. Starting a task and code-only pushes stay silent. When a need is ticked or a task is no longer blocked, the bot takes that line out of its message and deletes an empty message (message ids kept in the Actions cache; older messages: delete by hand).

Setup (~5 min, once, by the repo owner):
1. Discord webhooks work only in a **server channel**, not in a group DM. Create a small server (+ → Create My Own), invite the team, use one channel.
2. Channel settings → Integrations → Webhooks → New Webhook → Copy Webhook URL. No bot account is needed.
3. `gh secret set DISCORD_WEBHOOK_URL` and paste the URL when asked. It is a secret: never put it in a file or a chat.
4. Test: `gh workflow run notify.yml`. A test line naming you appears in the channel within ~30 s, pings nobody and deletes itself after 60 s.

Messages name GitHub handles; they do not ping Discord accounts. Kill switch: delete the webhook in Discord.

## CI
GitHub Actions runs ruff and the offline tests on every push. It is information, not a gate: there is no branch protection, so a red run never blocks a merge.

## Use it
1. Create a new repo from this template with "Use this template". Keep it private during the event.
2. At kickoff, fill the blanks in `AGENTS.md` → The project, then do T0001 and T0002 in `tasks/`.
3. Give each agent its task: in Claude Code `/task T0007`, elsewhere "Read AGENTS.md, then work on tasks/T0007-*.md by the task protocol."

_Before submission, replace this README with the project README._
