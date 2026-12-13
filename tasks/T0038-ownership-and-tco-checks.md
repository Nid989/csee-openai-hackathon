---
id: T0038
title: Collaboration checks: ownership lease (limit 2), idle tasks free up, dead code and old versions flagged
owner: "@Duysburg"
status: done
priority: medium
paths: [board.py, checks.py, tests/test_checks.py, tests/test_board.py, .claude/commands/, tasks/_TEMPLATE.md]  # + sections Ownership, Task protocol, Cost of ownership in AGENTS.md (T0001)
---

## Goal
The board names ownership and cost-of-ownership problems and the person who decides: max 2 tasks in doing, idle tasks free themselves, every contributor and code file has an owner, old versions get retired.

## Context
duy's feedback on the collaboration tooling (2026-12-13): too many dead code dumps; no way to know what is the current version of a tool; contributors must have and confirm their ownership; max 2 at a time; dead ownerships must free up. v1 here, feedback rounds follow.

## Needs from others

## For others
- `uv run board.py` prints a CHECKS section after the lanes; 👉 marks lines that name your handle. `uv run board.py audit` prints only the checks, with full file lists.
- `uv run board.py claim|confirm|release T####`: pull, edit the task file (owner, status, Log line), commit only that file as `T####: <action>`, push. claim refuses a 3rd task in doing and a task whose owner was active in the last 12 h.
- Activity of a task = newest commit that changes its task file or names `T####` in the subject (`checks.idle_hours`). Remind from 4 h, free (🆓) from 12 h. Constants at the top of `checks.py`.
- Team = `PROGRESS.md` → Team rows `| @handle (Git Name) |`; git author names map to handles through it.
- Optional frontmatter `keep: [...]`: files the old-version check skips on purpose.
- `SHARED` in `checks.py` = boilerplate nobody must own (ai/, board.py, notify.py, ...).
- Gotcha: a duplicate task id blocks claim/confirm/release for that id until one file is renumbered.

## Log
- 12-13 12:10 v1: checks.py (duplicate ids, owners not in Team, limit 2 in doing, idle per owner, authors without an open task, commits without a task id, missing paths, orphan code files, old-version names) + claim/confirm/release/audit in board.py; AGENTS.md rules; 6 new tests, full suite green; claim/confirm/release tried end to end against a local bare clone, not on GitHub
