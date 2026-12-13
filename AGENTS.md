# Agent instructions (Claude Code, Cursor, Codex, any agent)

Read this first. Then read `PROGRESS.md` (team state) and the task file you work on in `tasks/`.

## A person wants to start or try the app
Before you start anything, tell the person to read these, and point them to the paths:
1. **Handoff docs:** `docs/handoff.md` (or `docs/handoff.html`) for the product and how it works, and `docs/langfuse-handoff.md` for tracing and evals.
2. **Demo scripts:** `demo/start_invoice_demo.sh` (ERP × PDF invoices) and `demo/start_hr_demo.sh` (HR outreach, mock LinkedIn). `demo/start_both_demo.sh` runs both with one pet and one brain: it is the flow we demo.
Each script's header comment says what it resets and starts. One-time setup first: `./setup.sh` (see `README.md`).

## The project
- **Challenge:** _(fill in at kickoff: partner + problem statement, link)_
- **Our pitch in one sentence:** _(fill in)_
- **Stack:** _(fill in: language, framework, model, hosting)_
- **Demo deadline:** _(fill in, hard)_. Everything serves a working demo.
- **Models (2026-12-11):** coding agents (Codex etc.) code the product with **`gpt-6.2-sol`, reasoning medium**; `gpt-6.2-astra` only for one hard step, ask your human first. The product's own LLM calls use the cheap tier: `gpt-6.1-terra` (default in `ai/llm.py`), `gpt-6-luna` for high-volume work (LLM judge, eval runs).
- **LLM calls:** always through `ai/llm.py` → `ask()` / `ask_json()`. Do not create SDK clients elsewhere, so provider switch, demo cache and Langfuse tracing stay in one place.

## Ownership (why we have no merge conflicts)
- **One task = one file = one owner.** `tasks/T####-slug.md`. The owner is one human, and the owner's agents act for them.
- **Anyone may change any code.** A task's `paths` say who leads that area, not who may edit it. Before changing code under another task's `paths`, pull, keep the change small, and add a Log line in `PROGRESS.md` naming the files so the lead knows.
- **Shared code** (`ai/`, config) is open to everyone the same way; say what you changed in `PROGRESS.md`.
- `PROGRESS.md` is append-only (log lines, decisions). Git merges parallel appends by itself (`.gitattributes`).
- **Ownership is a lease, not a flag.** Claim with `uv run board.py claim T####`. It refuses a 3rd task in `doing` (limit 2: quality over parallel starts) and a task someone else is active on.
- **Idle tasks free themselves.** Activity = a commit that changes the task file or names its id (`T####: ...`). From 4 h idle the board asks the owner to confirm (`uv run board.py confirm T####`) or release (`uv run board.py release T####`). From 12 h idle (🆓) anyone may claim it; the claim logs whom it came from.
- **Every contributor owns their work.** Your handle is in `PROGRESS.md` → Team with your git name (`| @handle (Git Name) |`), every commit names its task, every code file sits in some task's `paths`. The board's CHECKS section names who breaks this.

## Task protocol (every agent follows it)
1. **Start:** `git pull --rebase`, then `uv run board.py` (a 🚨 critical task and open needs for your human first). Read `AGENTS.md`, `PROGRESS.md`, your task file, and "For others" of every task you depend on.
2. **Claim:** `uv run board.py claim T####` (sets owner and `status: doing`, commits, pushes). Set your handle once: `git config hackathon.handle @you`.
3. **Work** mainly inside your `paths`. You may change code in other areas too (see Ownership); for bigger requests to another task, add a line to *your* file under "Needs from others" (`- [ ] T#### @handle: what`), push, tell the human.
4. **Hand off:** keep "For others" current: what you built, how to call it, data shapes, gotchas. That section is how agents pass context to each other.
5. **Finish:** retire what your work replaced (see Cost of ownership). Set `status: done` (or `blocked` + reason), add a Log line, commit `T####: <what>`, push. Report to your human: what changed, how to run it, what is not done.
6. **Sync often** (`/sync` in Claude Code, or `uv run board.py @your-handle`): answer open needs that mention you in *your* "For others".

## Cost of ownership (no dead code dumps)
Writing code is a one-off payment. Keeping it costs every reader and every agent attention, forever. So:
- **The owner decides what is current.** Only the owner of a file's task knows its intent, so only they say "current" or "retire". `uv run board.py audit` lists each suspect file with its owner.
- **One current version per tool.** A file named like a second version (`v2`, `prototype_`, `old`, `copy`, `backup`) is flagged until its owner deletes the older one, renames the keeper, or lists it under `keep: [...]` in the task frontmatter (a file kept on purpose, e.g. a frozen handoff).
- **Retire on finish.** When your task replaces code, a script or a doc, delete the old one in the same task. Git history is the archive: name the commit in your Log. No `old/`, `archive/` or `_unused` folders.
- **No orphans.** Code that no task's `paths` covers has no owner: the agent that wrote it adds it to its task's `paths`, or deletes it. A `paths` entry for a file that is gone gets dropped.

## Critical lane 🚨 (`priority: critical`, for an urgent fix or feature)
- **Only for:** `main` is not demoable (crash, broken entry point), it blocks 2+ teammates, or a bug the jury would see. A feature is critical only if the demo fails without it. Everything else is `high`.
- **One at a time.** At most one open critical task. A second one: agree in the chat which one wins, the other drops to `high`.
- **Raise it:** set `priority: critical` in your own task file (or create a fix task you own) and push. The bot posts 🚨 to Discord, the board shows it on top. Its needs and blocks carry 🚨.
- **Help first, ownership stays:** everyone answers its needs before their own work, in their own "For others". The owner may pair with one helper, but the files stay the owner's.
- **Broken `main` and no fix in 15 min:** the owner reverts the breaking commit with `git revert` (never reset or force-push), so `main` is demoable again.
- **Close:** `status: done`, the bot posts ✅.

## Rules for agents
- Stay inside the task. Do not refactor unrelated code.
- Prefer the simplest thing that makes the demo work. No speculative abstractions.
- Secrets only in `.env` (see `.env.example`). Never read, print or commit `.env`.
- Blocked > 20 min: set `status: blocked` with the reason and tell your human. No silent rabbit holes.
- Decisions (stack, scope cuts, API choices) go to `PROGRESS.md` → Decisions, one line with the why.
