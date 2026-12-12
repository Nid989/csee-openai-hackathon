"""Offline WebSocket tests for WP-4: review:list and review:decision."""

from __future__ import annotations

import asyncio
import json

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

import ai.llm as llm
from brain.gate import Watcher
from brain.server import Brain, make_process_request
from brain.skills import SkillStore
from brain.tests.helpers import load
from sensor.schema import Scope


async def _recv_until(ws, kind: str, seen: list[dict], timeout: float = 10.0) -> dict:
    while True:
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout))
        seen.append(msg)
        if msg["type"] == kind:
            return msg


def _make_brain(tmp_path, clock, snap):
    return Brain(
        store=SkillStore(tmp_path),
        scope=Scope(workbook="leads.xlsx"),
        sensor_factory=lambda *a: None,
        snapshot_fn=lambda _s: snap,
        run_factory=lambda *a: None,
        clock=lambda: clock[0],
        screen=(1000.0, 500.0),
    )


def test_ws_review_list_and_save_recalls_on_fresh_sheet(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAIN_LLM", "off")
    scores: list[tuple[str, object, str]] = []
    monkeypatch.setattr(llm, "current_trace_id", lambda: "trace-review-1")
    monkeypatch.setattr(llm, "score", lambda name, val, tid, **_kw: scores.append((name, val, tid)))

    obs, snap = load("two-leads")
    clock = [0]
    brain = _make_brain(tmp_path, clock, snap)

    async def scenario():
        async with serve(
            brain.handler, "127.0.0.1", 0, process_request=make_process_request(None)
        ) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}/pet") as ws:
                seen: list[dict] = []
                assert (await _recv_until(ws, "watch:state", seen))["watching"] is False
                await ws.send(json.dumps({"type": "watch:toggle", "watching": True}))
                assert (await _recv_until(ws, "watch:state", seen))["watching"] is True

                for o in obs:
                    brain.ingest(o)
                clock[0] = max(o.ts for o in obs) + 2_500

                # User saw live offer and answered "not_now"; after-review must still surface it.
                offer = await _recv_until(ws, "pet:suggest", seen)
                await ws.send(
                    json.dumps(
                        {
                            "type": "pet:choice",
                            "suggestionId": offer["suggestionId"],
                            "choice": "not_now",
                        }
                    )
                )
                await _recv_until(ws, "pet:muted", seen)

                await ws.send(json.dumps({"type": "watch:toggle", "watching": False}))
                assert (await _recv_until(ws, "watch:state", seen))["watching"] is False

                await ws.send(json.dumps({"type": "review:list"}))
                rev = await _recv_until(ws, "review:list", seen)
                assert len(rev["routines"]) == 1
                item = rev["routines"][0]
                assert set(item.keys()) == {
                    "id",
                    "name",
                    "summary",
                    "count",
                    "totalS",
                    "offeredLive",
                }
                assert item["count"] == 2
                assert item["totalS"] > 0
                assert item["offeredLive"] is True

                await ws.send(
                    json.dumps(
                        {
                            "type": "review:decision",
                            "routineId": item["id"],
                            "decision": "save",
                        }
                    )
                )
                saved_msg = await _recv_until(ws, "review:saved", seen)
                assert saved_msg["saved"] is True
                assert saved_msg["routineId"] == item["id"]

    asyncio.run(scenario())

    assert scores == [
        ("sop_accepted", True, "trace-review-1"),
        ("sop_edited", False, "trace-review-1"),
    ]
    store = SkillStore(tmp_path)
    skills = store.load_all()
    assert len(skills) == 1

    # Recall check on fresh-sheet-reordered
    obs_fresh, snap_fresh = load("fresh-sheet-reordered")
    watcher = Watcher(skills=store.load_all, suppressed=store.is_suppressed)
    watcher.snapshot = snap_fresh
    for o in obs_fresh:
        watcher.ingest(o)
    d = watcher.tick(max(o.ts for o in obs_fresh) + 2_500)
    assert d.action == "offer" and d.reason == "recall"
    assert d.candidate and d.candidate.matched_skill_id == skills[0].id


def test_ws_review_edit_and_dismiss_scores(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAIN_LLM", "off")
    scores: list[tuple[str, object, str]] = []
    monkeypatch.setattr(llm, "current_trace_id", lambda: "trace-review-2")
    monkeypatch.setattr(llm, "score", lambda name, val, tid, **_kw: scores.append((name, val, tid)))

    obs, snap = load("two-leads")
    clock = [0]
    brain = _make_brain(tmp_path, clock, snap)

    async def scenario():
        async with serve(
            brain.handler, "127.0.0.1", 0, process_request=make_process_request(None)
        ) as server:
            port = server.sockets[0].getsockname()[1]
            async with connect(f"ws://127.0.0.1:{port}/pet") as ws:
                seen: list[dict] = []
                await _recv_until(ws, "watch:state", seen)
                await ws.send(json.dumps({"type": "watch:toggle", "watching": True}))
                await _recv_until(ws, "watch:state", seen)
                for o in obs:
                    brain.ingest(o)

                # Dismiss first
                await ws.send(json.dumps({"type": "review:list"}))
                rev1 = await _recv_until(ws, "review:list", seen)
                rid = rev1["routines"][0]["id"]
                await ws.send(
                    json.dumps({"type": "review:decision", "routineId": rid, "decision": "dismiss"})
                )
                dismiss_msg = await _recv_until(ws, "review:saved", seen)
                assert dismiss_msg["saved"] is False
                assert dismiss_msg["decision"] == "dismiss"
                assert SkillStore(tmp_path).load_all() == []

                # Edit & save second
                await ws.send(json.dumps({"type": "review:list"}))
                rev2 = await _recv_until(ws, "review:list", seen)
                rid2 = rev2["routines"][0]["id"]
                await ws.send(
                    json.dumps(
                        {
                            "type": "review:decision",
                            "routineId": rid2,
                            "decision": "edit",
                            "name": "Custom Lead Greeting",
                            "messageTemplate": "Hello {Name.first}!",
                        }
                    )
                )
                edit_msg = await _recv_until(ws, "review:saved", seen)
                assert edit_msg["saved"] is True
                assert edit_msg["decision"] == "edit"

    asyncio.run(scenario())

    assert scores == [
        ("sop_accepted", False, "trace-review-2"),
        ("sop_edited", False, "trace-review-2"),
        ("sop_accepted", True, "trace-review-2"),
        ("sop_edited", True, "trace-review-2"),
    ]
    saved = SkillStore(tmp_path).load_all()
    assert len(saved) == 1
    assert saved[0].name == "Custom Lead Greeting"
    assert saved[0].message_template == "Hello {Name.first}!"
