# ruff: noqa: E501
"""The CUA lane against the brain's run contract: scripted model, fake screen and sheet, real LangGraph + SQLite."""

import asyncio
import json
import types

import pytest

import executor.cua_agent as graph_mod
from brain.schema import RunPlan, Sop, SopNode, Subgoal
from executor.api import RunHooks
from executor.cua_lane import ARRIVED, HAND_BACK_TEXT, SEND_IT, CuaRun, run_plan_text, sheet_title
from executor.ledger import Ledger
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
                 db=tmp_path / "cp.sqlite", book=Book(status), max_steps=40, ledger=Ledger(tmp_path / "ledger.json"))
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
        runs.append(CuaRun(plan, hooks, screen=Screen(), db=tmp_path / "cp.sqlite", book=Book({rid: "Sent"}), max_steps=20,
                           ledger=Ledger(tmp_path / "ledger.json")))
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


def test_progress_names_the_step_and_shows_the_typed_message(tmp_path, monkeypatch):
    script = [("type_text", {"app": "browser", "text": "Anna Keller", "row": "L001", "step": "search"}),
              ("type_text", {"app": "browser", "text": "Hi Anna", "row": "L001", "step": "write"}),
              ("click", {"app": "browser", "x": 1, "y": 1, "row": "L001", "step": "send"}),
              ("type_text", {"app": "sheet", "text": "Sent", "row": "L001", "step": "mark"}),
              ("type_text", {"app": "browser", "text": "Jan Weber", "row": "L002", "step": "search"}),
              ("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "sent"}]})]
    run, _, seen = make(tmp_path, monkeypatch, script, {"L001": "Sent"})
    asyncio.run(run.execute())
    got = [(p.record_id, p.node_id, p.message) for p in seen["progress"] if not p.verified]
    assert got == [("L001", "search", None), ("L001", "write", "Hi Anna"), ("L001", "send", "Hi Anna"),
                   ("L001", "mark", "Hi Anna"), ("L002", "search", None)]


def test_only_the_demo_chrome_is_used(tmp_path, monkeypatch):
    """A demo tab open in the human's own Chrome must not stop the run or be picked."""
    rows = {"Google Chrome": [{"pid": 250, "window_id": 1, "layer": 0, "title": "Search · network.demo"},
                              {"pid": 99, "window_id": 2, "layer": 0, "title": "Search · network.demo"}],
            "Microsoft Excel": [{"pid": 7, "window_id": 3, "layer": 0, "title": "leads"}]}
    monkeypatch.setattr(graph_mod, "cua", lambda tool, a: {"windows": rows.get(a.get("app"), [])})
    monkeypatch.setattr(graph_mod, "demo_chrome_pid", lambda: 99)
    monkeypatch.setattr(graph_mod, "ensure_driver", lambda: None)
    s = graph_mod.Screen(tmp_path, "r", False, {"sheet": "leads", "browser": "network.demo"})
    s.find_windows()
    assert s.windows["browser"] == {"pid": 99, "window_id": 2}


class QuitsThenWorks(Model):
    """Answers with plain text (no tool call) for script entries that are strings."""

    def create(self, **kw):
        if isinstance(self.script[self.i], str):
            self.inputs.append({**kw, "input": list(kw["input"])})
            text = self.script[self.i]
            self.i += 1
            item = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}
            return types.SimpleNamespace(output=[types.SimpleNamespace(type="message", model_dump=lambda **_: item)], output_text=text)
        return super().create(**kw)


def test_an_early_stop_is_sent_back_to_work(tmp_path, monkeypatch):
    run, _, _ = make(tmp_path, monkeypatch, [], {"L001": "Sent", "L002": "Sent"})
    model = QuitsThenWorks(["I did not complete the outreach.", ("click", {"app": "browser", "x": 1, "y": 1, "row": "L002", "step": "search"}),
                            ("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "sent"}, {"row_id": "L002", "outcome": "sent"}]})])
    monkeypatch.setattr(graph_mod, "openai_client", lambda: model)
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L001", "L002"] and model.i == 3
    assert any(h.get("role") == "user" and graph_mod.NUDGE in str(h["content"]) for h in model.inputs[1]["input"])


def test_a_model_that_keeps_stopping_ends_the_run(tmp_path, monkeypatch):
    run, _, _ = make(tmp_path, monkeypatch, [], {})
    model = QuitsThenWorks(["no"] * 10)
    monkeypatch.setattr(graph_mod, "openai_client", lambda: model)
    report = asyncio.run(run.execute())
    assert model.i == graph_mod.MAX_NUDGES and report.verified_ids == []


def test_a_stopped_driver_is_started_before_the_run(monkeypatch):
    up, started = [False, False, True], []
    monkeypatch.setattr(graph_mod, "driver_running", lambda: up.pop(0))
    monkeypatch.setattr(graph_mod.subprocess, "run", lambda cmd, **_: started.append(cmd))
    monkeypatch.setattr(graph_mod.time, "sleep", lambda s: None)
    graph_mod.ensure_driver()
    assert len(started) == 1 and started[0][:4] == ["open", "-g", "-a", "CuaDriver"] and up == []


SOURCE = "excel:leads.xlsx!Leads"
DONE = ("finish", {"summary": "done", "rows": [{"row_id": "L001", "outcome": "sent"}, {"row_id": "L002", "outcome": "sent"}]})


@pytest.mark.parametrize("action", [
    ("type_text", {"app": "browser", "text": "Hi Anna", "row": "L001", "step": "search"}),  # wrong step named
    ("click", {"app": "browser", "x": 1, "y": 1, "row": "L001", "step": "send"}),
])
def test_a_crash_while_sending_leaves_the_row_pending(tmp_path, monkeypatch, action):
    run, _, _ = make(tmp_path, monkeypatch, [action], {})

    def crash(name, a):
        raise RuntimeError("laptop died")

    run._screen.act = crash
    with pytest.raises(RuntimeError):
        asyncio.run(run.execute())
    led = Ledger(tmp_path / "ledger.json")  # from disk, as after a restart
    assert led.earlier(SOURCE, "L001", "r-next")["state"] == "pending"
    assert led.earlier(SOURCE, "L002", "r-next") is None


def test_searching_a_person_is_not_a_send(tmp_path, monkeypatch):
    script = [("type_text", {"app": "browser", "text": "Anna Keller", "row": "L001", "step": "search"}),
              ("finish", {"summary": "x", "rows": [{"row_id": "L001", "outcome": "handed_back"}]})]
    run, _, _ = make(tmp_path, monkeypatch, script, {})
    asyncio.run(run.execute())
    assert run.ledger.earlier(SOURCE, "L001") is None


def test_a_row_sent_by_an_earlier_run_never_reaches_the_agent(tmp_path, monkeypatch):
    run, model, seen = make(tmp_path, monkeypatch, [DONE], {"L002": "Sent"})
    run.ledger.mark("r-old", "L001", "verified", source=SOURCE, record="L001")
    report = asyncio.run(run.execute())
    assert report.skipped_ids == ["L001"] and report.verified_ids == ["L002"] and seen["questions"] == []
    assert "L001" not in model.inputs[0]["instructions"].split("RUN PLAN")[1]
    assert run.ledger.get("r-test", "L002")["state"] == "verified"


@pytest.mark.parametrize("state", ["pending", "unknown"])
@pytest.mark.parametrize("pick", [ARRIVED, SEND_IT, "skip", "not sure", None])
def test_an_unconfirmed_earlier_send_is_asked_before_anything_is_sent(tmp_path, monkeypatch, state, pick):
    """SPEC A5: crash after Send, new run. Only a clear "send it" lets the agent have the row. None = the human stops."""
    run, model, seen = make(tmp_path, monkeypatch, [DONE], {"L001": "Sent", "L002": "Sent"})
    run.ledger.mark("r-old", "L001", state, source=SOURCE, record="L001")

    async def go():
        task = asyncio.create_task(run.execute())
        while not seen["questions"]:
            await asyncio.sleep(0.01)
        q = seen["questions"][0]
        assert model.i == 0 and q.record_id == "L001"
        if pick is None:
            run.cancel()
        else:
            run.answer(q.id, next((o["id"] for o in q.options if o["title"] == pick), pick))
        return await task

    report = asyncio.run(go())
    if pick is None:
        assert model.i == 0 and report.unknown_ids == ["L001"] and report.verified_ids == []
        return
    given = "L001" in model.inputs[0]["instructions"].split("RUN PLAN")[1]
    assert given == (pick == SEND_IT)
    where = {ARRIVED: report.skipped_ids, SEND_IT: report.verified_ids}.get(pick, report.unknown_ids)
    assert "L001" in where and "L002" in report.verified_ids


def test_when_every_row_was_sent_before_the_agent_does_not_start(tmp_path, monkeypatch):
    run, model, _ = make(tmp_path, monkeypatch, [], {})
    for rid in ("L001", "L002"):
        run.ledger.mark("r-old", rid, "verified", source=SOURCE, record=rid)
    report = asyncio.run(run.execute())
    assert model.i == 0 and report.skipped_ids == ["L001", "L002"]


def test_stopping_after_the_message_was_typed_reports_the_row_as_unconfirmed(tmp_path, monkeypatch):
    script = [("type_text", {"app": "browser", "text": "Hi Anna", "row": "L001", "step": "write"}), DONE]
    run, _, _ = make(tmp_path, monkeypatch, script, {})
    real = run._screen.act
    run._screen.act = lambda name, a: (real(name, a), run.cancel())[0]
    report = asyncio.run(run.execute())
    assert report.unknown_ids == ["L001"] and "L002" in report.handed_back_ids
