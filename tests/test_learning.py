"""Offline test for T0016 WP-3, brain side: learn:state and review thumbnails from frames."""

import asyncio

import sensor.observer
from brain import server
from brain.server import Brain
from brain.skills import SkillStore
from brain.tests.helpers import load
from sensor.frames import FrameBuffer, FrameRecorder
from sensor.schema import Scope


def test_learning_mode_sends_state_and_review_thumbnails(monkeypatch, tmp_path):
    monkeypatch.setenv("BRAIN_LLM", "off")
    monkeypatch.setattr(server, "thumbnail_url", lambda png: "data:image/jpeg;base64,eA==")
    monkeypatch.setattr(sensor.observer, "get_frontmost_app", lambda: ("com.apple.mail", "Mail"))
    obs, snap = load("two-leads")
    brain = Brain(
        store=SkillStore(tmp_path),
        scope=Scope(workbook="leads.xlsx"),
        sensor_factory=lambda *a: None,
        snapshot_fn=lambda _s: snap,
        run_factory=lambda *a: None,
        clock=lambda: 1000,
        screen=(1000.0, 500.0),
    )
    assert brain.frames is None  # tests and replays never grab the screen
    brain.frames = FrameRecorder(FrameBuffer(), grab=lambda _b: b"png", run=lambda f: f())
    brain.watching, brain._learn_since = True, 1000
    sent: list[dict] = []

    async def send(msg):
        sent.append(msg)

    brain.send = send

    async def scenario():
        emit = brain._sensor_emit(brain.ingest)
        for o in obs:
            emit(o)
        await brain._send_learn_state()
        await brain._send_learn_state()  # unchanged: not sent twice
        await brain._review_list({})

    asyncio.run(scenario())
    humans = sum(1 for o in obs if o.actor == "human")
    learn = [m for m in sent if m["type"] == "learn:state"]
    assert learn == [{"type": "learn:state", "since": 1000, "steps": humans, "paused": True}]
    routine = next(m for m in sent if m["type"] == "review:list")["routines"][0]
    assert 0 < len(routine["frames"]) <= server.REVIEW_THUMBS
    assert all(f.startswith("data:image/jpeg") for f in routine["frames"])
