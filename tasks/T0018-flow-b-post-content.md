---
id: T0018
title: "Flow B: post content from a list of ideas (second test case)"
owner: "@Duysburg"
status: doing
priority: high
paths: [demo/feed.py, demo/posts.xlsx, tests/test_flow_b_posts.py, tests/fixtures/two-posts.jsonl, tests/fixtures/two-posts.snapshot.json]  # + hook lines marked "T0018" in demo/site.py (T0010, @NoFunCode informed via Needs)
---

## Goal
A second routine next to the lead outreach: take a post idea, open the feed, "Start a post", paste, "Post", mark "Posted". The pet notices it, offers it, runs it with approval, and verifies each post in the feed.
Done when: the offline test case passes (done), and the live run posts the 3 open ideas with approval and marks them "Posted" (needs T0008 + T0010, see below).

## Context
- Decided 2026-12-12 09:20 by @Duysburg: build Flow B instead of a teaser (reverses the 09:10 teaser decision in T0017), so we have a second test case.
- Source of the ideas: **Excel sheet `demo/posts.xlsx` (sheet "Ideas": PostID, Topic, Text, Status)** for now. @Duysburg's preferred source is a notes app with post ideas (text snippets) in the background. Today records come only from the Excel enricher (`SourceSnapshot`); the DOM sensor emits no `copy` with provenance, so a notes app needs a new source adapter in sensor + executor (T0007/T0010). Stretch, after scope freeze only.
- Mock: `GET /feed`, `GET /api/posts`, `POST /api/post`; `__reset?seed=1` pre-fills the 2 posts done by hand. Memory only.
- Offline result (`tests/test_flow_b_posts.py`): miner and plan builder find the post routine without code changes: 1 candidate, parameter `Text`, steps post-button → post-input → publish-button → Status.
- **Finding (safety):** `brain/plan.py mark_irreversible` marks a send only after a *messaging* input (regex: message, chat, compose, …). The "Post" click is not marked irreversible, so the executor would publish without preflight approval. Pinned as `xfail(strict=True)`; it turns red once T0008 fixes it, then remove the marker.

## Needs from others
- [ ] T0010 @NoFunCode: FYI, T0018 added hook lines in `demo/site.py` (marked `# T0018`: import, nav link, `/feed`, `/api/posts`, `/api/post`, feed reset in `/__reset`). Committed with `SKIP=ruff-format` so your file is not reformatted. Object if you want it differently.
- [ ] 🔒 T0008 @NoFunCode: `mark_irreversible` must also mark a submit/click after a paste or input into a *post* field (testid `post-input` / label "Post text", or any write of a record value into a browser textfield followed by submit). Check: `tests/test_flow_b_posts.py::test_publish_is_irreversible` passes (then drop the xfail).
- [ ] T0010 @NoFunCode: executor for a non-message send: verify the post in `/api/posts` or `[data-testid=post-item]` (today: `msg-sent` / `/api/send` only), write Status "Posted" (today hard-coded "Sent"), and approve pasted (not generated) text in the preflight (today `plan.drafts` only from GENERATE). Without this, the live run hands every post back.
- [ ] T0005 @NoFunCode: live script / `demo.reset` may call `uv run python -m demo.feed` and open `demo/posts.xlsx` for Flow B.

## For others
- Data: `uv run python -m demo.feed` rewrites `demo/posts.xlsx` (2 rows "Posted", 3 open). `feed.build_sheet(clean=True)` for none done.
- Stable testids: `nav-feed`, `post-button`, `post-dialog`, `post-input`, `publish-button`, `post-item`, `feed`.
- API: `GET /api/posts` → `{"posts": [{"id", "text", "ts"}]}`; `POST /api/post {"text"}` → `{"ok", "post"}` (400 on empty text).
- Fixture: `tests/fixtures/two-posts.jsonl` (+ `.snapshot.json`), same shape as `brain/tests/fixtures/two-leads.jsonl`.

## Log
- 09:40 created by @Duysburg's agent; mock feed, ideas sheet, fixture and test built (5 passed, 1 xfail = the irreversible finding); checked in the browser (post appears in the feed)
