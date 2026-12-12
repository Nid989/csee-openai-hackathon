"""Langfuse trace shape and code scores of the pet (T0011 WP-2/WP-3), offline.

The shape test runs evals/trace_shape.py in a subprocess: tracing switched on against a dummy
host, spans collected in memory, score() calls recorded.
"""

import json
import subprocess
import sys

from brain.schema import RunReport
from brain.server import edit_ratio, run_scores


def report(**kw) -> RunReport:
    return RunReport(run_id="r", origin="discover", skill_id=None, started=0, finished=1, **kw)


def test_edit_ratio_none_edited():
    same = {"a": "Hi Jan", "b": "Hi Eva"}
    assert edit_ratio(same, dict(same)) == (False, 0.0)


def test_edit_ratio_is_mean_over_edited_drafts():
    original = {"a": "Hi Jan, quick chat?", "b": "Hi Eva, quick chat?", "c": "Hi Tom"}
    final = {"a": "Hi Jan, quick chat? :)", "b": original["b"], "c": "Hi Tom"}
    edited, ratio = edit_ratio(original, final)
    assert edited and 0 < ratio < 0.2
    rewritten, big = edit_ratio({"a": "Hi Jan"}, {"a": "Servus, völlig anderer Text hier"})
    assert rewritten and big > 0.6


def test_run_scores_clean_run():
    s = run_scores(report(verified_ids=["a", "b", "c"]), planned=3)
    assert s == {"executor_step_failed": False, "run_success_rate": 1.0}


def test_run_scores_counts_handed_back_as_planned_not_sent():
    s = run_scores(report(verified_ids=["a", "b"], handed_back_ids=["c", "d"]), planned=4)
    assert s == {"executor_step_failed": False, "run_success_rate": 0.5}


def test_run_scores_failure_from_ids_or_step_results():
    assert run_scores(report(verified_ids=["a"], failed_ids=["b"]), 2)["executor_step_failed"]
    r = report(verified_ids=["a"], results=[{"record_id": "a", "node_id": "n1", "ok": False}])
    assert run_scores(r, 1)["executor_step_failed"] is True
    assert "run_success_rate" not in run_scores(report(), planned=0)


def test_trace_shape_and_scores_on_the_right_traces():
    out = subprocess.run(
        [sys.executable, "-m", "evals.trace_shape", "--json"],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    result = json.loads(out.splitlines()[-1])
    by_root = {t["spans"][0][0]: t for t in result["traces"]}
    assert {"pet-suggestion", "draft-messages", "run-skill", "explain-run"} <= set(by_root)
    assert len({t["session"] for t in result["traces"]}) == 1  # one watch period = one session
    assert {t["user"] for t in result["traces"]} == {"demo-user"}

    pet = by_root["pet-suggestion"]
    children = {name: parent for name, parent in pet["spans"][1:]}
    assert children["detect-pattern"] == "pet-suggestion"
    assert children["gate"] == "pet-suggestion"
    scores = lambda t: {s["name"]: s["value"] for s in t["scores"]}  # noqa: E731
    assert scores(pet) == {"user_choice": "do_all"}
    assert scores(by_root["draft-messages"]).keys() == {"message_edited", "edit_ratio"}
    explain = {"executor_step_failed": False, "run_success_rate": 1.0}
    assert scores(by_root["explain-run"]) == explain
    assert result["scores_without_trace"] == []
