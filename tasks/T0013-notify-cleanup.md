---
id: T0013
title: Notify bot groups by work package and deletes stale lines
owner: "@Duysburg"
status: done
priority: medium
paths: [notify.py, tests/test_notify.py, .github/workflows/notify.yml, .gitignore]
---
## Goal
The Discord bot posts one message per task (work package), without 🔥. When a need is ticked or removed, a task leaves blocked or critical, or the owner changes, the bot removes that line from its message, and deletes the message once it is empty.

## Context
Webhook only, no bot account. The webhook cannot read the channel, so `notify.py` keeps the ids of its messages in the GitHub Actions cache (key `notify-state-<run id>`, the newest restored). A lost cache or two parallel runs only leave an old message in the channel. Messages posted before this change have no stored id: delete them by hand.

## Needs from others

## For others
- Nothing to do. A claimed task (owner changed) is posted again under the new handle, the `@unassigned` lines go.
- Each message header says `pushed by <github-login>`: the user whose push triggered it (`GITHUB_ACTOR`). Edits keep the original pusher.
- A need `T#### @handle: ...` shows the **current owner** of T####, not the handle typed when the need was written. Old messages refresh only when their own task file is pushed again. `board.py` still shows the typed handle.
- `gh workflow run notify.yml` posts a test line that names who triggered it, pings nobody and deletes itself after 60 s.

## Log
- 22:30 created
- 22:45 done: one message per task, no 🔥, stale lines edited out, empty messages deleted. 7 offline tests. Docs in README, BRIEFING, AGENTS updated.
- 00:30 every bot message starts with @everyone (allowed_mentions everyone), so the whole team gets pinged. Edits do not ping again.
- 02:45 header names the GitHub user who pushed (`pushed by <login>`, from GITHUB_ACTOR). 8 notify tests.
- 02:50 needs show the current owner of the task they wait on (a released task no longer names its old owner); test post names the trigger, pings nobody, deletes itself after 60 s. 10 notify tests.
- 10:05 done messages list what was finished: the Log lines the done push added (max 3, 300 chars each), else the Goal's first line. 11 notify tests.
- 10:30 done line is now one short line: `✅ done by <pusher>: <first sentence of Goal>` (Log line of the push if no Goal), max 120 chars. 11 notify tests.
