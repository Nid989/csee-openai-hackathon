# ruff: noqa: E501
"""Flow B (T0018): post content on the mock network site, from a sheet of post ideas.

    uv run python -m demo.feed            # writes demo/posts.xlsx (sheet "Ideas")

demo/site.py serves these (hook lines owned by T0018):
    GET  /feed        -> the feed: "Start a post", dialog, published posts
    GET  /api/posts   -> {"posts": [{"id", "text", "ts"}]}
    POST /api/post    -> {"text"}  (publish)
    POST /__reset     -> also clears the feed (?seed=1 pre-fills the 2 posts done by hand)
Stable data-testids: nav-feed, post-button, post-dialog, post-input, publish-button, post-item, feed.
State lives in memory only (one site process).
"""

from __future__ import annotations

import html
import threading
import time
from collections.abc import Callable
from pathlib import Path

from openpyxl import Workbook

DEMO_DIR = Path(__file__).parent
HEADERS = ["PostID", "Topic", "Text", "Status"]
IDEAS = [  # PostID, Topic, Text  (rows 1-2 are "already posted by hand")
    (
        "P001",
        "Hiring",
        "We are hiring a data engineer in Munich. Small team, real users, fast shipping. DM me if you know someone.",
    ),
    (
        "P002",
        "Event",
        "Thanks to everyone who came to our ops meetup on Thursday. Slides are up, next one in January.",
    ),
    (
        "P003",
        "Product",
        "New this week: routine detection now works on any allowlisted web app, not only email.",
    ),
    (
        "P004",
        "Tip",
        "Small tip: write the steps down the second time you do a task. The third time, automate it.",
    ),
    (
        "P005",
        "Team",
        "Proud of the team: 36 hours, one working prototype, zero all-nighters (almost).",
    ),
]
DONE_BY_HAND = 2

esc = html.escape
_lock = threading.Lock()
_posts: list[dict] = []


def build_sheet(clean: bool = False, out_dir: Path | None = None) -> Path:
    """Write posts.xlsx. Rows 1-2 are "Posted" unless clean."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Ideas"
    ws.append(HEADERS)
    for i, (pid, topic, text) in enumerate(IDEAS):
        ws.append([pid, topic, text, "Posted" if i < DONE_BY_HAND and not clean else ""])
    for col, w in zip("ABCD", (10, 14, 90, 10), strict=True):
        ws.column_dimensions[col].width = w
    path = (Path(out_dir) if out_dir else DEMO_DIR) / "posts.xlsx"
    wb.save(path)
    return path


def reset_feed(seed: bool = False) -> None:
    with _lock:
        _posts.clear()
        if seed:
            for _pid, _topic, text in IDEAS[:DONE_BY_HAND]:
                _posts.append(
                    {"id": f"post-{len(_posts)}", "text": text, "ts": int(time.time() * 1000)}
                )


def publish(text: str) -> dict | None:
    text = text.strip()
    if not text:
        return None
    with _lock:
        post = {"id": f"post-{len(_posts)}", "text": text, "ts": int(time.time() * 1000)}
        _posts.append(post)
    return post


def posts() -> list[dict]:
    with _lock:
        return list(_posts)


_SCRIPT = """<script>(function () {
  var dlg = document.querySelector('[data-testid="post-dialog"]');
  var input = dlg.querySelector('textarea'), btn = dlg.querySelector('[data-testid="publish-button"]');
  document.querySelector('[data-testid="post-button"]').addEventListener('click', function () { dlg.showModal(); input.focus(); });
  dlg.querySelector('[data-action="close-post"]').addEventListener('click', function (e) { e.preventDefault(); dlg.close(); });
  function sync() { btn.disabled = !input.value.trim(); }
  input.addEventListener('input', sync); sync();
  btn.addEventListener('click', function () {
    var text = input.value.trim(); if (!text) return;
    btn.disabled = true;
    fetch('/api/post', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text }) })
      .then(function (r) { return r.json(); })
      .then(function (j) { if (j.ok) { location.reload(); } else { btn.disabled = false; } });
  });
})();</script>"""


def render_feed(page: Callable[..., str]) -> str:
    """The /feed page, wrapped in demo/site.py's `page()` layout."""
    items = (
        "".join(
            f'<div class="card" data-testid="post-item" data-post="{esc(p["id"])}"><p>{esc(p["text"])}</p></div>'
            for p in reversed(posts())
        )
        or '<div class="card empty" data-testid="no-posts">No posts yet.</div>'
    )
    body = (
        '<div class="card"><button data-testid="post-button" aria-label="Start a post">Start a post</button></div>'
        f'<div class="feed" data-testid="feed" style="margin-top:16px">{items}</div>'
        '<dialog class="compose" data-testid="post-dialog"><div class="hd"><span>Create a post</span>'
        '<a href="#" data-action="close-post" aria-label="Close">✕</a></div>'
        '<div class="bd"><textarea data-testid="post-input" aria-label="Post text" placeholder="What do you want to share?"></textarea>'
        '<div class="row"><button data-testid="publish-button">Post</button></div></div></dialog>'
        f"{_SCRIPT}"
    )
    return page("Feed", body, "feed")


if __name__ == "__main__":
    print(f"wrote {build_sheet()}")
