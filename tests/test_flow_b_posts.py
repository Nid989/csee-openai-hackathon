"""Flow B (T0018): post ideas from Apple Notes (fixture source "notes:Post ideas").
Second test case next to the lead outreach.

Covers the mock feed (demo/feed.py via demo/site.py), the ideas sheet, and Notice/Recall on the
`two-posts` fixture with the unchanged miner and plan builder.
"""

import json
import threading
import urllib.request
from pathlib import Path

import pytest
from openpyxl import load_workbook

from brain.mining import prefixspan, rank, sessionize
from brain.plan import build_plan
from demo import feed, site
from sensor.schema import Observation, SourceSnapshot

FIX = Path(__file__).parent / "fixtures"


def _load(name: str) -> tuple[list[Observation], SourceSnapshot]:
    obs = [
        Observation.model_validate_json(x)
        for x in (FIX / f"{name}.jsonl").read_text().splitlines()
        if x
    ]
    return obs, SourceSnapshot.model_validate_json((FIX / f"{name}.snapshot.json").read_text())


def _plan():
    obs, _snap = _load("two-posts")
    sessions = sessionize(obs)
    ranked = rank(prefixspan([s.tokens for s in sessions], min_support=2, min_len=3), sessions)
    return sessions, ranked, build_plan(ranked[0], sessions)


@pytest.fixture
def server():
    feed.reset_feed()
    srv = site.make_server(port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    feed.reset_feed()


def _req(url: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3) as r:
        return r.read().decode()


def test_feed_publish_is_verifiable_over_the_api(server):
    page = _req(f"{server}/feed")
    for testid in ("post-button", "post-dialog", "post-input", "publish-button", "nav-feed"):
        assert f'data-testid="{testid}"' in page
    assert json.loads(_req(f"{server}/api/posts")) == {"posts": []}

    out = json.loads(_req(f"{server}/api/post", {"text": "  Hello feed  "}))
    assert out["ok"] and out["post"]["text"] == "Hello feed"
    assert [p["text"] for p in json.loads(_req(f"{server}/api/posts"))["posts"]] == ["Hello feed"]
    assert 'data-testid="post-item"' in _req(f"{server}/feed")


def test_empty_post_is_rejected(server):
    with pytest.raises(urllib.error.HTTPError) as e:
        _req(f"{server}/api/post", {"text": "   "})
    assert e.value.code == 400


def test_seed_prefills_the_posts_done_by_hand():
    feed.reset_feed(seed=True)
    assert [p["text"] for p in feed.posts()] == [
        t for _id, _topic, t in feed.IDEAS[: feed.DONE_BY_HAND]
    ]
    feed.reset_feed()


def test_ideas_sheet(tmp_path):
    ws = load_workbook(feed.build_sheet(out_dir=tmp_path))["Ideas"]
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[0]) == feed.HEADERS
    assert [r[3] for r in rows[1:]] == ["Posted", "Posted", None, None, None]


def test_miner_finds_the_post_routine_with_text_as_parameter():
    sessions, ranked, plan = _plan()
    assert len(sessions) == 2 and len(ranked) == 1
    assert [p.name for p in plan.params] == ["Text"]
    testids = [s.target.testid for s in plan.steps if s.app == "browser"]
    assert {"post-button", "post-input", "publish-button"} <= set(testids)
    # Notes source: the human does not mark the note; the executor writes Posted (✅) after
    # the post is verified (executor/run.py _finish_status), so the plan has no Status step.
    assert not [s for s in plan.steps if s.target.field == "Status"]
    assert not any(t in plan.model_dump_json() for _i, _t, t in feed.IDEAS), "raw post text leaked"


def test_publish_is_irreversible():
    _s, _r, plan = _plan()
    publish = next(s for s in plan.steps if s.target.testid == "publish-button")
    assert publish.irreversible is True


def test_sop_and_preflight_approve_the_pasted_post_text(monkeypatch):
    from brain import writer

    monkeypatch.setenv("BRAIN_LLM", "off")
    _obs, snap = _load("two-posts")
    sessions, ranked, plan = _plan()
    sop = writer.template_sop(ranked[0], sessions, snap, plan)
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    publish = [n for n in nodes if n.risk == "irreversible"]
    assert [(n.target.hints or {}).get("testid") for n in publish] == ["publish-button"]

    open_rows = [r for r in snap.records if not r.status]
    pf = writer.plan(sop, open_rows, "run-test")
    assert pf.drafts == {r.id: r.fields["Text"] for r in open_rows}
    assert not [i for i in pf.issues if i["kind"] == "guard"]
