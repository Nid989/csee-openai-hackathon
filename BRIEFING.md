# Team briefing: CSEE x OpenAI Hackathon, Munich, 11-12 Dec 2026

5 minutes to read. After that you know the plan, how we split work without merge conflicts, and what to prepare before Friday.

## Schedule
| When | What | Where |
|---|---|---|
| Fri 11.12, 13:30 | Kickoff: partners present challenges, teams form, building starts | Mathäser Filmpalast, Bayerstraße 3-5 |
| Fri-Sat | Building | CSEE Hub, Karlsplatz 5, 4th floor |
| **Sat 12.12, 23:59** | **Demo due (hard).** We submit 30 min early | |
| Sun 13.12 | Demos on stage + awards (finalists only) | |

Not published yet: team size, submission format, and whether code written before the event is allowed. We ask at kickoff. This repo was created from the public, generic template [Duysburg/ai-hackathon-starter](https://github.com/Duysburg/ai-hackathon-starter), so the starting code should count as boilerplate.

## Setup before Friday (~20 min, 4 steps)
1. **Send duy your GitHub username.** Find it with `gh api user --jq .login`, or in your profile URL `github.com/<username>`. Your **handle** is that username with `@` in front, for example `@Duysburg`. duy adds you to this private repo; accept the invite from GitHub (email or github.com/notifications).
2. **Install, clone, set up.** Install [uv](https://docs.astral.sh/uv/) and git, log in with `gh auth login`. Then:
   ```bash
   git clone https://github.com/Duysburg/csee-openai-hackathon.git
   cd csee-openai-hackathon
   ./setup.sh
   ```
3. **That one command also sets your handle and turns on the hooks** (required; run `./setup.sh` again any time, it is safe). The hooks do three things. **gitleaks** scans every commit for API keys and blocks the commit if it finds one: this repo is private, so GitHub push protection is not available and this hook is our only guard. **ruff** lints and formats, so nobody fights over formatting. After every `git pull` the **task board** prints, including what teammates need from you.
4. **Join our Discord server** (duy sends the invite link) and set the channel **#naughty** to *Notification Settings → All Messages*. The bot posts there right after a push, one message per task: someone needs something, ✅ a task is done (pull and read its "For others"), 🚨 a critical task (help there first), and blocked tasks. Handles are **bold** so you spot yours fast. The bot does not ping you directly, so without "All Messages" you miss it.

Also: have your coding agent working on your laptop (Claude Code, Cursor or Codex). Optional: an OpenAI API key **with a hard budget limit** in `.env` (never commit it); the organisers may hand out credits at kickoff. Skim the partners below and bring one idea per partner.

## The 3 rules
1. **Own your task, touch only your files.** One task (usually one feature) = one file `tasks/T####-slug.md` = one owner. The file lists the folders you own (`paths`). You and your agents write only there and read everything. Shared files (entry point, schema, routing) belong to one owner too: ask for changes through rule 2. That is why nobody fights merge conflicts at 2 am.
2. **Ask in your own file, answer in yours.** Need something from a teammate? Add `- [ ] T#### @their-handle: what you need` under "Needs from others" in *your* task file and push. They see it on the board after their next `git pull`, and a bot posts it to our Discord channel right after your push (only new needs, blocked and done tasks, so the channel stays quiet). They answer under "For others" in *their* file (signatures, data shapes, gotchas). Urgent: also ping them in the chat yourself.
3. **Every LLM call goes through `ask()` / `ask_json()`** in `ai/llm.py`. Then every call shows up in Langfuse, the provider (OpenAI or Claude) switches via `.env`, and the stage demo replays offline with `LLM_CACHE=on`.

## 🚨 Urgent fix or feature: the critical lane
Set `priority: critical` in your own task file and push. The bot posts 🚨 to Discord and the board shows it on top. Rules: only when `main` is not demoable, 2+ teammates are blocked, or the jury would see the bug; at most **one** critical task at a time; everyone answers its needs before their own work, but the files stay the owner's; broken `main` with no fix in 15 min gets a `git revert` (never a force-push). Details: `AGENTS.md` → Critical lane.

## Good to know
- **Pull before you start, push small and often:** `git pull --rebase`, then push as soon as something works, at least every ~30 min. We work on `main`, no branches. `main` stays demoable; working states get a tag (`demo-ok-N`). CI shows lint and tests, it never blocks.
- **Any agent works, in plain language.** Claude Code, Cursor and Codex read `AGENTS.md`, so "set T0007 to doing" or "ask @ben for the API shape" works. Claude Code also has `/task T0007` (work on a task by the protocol) and `/sync @you` (what the team needs from you).
- **Board** any time: `uv run board.py`. Task ids have four digits, T0001 to T9999.
- **What wins:** read the 6 patterns at the top of `DEMO.md` before kickoff (5 min). Our edge for this jury: security of AI agents is rarely pitched, and a runner-up of OpenAI Build Week 2026 was an MCP security scanner.

Bring: laptop + charger, headphones, a power strip if you have one.

## Partners (public info, challenges unknown until kickoff)
| Partner | What they do | Likely challenge angle (our guess) |
|---|---|---|
| **OpenAI** (lead) | Models and APIs | Every track: make good use of the OpenAI API |
| **Langfuse** (tech) | Open-source LLM tracing, evals, prompt management | Show traces and evals in the demo |
| **[Spherecast](https://www.ycombinator.com/companies/spherecast)** | YC S24, Munich. "Agnes", an AI supply-chain manager for consumer-goods brands: what to produce, where, how to move inventory across factories, warehouses and sales channels | Demand forecasting or stock-out alerts from messy sales and ERP data; an agent that explains its supply decision |
| **[Lio](https://www.munich-startup.de/en/132627/lio-raises-25-7-million-euros/)** | Munich (ex askLio), $30M Series A led by a16z in 2026. Procurement agents on top of existing ERPs: analyse suppliers, compare offers, run approvals, place orders | Compare supplier offers from PDFs and emails, intake-to-purchase-order agent, negotiation support |
| **[Reonic](https://reonic.com/)** | Augsburg/Berlin. SaaS for solar, heat-pump, storage and wallbox installers: planning, 3D roof design, quotes; 4,500+ customers | Quote or system sizing from photos and documents, heat-load estimates, customer communication |
| **[Marble Cognition](https://siliconangle.com/2026/11/02/marble-cognition-raises-3-75m-for-its-ai-agent-workers-that-watch-and-learn-how-people-work/)** | Munich, CDTM founders, $3.75M pre-seed (Nov 2026). "Marble Coworkers": agents that learn office workflows by watching how people use software | Learn a workflow from a screen recording and replay it; privacy-safe capture of work data |

Our edge to keep in mind: one partner, one real user, one measurable before/after. Security and privacy (especially for Marble-style screen capture) is a story the jury rarely hears.
