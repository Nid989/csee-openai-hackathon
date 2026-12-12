# ruff: noqa: E501
"""Connection requests by the CUA agent: code decides what may happen, the site says what did. No model, no screen."""

import asyncio
import threading

import pytest

import executor.cua_agent as graph_mod
import executor.cua_connect as cc
from demo.hr import site
from tests.test_cua_lane import Model
from tests.test_forecast_live import FOUR, by_hand, contact_world

TEXT = "Hi Clara, met at the fair & liked it.\nLea"


@pytest.fixture
def origin():
    site.reset()
    server = site.make_server(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    site.reset()


@pytest.fixture
def screen(origin, monkeypatch, tmp_path):
    s = cc.ConnectScreen(tmp_path, "t", False, {}, origin=origin, book="applicants.xlsx",
                         people={"A01": {"name": "Clara Winter", "text": TEXT, "cells": {"F2": "Contacted", "G2": "now"}}})
    s.page = {"path": "/people/A01", "message": TEXT, "focus": "connect-message", "hit": False}
    s.cell = ("applicants.xlsx", "F2")
    monkeypatch.setattr(cc, "page_state", lambda *_: s.page)
    monkeypatch.setattr(cc, "active_cell", lambda: s.cell)
    return s


def typed(text, app="browser"):
    return "type_text", {"app": app, "text": text}


CLICK = ("click", {"app": "browser", "x": 1, "y": 1})


def test_only_the_approved_text_goes_into_the_box_of_that_person(screen):
    assert screen.refuse(*typed(TEXT)) == ""
    assert "approved text" in screen.refuse(*typed(TEXT + "!"))
    screen.page["path"] = "/people/A02"
    assert "not in the plan" in screen.refuse(*typed(TEXT))
    screen.page |= {"path": "/people", "focus": "people-search"}
    assert screen.refuse(*typed("Clara Winter")) == "" and screen.refuse(*typed("Jonas Adler"))
    screen.page["focus"] = ""
    assert screen.refuse(*typed("Clara Winter"))


def test_connect_needs_exactly_this_text_and_works_once(screen):
    assert screen.refuse(*CLICK) == ""  # somewhere else on the page
    screen.page["hit"] = True
    assert screen.refuse(*CLICK) == ""
    screen.page["message"] = ""
    assert "approved text" in screen.refuse(*CLICK)
    screen.page |= {"message": TEXT, "path": "/people/A02"}
    assert "not in the plan" in screen.refuse(*CLICK)
    screen.page["path"] = "/people/A01"
    site.act("A01", "send_connection", TEXT)
    assert "already" in screen.refuse(*CLICK)
    screen.page |= {"hit": False, "focus": "connect-button"}
    assert screen.refuse("press_key", {"app": "browser", "keys": "Return"})


def test_excel_is_written_only_in_the_planned_cells_after_the_request(screen):
    assert "no connection request yet" in screen.refuse(*typed("Contacted", "sheet"))
    site.act("A01", "send_connection", TEXT)
    assert screen.refuse(*typed("Contacted", "sheet")) == ""
    assert screen.refuse(*typed("Sent", "sheet"))
    screen.cell = ("applicants.xlsx", "F3")
    assert screen.refuse(*typed("Contacted", "sheet"))
    screen.cell = ("other.xlsx", "F2")
    assert screen.refuse(*typed("Contacted", "sheet"))
    assert screen.refuse("press_key", {"app": "sheet", "keys": "delete"})


def test_what_cannot_be_checked_is_not_done(screen, monkeypatch):
    monkeypatch.setattr(cc, "page_state", lambda *_: 1 / 0)
    monkeypatch.setattr(graph_mod, "cua", lambda *_: pytest.fail("acted"))
    assert "could not check" in screen.act(*CLICK)["error"]


class Hands:
    """Connects for real on the test site when the agent clicks with step send."""

    def act(self, name, a):
        if a.get("step") == "send":
            site.act(a["row"], "send_connection", TEXT)
        return {"ok": True}

    def look(self, which="all"):
        return [(which, b"png")]


def test_the_site_says_who_was_contacted_not_the_agent(origin, monkeypatch, tmp_path):
    model = Model([("click", {"app": "browser", "x": 1, "y": 1, "row": "A01", "step": "send"}),
                   ("finish", {"summary": "all sent", "rows": [{"row_id": "A02", "outcome": "sent"}]})])
    monkeypatch.setattr(graph_mod, "openai_client", lambda: model)
    monkeypatch.setattr(graph_mod.time, "sleep", lambda _s: None)
    seen = []

    async def progress(p):
        seen.append(p)

    site.act("A03", "send_connection", "x")
    run = cc.ConnectRun([{"id": i, "name": n, "text": TEXT} for i, n in (("A01", "Clara Winter"), ("A02", "Jonas Adler"), ("A03", "Fatima Zahra"))],
                        progress, origin, screen=Hands(), db=tmp_path / "cp.sqlite")
    report = asyncio.run(run.execute())
    assert (report.verified_ids, report.unknown_ids, report.handed_back_ids) == (["A01"], ["A03"], ["A02"])
    assert run.touched and seen[0].label == "Connect and check it" and seen[0].record_id == "A01"
    told = model.inputs[0]
    assert "A03" not in told["instructions"] and "ask_human" not in {t["name"] for t in told["tools"]}


# ---- in the brain ----


class FakeRun:
    def __init__(self, works=True, sends=99):
        self.works, self.sends, self.touched, self.cancelled = works, sends, False, False

    def __call__(self, people, progress, _origin):
        self.people, self.progress = people, progress
        return self

    def cancel(self):
        self.cancelled = True

    async def execute(self):
        ids = [p["id"] for p in self.people]
        if not self.works:
            return cc.RunReport(run_id="r", origin="recall", skill_id=None, started=0, finished=0, handed_back_ids=ids)
        self.touched = True
        await self.progress(cc.Progress(run_id="r", record_id=ids[0], name="", node_id="write", label="Write the message", screen_point=(720, 450)))
        while self.sends == 0 and not self.cancelled:
            await asyncio.sleep(0.01)
        return cc.RunReport(run_id="r", origin="recall", skill_id=None, started=0, finished=0,
                            verified_ids=ids[:self.sends], handed_back_ids=ids[self.sends:])


async def approved(run):
    w = contact_world(*FOUR)
    w.live.connect_run = run
    await by_hand(w, "E01")
    await by_hand(w, "E02")
    await w.live.contact({"caseIds": ["E03", "E04"]})
    await w.until(lambda: w.last.get("status") == "ask")
    assert not hasattr(run, "people")  # nothing starts before the OK
    await w.live.ok({"askId": w.last["ask"]["id"]})
    return w


def test_cua_gets_exactly_the_approved_texts_and_the_sync_rests_meanwhile():
    async def go():
        run = FakeRun()
        w = await approved(run)
        await w.until(lambda: w.last.get("status") == "finished")
        assert [(p["name"], p["text"]) for p in run.people] == [("Pia Lohse", "Hi Pia"), ("Quentin Maar", "Hi Quentin")]
        assert not w.acted and w.last["opening"] == "I connected with 2 people"
        holds = [b["hold"] for b in w.allowed if "hold" in b]
        assert holds[0] > 0 and holds[-1] == 0
        assert any(s.get("target") == {"fx": 0.5, "fy": 0.5} for s in w.states)
    asyncio.run(go())


def test_the_fixed_way_takes_over_if_cua_cannot_start():
    async def go():
        w = await approved(FakeRun(works=False))
        await w.until(lambda: w.last.get("status") == "finished")
        assert w.acted == [("send_connection", "Hi Pia"), ("send_connection", "Hi Quentin")]
    asyncio.run(go())


def test_halfway_is_said_and_not_repeated_by_the_fixed_way():
    async def go():
        w = await approved(FakeRun(sends=1))
        await w.until(lambda: w.last.get("status") == "finished")
        assert not w.acted and w.last["offer"] == "Pia Lohse" and "did not work" in w.last["note"]
        assert w.live.ours == {"E03"}
    asyncio.run(go())


def test_stop_reaches_the_agent():
    async def go():
        run = FakeRun(sends=0)
        w = await approved(run)
        await w.until(lambda: run.touched)
        await w.live.stop({})
        assert run.cancelled and not w.acted and w.last["opening"] == "Nothing sent"
    asyncio.run(go())


def test_off_by_default(monkeypatch):
    from brain import server

    monkeypatch.delenv("PET_CONNECT_LANE", raising=False)
    assert server.connect_run_factory() is None
    monkeypatch.setenv("PET_CONNECT_LANE", "cua")
    assert server.connect_run_factory() is cc.ConnectRun
