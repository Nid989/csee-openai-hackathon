"""Rebuild tests/fixtures/two-posts.jsonl + .snapshot.json (T0018). Run from the repo root:

uv run python tests/fixtures/make_two_posts.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from demo.feed import IDEAS

HEADERS = ["Title", "Text", "Status"]
out = Path("tests/fixtures")
SRC = "notes:Post ideas"
XL = {"bundleId": "com.apple.Notes", "name": "Notes", "appClass": "spreadsheet"}
CH = {"bundleId": "com.google.Chrome", "name": "Google Chrome", "appClass": "browser"}
FEED = "http://127.0.0.1:8790/feed"
lines, ts, n = [], 1765700000000, 0


def ev(**k):
    global ts, n
    n += 1
    ts += 1500
    base = {"id": f"tp-{n}", "ts": ts, "sessionId": "s-fixture-posts", "actor": "human"}
    base.update(k)
    lines.append(base)


for i, (_pid, _topic, text) in enumerate(IDEAS[:2]):
    rid, row = f"P0{i + 1}", i + 2
    cell = {"role": "cell", "label": "Text", "hints": {"field": "Text"}, "via": "app"}
    ref = {"source_id": SRC, "record_id": rid, "field": "Text", "row": row}
    ev(
        kind="copy",
        app=XL,
        contextId=SRC,
        text=text,
        key="Cmd+C",
        clipHash=f"clip-{rid}",
        valueShape="text",
        recordRef=ref,
        target=cell,
    )
    ev(kind="focus", app=CH, contextId="tab-1", url=FEED)
    ev(
        kind="click",
        app=CH,
        contextId="tab-1",
        url=FEED,
        target={
            "role": "button",
            "label": "Start a post",
            "hints": {"testid": "post-button"},
            "via": "dom",
        },
    )
    ev(
        kind="click",
        app=CH,
        contextId="tab-1",
        url=FEED,
        target={
            "role": "textfield",
            "label": "Post text",
            "hints": {"testid": "post-input"},
            "via": "dom",
        },
    )
    ev(
        kind="paste",
        app=CH,
        contextId="tab-1",
        url=FEED,
        clipHash=f"clip-{rid}",
        valueShape="text",
        target={"role": "textfield", "label": "Post text", "via": "dom"},
    )
    ev(
        kind="submit",
        app=CH,
        contextId="tab-1",
        url=FEED,
        target={
            "role": "button",
            "label": "Post",
            "hints": {"testid": "publish-button"},
            "via": "dom",
        },
    )
    ev(
        kind="outcome",
        app=CH,
        contextId="tab-1",
        url=FEED,
        outcome={"state": "verified", "evidence": "post in feed"},
    )
    ts += 5000
    ev(kind="idle", app=CH, contextId="tab-1")
(out / "two-posts.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
recs = []
for i, (_pid, topic, text) in enumerate(IDEAS):
    st = "Posted" if i < 2 else ""
    recs.append(
        {
            "id": f"P0{i + 1}",
            "row": i + 2,
            "fields": {"Title": topic, "Text": text, "Status": st},
            "status": st or None,
        }
    )
(out / "two-posts.snapshot.json").write_text(
    json.dumps(
        {"sourceId": SRC, "revision": "rev-2", "columns": HEADERS, "records": recs}, indent=1
    )
    + "\n"
)
print(len(lines), "events")
