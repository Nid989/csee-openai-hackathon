"""T0021: notch home. Stats, allowlist, saved routines and the debug recorder."""

import asyncio
import json

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from brain.home import Allowlist, Recorder, Stats, routines
from brain.server import Brain
from brain.skills import SkillStore
from brain.tests.helpers import load
from sensor.frames import learning_paused
from sensor.schema import Observation, Scope

DEFAULT = Scope(workbook="leads.xlsx", origins=["http://127.0.0.1:8790"])
WBS = ["leads.xlsx", "notes:Post ideas"]


def test_stats_accumulate_across_instances(tmp_path):
    Stats(tmp_path).record_run(8, 66)  # 8 rows, 60 s saved each
    d = Stats(tmp_path).record_run(2, None)  # no pace: 60 s by hand -> 54 s each
    assert d["runs"] == 2 and d["rowsDone"] == 10
    assert d["secondsSaved"] == 8 * 60 + 2 * 54
    assert Stats(tmp_path).get() == d


def test_allowlist_defaults_and_round_trip(tmp_path):
    a = Allowlist(tmp_path, DEFAULT, WBS)
    assert a.get()["origins"] == ["http://127.0.0.1:8790"]
    assert a.scope() == Scope(workbook="leads.xlsx", origins=["http://127.0.0.1:8790"])
    saved = a.set({"apps": {"chrome": True, "excel": False, "notes": True},
                   "origins": ["https://Example.com/path", "http://127.0.0.1:8790"],
                   "workbooks": WBS})
    assert saved["origins"] == ["https://example.com", "http://127.0.0.1:8790"]
    b = Allowlist(tmp_path, DEFAULT, WBS)  # a new launch reads the file, not the env
    assert b.get() == saved
    assert b.workbooks() == ["notes:Post ideas"]  # Excel off
    assert b.scope().workbook == "notes:Post ideas"


def test_allowlist_rejects_bad_entries(tmp_path):
    a = Allowlist(tmp_path, DEFAULT, WBS)
    for bad in [{"origins": ["example.com"]}, {"origins": ["javascript:alert(1)"]},
                {"workbooks": ["../etc/passwd"]}, {"origins": [f"http://h{i}" for i in range(11)]}]:
        with pytest.raises(ValueError):
            a.set(bad)
    assert not a.path.exists()


def test_chrome_off_empties_origins_and_pauses(tmp_path):
    a = Allowlist(tmp_path, DEFAULT, WBS)
    a.set({"apps": {"chrome": False, "excel": True, "notes": True},
           "origins": ["http://127.0.0.1:8790"], "workbooks": WBS})
    assert a.scope().origins == []
    chrome = ("com.google.Chrome", "Google Chrome")
    assert learning_paused(chrome, a.bundle_ids()) is True
    assert learning_paused(("com.apple.Notes", "Notes"), a.bundle_ids()) is False
    assert learning_paused(chrome) is False  # default set unchanged


def test_routines_list_saved_skills(tmp_path):
    from brain.tests.test_ws import round_trip  # saves one skill into tmp_path

    asyncio.run(round_trip(tmp_path))
    out = routines(SkillStore(tmp_path))
    assert len(out) == 1
    r = out[0]
    assert r["name"] and r["steps"] > 0 and r["version"] >= 1 and r["savedAt"] > 0


def test_recorder_writes_replayable_jsonl(tmp_path):
    obs, snap = load("two-leads")
    rec = Recorder(tmp_path / "rec")
    path = rec.start()
    rec.snapshot(snap)
    for o in obs[:5]:
        rec.add(o)
    assert rec.state()["on"] and rec.state()["count"] == 5
    assert rec.stop() == path
    rec.add(obs[5])  # stopped: nothing more written
    lines = [Observation.model_validate_json(x) for x in path.read_text().splitlines()]
    assert lines == obs[:5]
    assert path.with_suffix(".snapshot.json").exists()
    assert str(path).replace(".jsonl", ".snapshot.json") == str(path.with_suffix(".snapshot.json"))
    assert rec.state()["on"] is False and rec.state()["path"]


async def _ws_home(tmp_path, monkeypatch):
    monkeypatch.setenv("PET_RECORDINGS_DIR", str(tmp_path / "rec"))
    _obs, snap = load("two-leads")
    brain = Brain(store=SkillStore(tmp_path), scope=Scope(workbook="leads.xlsx"),
                  sensor_factory=lambda *a: None, snapshot_fn=lambda _s: snap,
                  run_factory=lambda *a: None, screen=(1000.0, 500.0))

    async def recv(ws, kind):
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if msg["type"] == kind:
                return msg

    async with serve(brain.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        async with connect(f"ws://127.0.0.1:{port}/pet") as ws:
            home = await recv(ws, "home:state")
            assert home["routines"] == [] and home["stats"]["runs"] == 0
            assert home["recording"] == {"on": False, "count": 0}

            allow = {**home["allowlist"], "apps": {"chrome": False, "excel": True, "notes": True}}
            await ws.send(json.dumps({"type": "allowlist:set", "allowlist": allow}))
            home = await recv(ws, "home:state")
            assert home["allowlist"]["apps"]["chrome"] is False
            assert brain.scope.origins == []

            await ws.send(json.dumps({"type": "allowlist:set", "allowlist": {"origins": ["nope"]}}))
            home = await recv(ws, "home:state")  # refused: the stored one comes back
            assert home["allowlist"]["apps"]["chrome"] is False

            await ws.send(json.dumps({"type": "record:toggle", "recording": True}))
            home = await recv(ws, "home:state")
            assert home["recording"]["on"] is True and brain.watching
            for o in _obs[:3]:
                brain.ingest(o)
            await ws.send(json.dumps({"type": "record:toggle", "recording": False}))
            home = await recv(ws, "home:state")
            assert home["recording"]["on"] is False and home["recording"]["count"] == 3
        await brain.stop_watching()
    files = list((tmp_path / "rec").glob("*.jsonl"))
    assert len(files) == 1 and len(files[0].read_text().splitlines()) == 3


def test_ws_home_allowlist_and_recording(tmp_path, monkeypatch):
    asyncio.run(_ws_home(tmp_path, monkeypatch))
