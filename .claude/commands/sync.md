---
description: Pull the team's changes and tell me what affects my tasks
argument-hint: "@my-handle"
---
Sync me with the team. My handle: $ARGUMENTS (ask once if empty).

1. Run `git pull --rebase`, then `uv run board.py $ARGUMENTS`.
2. Read `git log --oneline -15` and the task files that changed since my last commit.
3. Report, short:
   - **Needs from me:** open "Needs from others" lines that mention my handle or my task IDs.
   - **Changed for me:** new or changed "For others" sections of tasks my tasks depend on.
   - **Team decisions:** new lines in `PROGRESS.md` → Decisions.
   - **Board:** what is doing, blocked, done.
   - **Checks for me:** the CHECKS lines marked 👉 (idle tasks to confirm or release, limit 2 in doing, orphan or old-version files I own).
4. Suggest which open need to answer first. Do not edit files of other owners.
