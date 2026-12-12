# ruff: noqa: E501
"""The CUA lane against the brain's run contract: scripted model, fake screen and sheet, real LangGraph + SQLite."""

import asyncio
import json
import types

import pytest

import executor.cua_agent as graph_mod
from brain.schema import RunPlan, Sop, SopNode, Subgoal
from executor.api import RunHooks
from executor.cua_lane import HAND_BACK_TEXT, CuaRun, run_plan_text, sheet_title
from sensor.schema import SourceRecord


def fn_call(i, name, args):
    item = {"type": "function_call", "call_id": f"c{i}", "name": name, "arguments": json.dumps(args)}
    return types.SimpleNamespace(type="function_call", call_id=item["call_id"], name=name, arguments=item["arguments"],
                                 model_dump=lambda **_: item)


class Model:
    def __init__(self, script):
        self.script, self.i, self.inputs, self.responses = script, 0, [], self

    def create(self, **kw):
        self.inputs.append(kw)
        name, args = self.script[self.i]
        self.i += 1
        return types.SimpleNamespace(output=[fn_call(self.i, name, args)], output_text="")


class Screen:
    def __init__(self):
        self.acts = []

    def act(self, name, a):
        self.acts.append((name, a))
        return {"ok": True}

    def look(self, which="all"):
        return [(which, b"png")]


class Book:
    def __init__(self, status):
        self.status = status

    async def read_cell(self, rid, header, row_hint=None):
        return self.status.get(rid, "")


def plan():
    sop = Sop(id="sop-test", version=1, name="Message leads", when_to_use="", not_for="", trigger_apps=[],
              trigger_prefix=[], required_columns=["Name"], params=[], message_template="Hi {Name.first}",
              subgoals=[Subgoal(name="send", nodes=[SopNode(id="n1", goal="Send the message", type="EXECUTE")])])
    recs = [SourceRecord(id=f"L00{i}", row=i + 1, fields={"ID": f"L00{i}", "Name": n, "Status": ""}, status=None)
            for i, n in [(1, "Anna Keller"), (2, "Jan Weber"), (3, "Lena Fischer")]]
    return RunPlan(run_id="r-test", origin="recall", sop=sop, records=recs, drafts={"L001": "Hi Anna", "L002": "Hi Jan"},
                   source_id="excel:leads.xlsx!Leads")


def make(tmp_path, monkeypatch, script, status):
    model = Model(script)
    monkeypatch.setattr(graph_mod, "openai_client", lambda: model)
    monkeypatch.setattr(graph_mod.time, "sleep", lambda s: None)
    seen = {"progress": [], "questions": []}

    async def on_progress(p):
        seen["progress"].append(p)

    async def on_question(q):
        seen["questions"].append(q)

    run = CuaRun(plan(), RunHooks(on_progress=on_progress, on_question=on_question), screen=Screen(),
                 db=tmp_path / "cp.sqlite", book=Book(status), max_steps=40)
    return run, model, seen


def test_helpers():
    assert sheet_title("excel:leads.xlsx!Leads") == "leads"
    text = run_plan_text([(plan().records[0], "Hi Anna")])
    row = next(line for line in text.splitlines() if line.startswith("- L001"))
    assert "Anna Keller" in row and row.endswith('-> send: "Hi Anna"') and "Status" not in row


