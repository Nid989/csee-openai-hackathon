"""WebSocket round trip with a fake executor (brain.sim.SimRun):
offer -> preflight -> approve -> progress -> question -> answer(remember) -> rule -> done
-> save."""

import asyncio
import json

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus

from brain.server import Brain, make_process_request
from brain.sim import SimRun
from brain.skills import SkillStore
from brain.tests.helpers import load, names
from sensor.schema import Scope


async def recv_until(ws, kind, seen, timeout=10.0):
    while True:
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout))
        seen.append(msg)
        if msg["type"] == kind:
            return msg


def make_brain(tmp_path, clock):
    obs, snap = load("two-leads")
    brain = Brain(
        store=SkillStore(tmp_path),
        scope=Scope(workbook="leads.xlsx"),
        sensor_factory=lambda *a: None,
        snapshot_fn=lambda _s: snap,
        run_factory=lambda plan, hooks: SimRun(
            plan, hooks, step_s=0.01, park_wait_s=3, rule_wait_s=2
        ),
        clock=lambda: clock[0],
        screen=(1000.0, 500.0),
    )
    return brain, obs, snap


async def round_trip(tmp_path):
    clock = [0]
    brain, obs, snap = make_brain(tmp_path, clock)
    async with serve(
        brain.handler, "127.0.0.1", 0, process_request=make_process_request("t")
    ) as server:
        port = server.sockets[0].getsockname()[1]
        with pytest.raises(InvalidStatus):
            async with connect(f"ws://127.0.0.1:{port}/pet?token=wrong"):
                pass
        async with connect(f"ws://127.0.0.1:{port}/pet?token=t") as ws:
            seen = []
            assert (await recv_until(ws, "watch:state", seen))["watching"] is False
            await ws.send(json.dumps({"type": "watch:toggle", "watching": True}))
            assert (await recv_until(ws, "watch:state", seen))["watching"] is True
            for o in obs:
                brain.ingest(o)
            clock[0] = max(o.ts for o in obs) + 2_500

            offer = await recv_until(ws, "pet:suggest", seen)
            assert offer["origin"] == "discovery" and offer["eligibleCount"] == 8
            await ws.send(json.dumps({"type": "pet:shown", "suggestionId": offer["suggestionId"]}))
            await ws.send(
                json.dumps(
                    {
                        "type": "pet:choice",
                        "suggestionId": offer["suggestionId"],
                        "traceId": offer["traceId"],
                        "choice": "accept",
                    }
                )
            )

            pf = await recv_until(ws, "run:preflight", seen)
            assert len(pf["drafts"]) == 8
            assert pf["flagged"] == [{"rowId": "L09", "issue": "Row 10 has no company"}]
            drafts = [
                d | {"text": d["text"] + " :)"} if d["rowId"] == "L03" else d for d in pf["drafts"]
            ]
            await ws.send(
                json.dumps(
                    {
                        "type": "run:approve",
                        "runId": pf["runId"],
                        "draftVersion": pf["draftVersion"],
                        "drafts": drafts,
                        "skippedIds": [],
                    }
                )
            )

            q = await recv_until(ws, "run:question", seen)
            assert q["rowId"] == "L04" and q["prompt"] == "Which Jan Weber?"
            assert q["options"][0]["evidence"] == ["name matches", "company matches"]
            assert (await recv_until(ws, "run:progress", seen))[
                "parked"
            ] == 1  # the run keeps going
            await ws.send(
                json.dumps(
                    {
                        "type": "run:answer",
                        "runId": pf["runId"],
                        "questionId": q["questionId"],
                        "pick": q["options"][0]["id"],
                        "scope": "remember",
                    }
                )
            )
            rule = await recv_until(ws, "skill:rule-proposed", seen)
            assert "company" in rule["text"]
            await ws.send(
                json.dumps(
                    {
                        "type": "skill:rule-decision",
                        "runId": pf["runId"],
                        "ruleId": rule["ruleId"],
                        "decision": "save",
                    }
                )
            )

            done = await recv_until(ws, "run:done", seen)
            assert done == {
                "type": "run:done",
                "runId": pf["runId"],
                "verified": 8,
                "failed": 0,
                "skipped": 0,
                "handedBack": 0,
                "canSave": True,
            }
            progress = [m for m in seen if m["type"] == "run:progress"]
            assert progress[-1]["done"] == 8 and progress[-1]["total"] == 8
            # the planned steps come once, with the first frame; every frame names its step
            steps = progress[0]["steps"]
            assert steps and all(s["label"] and s["app"] in ("sheet", "browser") for s in steps)
            assert not any("steps" in m for m in progress[1:])
            assert all(m["stepId"] for m in progress)
            assert any(
                m.get("note") == "used your rule" and "Lena Fischer" in m["label"] for m in progress
            )
            assert all(
                0 <= m["target"]["fx"] <= 1 and 0 <= m["target"]["fy"] <= 1 for m in progress
            )

            await ws.send(
                json.dumps({"type": "skills:decision", "runId": pf["runId"], "decision": "save"})
            )
            assert (await recv_until(ws, "watch:state", seen))["watching"] is True

    skills = SkillStore(tmp_path).load_all()
    assert len(skills) == 1
    sop = skills[0]
    decide = next(n for sg in sop.subgoals for n in sg.nodes if n.type == "DECIDE")
    assert [r.field for r in decide.learned_rules] == ["company"] and sop.version == 2
    for f in ("sop.json", "SKILL.md", "history.jsonl"):
        text = (tmp_path / sop.id / f).read_text()
        assert not any(n in text for n in names(snap)), f


def test_ws_round_trip(tmp_path):
    asyncio.run(round_trip(tmp_path))


async def not_now(tmp_path):
    clock = [0]
    brain, obs, _ = make_brain(tmp_path, clock)
    async with serve(
        brain.handler, "127.0.0.1", 0, process_request=make_process_request(None)
    ) as server:
        port = server.sockets[0].getsockname()[1]
        async with connect(f"ws://127.0.0.1:{port}/pet") as ws:
            seen = []
            await ws.send(json.dumps({"type": "watch:toggle", "watching": True}))
            while not (await recv_until(ws, "watch:state", seen))["watching"]:
                pass
            for o in obs:
                brain.ingest(o)
            clock[0] = max(o.ts for o in obs) + 2_500
            offer = await recv_until(ws, "pet:suggest", seen)
            await ws.send(
                json.dumps(
                    {
                        "type": "pet:choice",
                        "suggestionId": offer["suggestionId"],
                        "choice": "not_now",
                        "muteMinutes": 2,
                    }
                )
            )
            muted = await recv_until(ws, "pet:muted", seen)
            assert muted["untilMs"] == clock[0] + 2 * 60_000
            await asyncio.sleep(0.6)  # a few ticks: muted, no second offer
            assert not any(m["type"] == "pet:suggest" for m in seen[seen.index(muted) :])
            await ws.send(json.dumps({"type": "watch:toggle", "watching": False}))
            assert (await recv_until(ws, "watch:state", seen))["watching"] is False


def test_ws_not_now_mutes(tmp_path):
    asyncio.run(not_now(tmp_path))
