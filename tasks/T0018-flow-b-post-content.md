---
id: T0018
title: "Flow B: post content from a list of ideas (second test case)"
owner: "@Duysburg"
status: doing
priority: high
paths: [demo/feed.py, demo/notes.py, demo/posts.xlsx, sensor/notes.py, executor/notes.py, tests/test_flow_b_posts.py, tests/test_notes_source.py, tests/fixtures/two-posts.jsonl, tests/fixtures/two-posts.snapshot.json, tests/fixtures/make_two_posts.py]  # + lines marked "T0018" in demo/site.py, brain/plan.py, brain/writer.py, brain/server.py, sensor/observer.py, executor/run.py, executor/drivers.py (code of @NoFunCode, changed at @Duysburg's request)
---

## Goal
A second routine next to the lead outreach: take a post idea, open the feed, "Start a post", paste, "Post", mark "Posted". The pet notices it, offers it, runs it with approval, and verifies each post in the feed.
Done when: the offline test case passes (done, incl. SOP + preflight), and the live run posts the 3 open ideas with approval and marks them "Posted" (needs T0008 + T0010, see below).

## Context
- Decided 2026-12-12 09:20 by @Duysburg: build Flow B instead of a teaser (reverses the 09:10 teaser decision in T0017), so we have a second test case.
- **Data ingestion: Flow B takes its post ideas from a notes app** (decided 2026-12-12 09:45, @Duysburg). The post ideas (text snippets) live in a notes app in the background. Why: we show that Marble ingests many kinds of data points, not only spreadsheets: Excel cells (Flow A), notes (Flow B), browser DOM, clicks and typed values.
  - **Built (10:50):** Apple Notes folder "Post ideas" = one table. Each note is a record (Title, Text, Status); Status "Posted" = ✅ in front of the title. Notes looks like a spreadsheet to brain/ and executor/ (app_class `spreadsheet`, app name "Notes"), so miner, SOP writer and executor run unchanged.
  - The brain switches the source by the front app: Notes in front → `notes:Post ideas`, Excel in front → its active workbook, any other app (Chrome) → keep the source. Switching resets the watcher, so start Flow B in Notes and wait ~3 s before the first copy.
  - A copy in Notes is recorded only when the text matches a note in the allowed folder; copies from other notes are dropped.
  - `demo/posts.xlsx` stays as an Excel fallback.
- Mock: `GET /feed`, `GET /api/posts`, `POST /api/post`; `__reset?seed=1` pre-fills the 2 posts done by hand. Memory only.
- Offline result (`tests/test_flow_b_posts.py`): miner and plan builder find the post routine without code changes: 1 candidate, parameter `Text`, steps post-button → post-input → publish-button → Status.
- **Irreversible actions must be tagged.** Publishing a post is an irreversible action, like sending a message: it must be tagged `irreversible` and may only run after approval in the preflight. Today `brain/plan.py mark_irreversible` tags only sends after a *messaging* input, so "Post" is not tagged and the executor would publish without approval. Pinned as `xfail(strict=True)` in the test; it turns red once tagged, then remove the marker.

## Needs from others
- [ ] T0010 @NoFunCode: FYI, T0018 added hook lines in `demo/site.py` (marked `# T0018`: import, nav link, `/feed`, `/api/posts`, `/api/post`, feed reset in `/__reset`). Committed with `SKIP=ruff-format` so your file is not reformatted. Object if you want it differently.
- [x] 🔒 T0008 @NoFunCode: There are irreversible actions beyond sending a message: publishing a post (and later any submit that makes content public or changes data for others). Tag them `irreversible` in `mark_irreversible`, so they run only after preflight approval. Minimum: a submit/click after a record value is written into a browser textfield (here `post-input` → `publish-button`). Check: `tests/test_flow_b_posts.py::test_publish_is_irreversible` passes (then drop the xfail). **Done by T0018 at @Duysburg's request (fbd9821):** post/caption fields count as content input, a click into a textfield is never a send; xfail removed.
- [x] T0010 @NoFunCode: executor for a non-message send: verify the post in `/api/posts` or `[data-testid=post-item]` (today: `msg-sent` / `/api/send` only), write Status "Posted" (today hard-coded "Sent"), and approve pasted (not generated) text in the preflight (today `plan.drafts` only from GENERATE). Without this, the live run hands every post back. **Done by T0018 at @Duysburg's request (fbd9821):** `writer.plan` drafts = the pasted row value when there is no message template; delivery check also reads `post-item` (and survives the feed reload); rows with Status Posted are skipped. Status "Posted" comes from the recorded write-back. Not yet run live in Chrome + Excel.
- [x] T0007/T0010 @NoFunCode: notes app as a data source for Flow B. **Done by T0018 at @Duysburg's request:** `sensor/notes.py` (NotesSource, copy → record_ref), `poll_notes_once` in `sensor/observer.py`, `executor/notes.py` (NotesBook, same interface as ExcelBook), source switch by front app in `brain/server.py`. Please review.
- [ ] T0005 @NoFunCode: live script for Flow B: `uv run python -m demo.notes` (seed the Notes folder), Notes + Chrome side by side, copy an idea, Start a post, paste, Post. Twice by hand, then the pet offers the rest.

## For others
- Data: `uv run python -m demo.notes` (re)creates the Notes folder "Post ideas" (5 notes, 2 with ✅); `--clean` for none done. Only touches notes with the demo titles. Folder name: `PET_NOTES_FOLDER`. Excel fallback: `uv run python -m demo.feed` writes `demo/posts.xlsx`.
- Source id: `notes:<folder>`; record id = last part of the note id (`p1296`). `NotesBook.write_field` only writes Status.
- Stable testids: `nav-feed`, `post-button`, `post-dialog`, `post-input`, `publish-button`, `post-item`, `feed`.
- API: `GET /api/posts` → `{"posts": [{"id", "text", "ts"}]}`; `POST /api/post {"text"}` → `{"ok", "post"}` (400 on empty text).
- Fixture: `tests/fixtures/two-posts.jsonl` (+ `.snapshot.json`), source `notes:Post ideas`; rebuild with `uv run python tests/fixtures/make_two_posts.py`.

## Log
- 09:40 created by @Duysburg's agent; mock feed, ideas sheet, fixture and test built (5 passed, 1 xfail = the irreversible finding); checked in the browser (post appears in the feed)
- 09:45 notes app decided as the data source for Flow B (data ingestion, many kinds of data points); irreversible actions phrased as a tagging rule
- 10:20 at @Duysburg's request fixed directly in T0008/T0010 code (fbd9821): irreversible tagging for posts, preflight approval of pasted text, feed verification; 240 tests green. Notes adapter still open (sensor + brain + executor)
- 10:55 Apple Notes source built (sensor, brain source switch, executor NotesBook); live-checked: front-app switch, copy with record_ref, ✅ write. 245 tests pass; 1 failure in executor/tests/test_lanes.py exists without these changes. Full live run (Notes → Chrome → pet) not yet done