@pytest.mark.parametrize("pick, expect", [("o2", "Jan Weber · Brightwave"), ("skip", HAND_BACK_TEXT), ("the Munich one", "the Munich one")])
def test_questions_at_the_end_then_report(tmp_path, monkeypatch, pick, expect):
    script = [
        ("click", {"app": "browser", "x": 1, "y": 2, "row": "L001"}),
        ("ask_human", {"row": "L002 Jan Weber", "question": "Which Jan Weber?", "options": ["Jan Weber · Kestrel", "Jan Weber · Brightwave"]}),
        ("finish", {"summary": "first pass"}),
        ("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "sent"}, {"row_id": "L002", "outcome": "handed_back"}]}),
    ]
    run, model, seen = make(tmp_path, monkeypatch, script, {"L001": "Sent"})

    async def go():
        task = asyncio.create_task(run.execute())
        while not seen["questions"]:
            await asyncio.sleep(0.01)
        q = seen["questions"][0]
        assert q.node_id == "cua" and q.record_id == "L002" and q.text.startswith("Question 1 of 1 · L002")
        assert [o["title"] for o in q.options] == ["Jan Weber · Kestrel", "Jan Weber · Brightwave"]
        assert model.i == 3  # asked only after the agent finished everything else
        run.answer(q.id, pick)
        return await task

    report = asyncio.run(go())
    given = next(h for h in model.inputs[-1]["input"] if h.get("type") == "function_call_output" and h["call_id"] == "c3")
    assert expect in given["output"]
    assert report.verified_ids == ["L001"] and report.handed_back_ids == ["L002", "L003"]  # L003 had no approved draft
    assert report.questions_asked == 1 and report.summary == "done"
    assert seen["progress"][0].record_id == "L001" and any(p.verified and p.record_id == "L001" for p in seen["progress"])
    assert "L003" not in model.inputs[0]["instructions"].split("RUN PLAN")[1]


def test_sent_claim_without_sheet_status_is_not_verified(tmp_path, monkeypatch):
    script = [("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "sent"}, {"row_id": "L002", "outcome": "sent"}]})]
    run, _, _ = make(tmp_path, monkeypatch, script, {"L001": "Sent", "L002": ""})
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L001"] and report.unknown_ids == ["L002"]


def test_cancel_at_a_question_hands_everything_back(tmp_path, monkeypatch):
    script = [("ask_human", {"row": "L001", "question": "Which?", "options": ["a", "b"]}), ("finish", {"summary": "x"})]
    run, model, seen = make(tmp_path, monkeypatch, script, {})

    async def go():
        task = asyncio.create_task(run.execute())
        while not seen["questions"]:
            await asyncio.sleep(0.01)
        run.cancel()
        return await task

    report = asyncio.run(go())
    assert report.verified_ids == [] and set(report.handed_back_ids) == {"L001", "L002", "L003"} and model.i == 2


def test_pause_stops_at_a_checkpoint_and_resume_continues(tmp_path, monkeypatch):
    script = [("click", {"app": "browser", "x": 1, "y": 1, "row": "L001"}), ("click", {"app": "browser", "x": 2, "y": 2}),
              ("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "sent"}]})]
    run, model, seen = make(tmp_path, monkeypatch, script, {"L001": "Sent"})
    orig = run._progress

    def pause_after_first(label, row, verified=False, **kw):
        orig(label, row, verified, **kw)
        if len(seen["progress"]) == 1:
            run.pause()

    run._progress = pause_after_first

    async def go():
        task = asyncio.create_task(run.execute())
        await asyncio.sleep(0.3)
        assert model.i == 1 and not task.done()  # held at the checkpoint, no further model call
        run.resume()
        return await task

    report = asyncio.run(go())
    assert report.verified_ids == ["L001"] and model.i == 3
    assert [a[0] for a in run._screen.acts] == ["click", "click"]  # resume did not redo the first click


def test_default_run_factory_picks_the_cua_lane(monkeypatch):
    from brain import server

    monkeypatch.delenv("PET_FAKE_EXECUTOR", raising=False)
    monkeypatch.delenv("PET_LANE", raising=False)
    assert server.default_run_factory() is CuaRun
    monkeypatch.setenv("PET_LANE", "classic")
    assert server.default_run_factory().__name__ == "Run"


@pytest.mark.parametrize("ending", ["reply", "stop"])
def test_brain_routes_cua_questions_through_the_island(tmp_path, monkeypatch, ending):
    """The real Brain with CuaRun as its run factory: cua:ask out, cua:reply / cua:stop back, then run:done."""
    from brain.server import Brain
    from brain.skills import SkillStore
    from brain.tests.helpers import load
    from brain.tests.test_ws_review_fixes import names, start_run
    from sensor.schema import Scope

    _obs, snap = load("two-leads")
    rid = snap.records[0].id
    script = [("ask_human", {"row": rid, "question": "Which profile?", "options": ["Kestrel", "Brightwave"]}),
              ("finish", {"summary": "first pass"}),
              ("finish", {"summary": "done", "rows": [{"row_id": rid, "outcome": "sent"}]})]
    model = Model(script)
    monkeypatch.setattr(graph_mod, "openai_client", lambda: model)
    runs = []

    def factory(plan, hooks):
        runs.append(CuaRun(plan, hooks, screen=Screen(), db=tmp_path / "cp.sqlite", book=Book({rid: "Sent"}), max_steps=20))
        return runs[-1]

    b = Brain(store=SkillStore(tmp_path), scope=Scope(workbook="leads.xlsx"), sensor_factory=lambda *a: None,
              snapshot_fn=lambda _s: snap, run_factory=factory, clock=lambda: 0, screen=(1000.0, 500.0))
    sent = []

    async def send(msg):
        sent.append(msg)

    b.send = send

    async def go():
        await start_run(b, snap, {rid: f"Hi {names(snap)[rid].split()[0]}, quick hello."})
        for _ in range(300):
            await asyncio.sleep(0.01)
            if any(m["type"] == "cua:ask" for m in sent):
                break
        ask = next(m for m in sent if m["type"] == "cua:ask")
        assert ask["runId"] == "run-t" and ask["options"] == ["Kestrel", "Brightwave"] and "Which profile?" in ask["prompt"]
        assert not any(m["type"] == "run:question" for m in sent)
        if ending == "reply":
            await b._cua_reply({"runId": "run-t", "askId": ask["askId"], "answer": "Brightwave"})
        else:
            await b._cancel({"runId": "run-t"})
        for _ in range(300):
            await asyncio.sleep(0.01)
            if any(m["type"] == "run:done" for m in sent):
                break
        return next(m for m in sent if m["type"] == "run:done")

    done = asyncio.run(go())
    if ending == "reply":
        given = next(h for h in model.inputs[-1]["input"] if h.get("type") == "function_call_output" and h["call_id"] == "c2")
        assert "Brightwave" in given["output"] and done["verified"] == 1
    else:
        assert done["verified"] == 0 and model.i == 2


def test_unverified_send_is_unknown_not_handed_back(tmp_path, monkeypatch):
    script = [("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "unverified"}, {"row_id": "L002", "outcome": "handed_back"}]})]
    run, _, _ = make(tmp_path, monkeypatch, script, {})
    report = asyncio.run(run.execute())
    assert report.unknown_ids == ["L001"] and report.handed_back_ids == ["L002", "L003"]


def test_screen_creates_its_screenshot_folder(tmp_path):
    from executor.cua_agent import Screen
    run_dir = tmp_path / "runs" / "r1"
    Screen(run_dir, "r1", False, {"sheet": "leads", "browser": "network.demo"})
    assert run_dir.is_dir()


def test_a_click_maps_to_screen_points_for_the_marble(tmp_path):
    # Browser window at (100, 50), 800 pt wide; its screenshot is 1600 px (retina), shrunk 1.6x for the model.
    s = graph_mod.Screen(tmp_path, "s", False, {})
    s.bounds["browser"], s.px_w["browser"], s.scale["browser"] = (100.0, 50.0, 800.0, 600.0), 1600, 1.6
    assert s.point_for("click", {"app": "browser", "x": 500, "y": 250}) == pytest.approx((500.0, 250.0))
    assert s.point_for("type_text", {"app": "browser", "text": "hi"}) is None
    assert s.point_for("click", {"app": "sheet", "x": 1, "y": 1}) is None  # bounds unknown: no point, no guess
    assert graph_mod.window_bounds({"bounds": {"x": 1, "y": 2, "width": 3, "height": 4}}) == (1, 2, 3, 4)
    assert graph_mod.window_bounds({"title": "leads"}) is None
