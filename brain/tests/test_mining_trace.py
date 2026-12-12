"""brain/mining_trace.py: every mined pattern with its decision, written once per result."""

import contextlib

import pytest

import brain.mining_trace as mt
from brain.gate import Watcher, routine_verdict
from brain.tests.helpers import load


class Span:
    def __init__(self, sink, **kw):
        self.sink, self.kw, self.out = sink, kw, None

    def start_observation(self, **kw):
        self.sink.append(kw)

    def update(self, **kw):
        self.out = kw.get("output")

    def end(self):
        self.sink.append({"name": "__end__", "output": self.out})


class Client:
    def __init__(self):
        self.events, self.roots = [], []

    def start_observation(self, **kw):
        self.roots.append(kw)
        return Span(self.events, **kw)


@pytest.fixture
def client(monkeypatch):
    fake, scores = Client(), []
    monkeypatch.setattr(mt, "ENABLED", True)
    monkeypatch.setattr(mt, "log", lambda msg: None)
    monkeypatch.setattr(mt.llm, "new_trace_id", lambda seed=None: "trace-1")
    monkeypatch.setattr(
        mt.llm, "score", lambda name, value, tid, **kw: scores.append((name, value))
    )
    monkeypatch.setattr("langfuse.get_client", lambda: fake)
    monkeypatch.setattr("langfuse.propagate_attributes", lambda **kw: contextlib.nullcontext())
    fake.scores = scores
    return fake


def mined(name):
    obs, snap = load(name)
    w, calls = Watcher(), []
    w.snapshot = snap
    w.on_mined = lambda *a: calls.append(a)
    for o in obs:
        w.ingest(o)
    w.tick(max(o.ts for o in obs) + 1)
    return w, calls


def test_the_gate_reports_every_mining_run_with_all_four_lists():
    _w, calls = mined("two-leads")
    sessions, patterns, ranked_all, kept = calls[0]
    assert len(sessions) == 2 and patterns and ranked_all and kept
    assert {rc.key for rc in kept} <= {rc.key for rc in ranked_all}
    assert len(ranked_all) <= len(patterns)


def test_kept_pattern_is_written_with_its_decision_and_scores(client):
    _w, calls = mined("two-leads")
    trace = mt.MiningTrace("u1", lambda: "s-1")
    assert trace.record(*calls[0]) == "trace-1"
    names = [e["name"] for e in client.events]
    assert names[0] == "sessions" and names[-1] == "__end__"
    kept = [e for e in client.events if e["name"].startswith("pattern:")
            and e["output"]["decision"] == "kept"]
    assert kept and kept[0]["input"]["support"] == 2 and kept[0]["input"]["tokens"]
    assert client.roots[0]["name"] == "routine-mining"
    summary = client.events[-1]["output"]
    assert summary["kept"] >= 1 and summary["best"]["steps"] >= 3
    assert dict(client.scores)["mining_routines_kept"] >= 1


def test_same_result_is_written_only_once(client):
    _w, calls = mined("two-leads")
    trace = mt.MiningTrace()
    assert trace.record(*calls[0]) is not None
    assert trace.record(*calls[0]) is None and len(client.roots) == 1


def test_a_rejected_pattern_says_why(client):
    _w, calls = mined("two-leads")
    sessions, patterns, ranked_all, _kept = calls[0]
    # same patterns, but pretend the sheet value was never moved: the verdict names the reason
    rc = ranked_all[0]
    for p in rc.params:
        p.field = None
    assert routine_verdict(rc, sessions) == "no value taken from the sheet"
    mt.MiningTrace().record(sessions, patterns, ranked_all, [])
    rejected = [e for e in client.events if e["name"].startswith("pattern:")
                and e["output"]["decision"] == "rejected"]
    assert rejected and rejected[0]["output"]["why"] == "no value taken from the sheet"
    assert client.events[-1]["output"]["rejected_by"] == {"no value taken from the sheet": 1}


def test_off_without_tracing(client, monkeypatch):
    monkeypatch.setattr(mt, "ENABLED", False)
    _w, calls = mined("two-leads")
    assert mt.MiningTrace().record(*calls[0]) is None and client.events == []
