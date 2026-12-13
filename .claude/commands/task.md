---
description: Work on one task you own, following the task protocol in AGENTS.md
argument-hint: T####
---
Work on task $ARGUMENTS for me.

1. Run `git pull --rebase`. Read `AGENTS.md`, `PROGRESS.md` and `tasks/$ARGUMENTS-*.md`.
2. Check the `owner` field. If it is not me (ask me once for my handle if you do not know it), stop and tell me who owns it.
3. Read "For others" in every task this one depends on.
4. Run `uv run board.py claim $ARGUMENTS` (sets `status: doing`, commits, pushes). If it refuses (limit 2 in doing, or someone else is active on it), stop and tell me why.
5. Implement the Goal. Edit only the task file and the files under its `paths`. If you need something from another task, add a line under "Needs from others" in this file and tell me, never edit their files.
6. Run what proves it works (tests, `uv run smoke.py`, the app).
7. Retire what this work replaced (AGENTS.md → Cost of ownership) and add new code files to `paths`. Update "For others" (signatures, how to call it, gotchas) and the Log. Set `status: done` or `blocked` with the reason. Commit `$ARGUMENTS: <what>`, push.
8. Report in three lines: what changed, how to run it, what is not done.
