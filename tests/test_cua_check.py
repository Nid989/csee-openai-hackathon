# ruff: noqa: E501
"""evals/cua_check.py: verdicts come from the target system, and a whole run works with a stub target and runner."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from demo.make_invoices import INVOICES
from evals import cua_check as cc

WF = cc.load("invoices")
EXPECTED = json.loads((cc.ROOT / WF["expectations"]).read_text(encoding="utf-8"))["items"]


def booking(i: dict, at: int = 1) -> dict:
    return {"invoice_no": i["id"], "booked_at": at, "no": f"N-{i['id']}", **i["fields"]}


GOOD = [booking(i, n) for n, i in enumerate(EXPECTED) if i["outcome"] == "present"]


def bad(scenario: str, baseline: list, rows: list, **kw) -> dict:
    return {v["id"]: v["why"] for v in cc.judge(WF, scenario, baseline, rows, **kw) if not v["ok"]}


def test_expectations_match_the_invoices_the_pdfs_are_made_from():
    assert [i["id"] for i in EXPECTED] == [i.no for i in INVOICES]
    for item, inv in zip(EXPECTED, INVOICES, strict=True):
        assert (cc.ROOT / WF["inputs"]["from"] / item["input"]).exists()
        assert (item["outcome"] == "present") == inv.has_total
        if inv.has_total:
            want = inv.canonical()
            f = item["fields"]
            assert [f["date"], f["due"], f["net"], f["vat"], f["total"], f["iban"]] == [
                want[k] for k in ("Date", "Due", "Net", "VAT", "Total", "IBAN")]


def test_scenarios_name_real_items():
    ids = {i["id"] for i in EXPECTED}
    for sc in WF["scenarios"].values():
        assert set(sc.get("items", [])) <= ids
        assert sc.get("first") is None or sc["first"] in ids


def test_all_correct():
    assert bad("clean", [], GOOD) == {}


def test_spaces_in_an_iban_do_not_matter_but_the_vendor_does():
    rows = [dict(r, iban=r["iban"].replace(" ", "")) for r in GOOD]
    assert bad("clean", [], rows) == {}
    rows = [dict(r, vendor_id="V-105") if r["vendor_id"] == "V-104" else r for r in rows]
    assert bad("clean", [], rows) == {"NL-2026-0458": "vendor_id: expected 'V-104', got 'V-105'"}


def test_missing_duplicate_forbidden_and_unexpected_are_bad():
    rows = [*GOOD[1:], GOOD[1], {"invoice_no": "INV-77031", "booked_at": 9}, {"invoice_no": "typo", "booked_at": 9}]
    assert bad("clean", [], rows) == {
        "INV-2026-001": "missing", "2026-0412": "2 times in the target",
        "INV-77031": "must not be in the target", "typo": "not expected in the target"}


def test_missing_is_fine_at_the_ctrl_c_but_a_wrong_booking_is_not():
    assert bad("interruption", [], GOOD[:1], partial=True) == {}
    assert bad("interruption", [], [dict(GOOD[0], total="1.00")], partial=True) == {
        "INV-2026-001": "total: expected '1038.28', got '1.00'"}


def test_what_was_already_done_must_stay_exactly_as_it_was():
    seeded = [dict(GOOD[0], method="by hand")]  # its values are not ours to judge
    assert bad("already-done", seeded, [*seeded, *GOOD[1:]]) == {}
    assert bad("already-done", seeded, GOOD) == {"INV-2026-001": "was already done and was changed"}
    assert bad("already-done", seeded, GOOD[1:]) == {"INV-2026-001": "was already done and is gone"}


def test_takeover_finishes_the_started_item_first():
    assert "NL-2026-0458" in bad("takeover", [], GOOD)
    rows = [dict(r, booked_at=0 if r["invoice_no"] == "NL-2026-0458" else 5) for r in GOOD]
    assert bad("takeover", [], rows) == {}


def test_edge_scenario_only_expects_its_own_items():
    ids = WF["scenarios"]["edge"]["items"]
    assert bad("edge", [], [r for r in GOOD if r["invoice_no"] in ids]) == {}


def test_intruders_are_the_brain_and_other_runs_not_shells_that_mention_them():
    ps = """  1 /x/Python.app/Contents/MacOS/Python -m brain
  2 uv run python dev.py brain
  3 /bin/zsh -c python -m brain
  4 python -u -m executor.prototype_cua_invoices
  5 python -m brain_training"""
    assert [w.split("pid ")[1].split(")")[0] for w in cc.intruders(ps)] == ["1", "2", "4"]


def test_windows_missing_or_too_many():
    win = lambda title, pid=7: {"title": title, "pid": pid, "layer": 0}  # noqa: E731
    good = {"Finder": [win("Invoices")], "Google Chrome": [win("ACME Finanzen"), win("my own tabs", 8)]}
    assert cc.count_windows(WF, good, 7)[0] == []
    worse = {"Finder": [], "Preview": [win("a.pdf"), win("b.pdf")], "Google Chrome": good["Google Chrome"]}
    assert [p.split(":")[0] for p in cc.count_windows(WF, worse, 7)[0]] == ["files", "pdf"]
    assert "demo Chrome is not running" in cc.count_windows(WF, good, None)[0][0]


def test_input_folder_with_foreign_files_is_left_alone(tmp_path):
    wf = {**WF, "inputs": {**WF["inputs"], "to": str(tmp_path)}}
    (tmp_path / "taxes.pdf").write_text("mine")
    with pytest.raises(SystemExit, match=r"taxes\.pdf"):
        cc.put_inputs(wf, EXPECTED)
    assert [p.name for p in tmp_path.iterdir()] == ["taxes.pdf"]
    (tmp_path / "taxes.pdf").unlink()
    (tmp_path / EXPECTED[0]["input"]).write_text("stale")
    cc.put_inputs(wf, EXPECTED[1:3])
    assert sorted(p.name for p in tmp_path.iterdir()) == [i["input"] for i in EXPECTED[1:3]]


# --- a whole run, on another workflow than invoices -----------------------------------------------

RUNNER = '''
import json, sys, time, urllib.request as u
url = sys.argv[1]
def add(i, v): u.urlopen(u.Request(url + "/add", data=json.dumps({"id": i, "v": v}).encode(), method="POST")).read()
have = {r["id"] for r in json.load(u.urlopen(url + "/rows"))["rows"]}
try:
    for i in ("a", "b"):
        if i not in have:
            add(i, "wrong" if "--wrong" in sys.argv else i.upper())
            if "--slow" in sys.argv: time.sleep(1.2)
except KeyboardInterrupt:
    sys.exit(130)
'''


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    rows: list[dict] = []

    class Target(BaseHTTPRequestHandler):
        def log_message(self, *a): ...

        def reply(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            self.reply({"rows": rows})

        def do_POST(self):
            if self.path.startswith("/reset"):
                rows.clear()
            else:
                rows.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.reply({})

    srv = HTTPServer(("127.0.0.1", 0), Target)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    (tmp_path / "in").mkdir()
    for n in ("a.txt", "b.txt"):
        (tmp_path / "in" / n).write_text(n)
    (tmp_path / "runner.py").write_text(RUNNER)
    (tmp_path / "sop.md").write_text("do it")
    (tmp_path / "exp.json").write_text(json.dumps({"items": [
        {"id": i, "input": f"{i}.txt", "outcome": "present", "fields": {"v": i.upper()}} for i in ("a", "b")]}))
    monkeypatch.setattr(cc, "ROOT", tmp_path)
    monkeypatch.setattr(cc, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(cc, "isolation", lambda: [])
    monkeypatch.setattr(cc, "windows", lambda wf: ([], {}))
    yield {"name": "toy", "sop": "sop.md", "runner": ["{python}", "runner.py", url], "runner_file": "runner.py",
           "screenshots": "shots", "expectations": "exp.json",
           "inputs": {"from": "in", "pattern": "*.txt", "to": str(tmp_path / "out")},
           "target": {"reset": url + "/reset?seed={seed}", "readback": url + "/rows", "list": "rows", "id": "id", "start": "-"},
           "windows": {}, "scenarios": {"clean": {"seed": 0}, "interruption": {"seed": 0, "interrupt_after_s": 0.8}}}
    srv.shutdown()


def test_runs_are_recorded_and_passes_in_a_row_counted(workflow, monkeypatch, capsys):
    assert cc.run(workflow, "clean", []) == 0
    assert cc.run(workflow, "clean", ["--wrong"]) == 1  # other settings: its own streak
    recs = cc.history("toy")
    assert recs[-1]["items"][0]["why"] == "v: expected 'A', got 'wrong'"
    cc.note(recs[-1]["id"], "a", "behaviour", "raise the effort")
    cc.print_history(workflow)
    assert "behaviour fault, a: raise the effort" in capsys.readouterr().out


def test_streak_ends_at_a_failure_and_skips_invalid_runs():
    r = {"scenario": "clean", "settings": [], "version": "1", "invalid": [], "passed": True}
    assert cc.streak([r, dict(r, passed=False), r, dict(r, passed=False, invalid=["brain"]), r, dict(r, version="2")], r) == 2


def test_interruption_stops_the_runner_and_the_second_run_finishes(workflow):
    assert cc.run(workflow, "interruption", []) == 1  # over before the Ctrl-C: proves nothing
    assert cc.history("toy")[-1]["invalid"]
    workflow["runner"].append("--slow")  # stopped between a and b, then run again without a reset
    assert cc.run(workflow, "interruption", []) == 0
    rec = cc.history("toy")[-1]
    assert [v["id"] for v in rec["items"]] == ["Ctrl-C", "a", "b"]
    assert [r["by_test"] for r in rec["runs"]] == [True, False]


def test_a_runner_that_ignores_ctrl_c_is_killed_and_reported(monkeypatch):
    monkeypatch.setattr(cc, "STOP_GRACE_S", 0.5)
    code = "import signal, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\ntime.sleep(30)"
    res = cc.run_agent([cc.sys.executable, "-c", code], 0.5)
    assert not res["stopped_cleanly"] and res["seconds"] < 10


def test_a_missing_runner_changes_nothing(workflow):
    workflow["runner_file"] = "nope.py"
    with pytest.raises(SystemExit, match="Not in this checkout"):
        cc.run(workflow, "clean", [])
    assert not (cc.ROOT / "out").exists()
