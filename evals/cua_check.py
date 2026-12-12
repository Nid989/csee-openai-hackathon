# ruff: noqa: E501
"""Test a CUA agent on one SOP workflow by itself: known start, run, then judge from the target system.

    uv run python -m evals.cua_check check   invoices                     # is the screen isolated and complete?
    uv run python -m evals.cua_check run     invoices --scenario clean    # prepare, run the agent, judge, record
    uv run python -m evals.cua_check run     invoices -- --effort medium  # everything after -- goes to the runner
    uv run python -m evals.cua_check prepare invoices --scenario edge     # only the starting state ...
    uv run python -m evals.cua_check judge   invoices                     # ... and only the verdict (read-only)
    uv run python -m evals.cua_check note    <run-id> --item NL-2026-0458 --fault sop --fix "..."
    uv run python -m evals.cua_check history invoices

A workflow is one JSON file in evals/cua/ (see evals/cua/README.md). The agent's own summary is never read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CUA = ROOT / "evals" / "cua"
RUNS = CUA / ".runs"
FAULTS = ("sop", "tool", "behaviour")  # fix it in: the SOP | the runner | prompt, nudge text or effort
STOP_GRACE_S = 20  # a runner that needs longer than this after Ctrl-C did not stop cleanly
NEED_PASSES = 3


def load(name: str) -> dict:
    path = CUA / f"{name}.json"
    if not path.exists():
        sys.exit(f"No workflow {name!r}: {path} does not exist")
    return json.loads(path.read_text(encoding="utf-8"))


def scenario_of(wf: dict, name: str) -> dict:
    if name not in wf["scenarios"]:
        sys.exit(f"No scenario {name!r} in {wf['name']}. There are: {', '.join(wf['scenarios'])}")
    return wf["scenarios"][name]


def items_of(wf: dict, scenario: dict) -> list[dict]:
    items = json.loads((ROOT / wf["expectations"]).read_text(encoding="utf-8"))["items"]
    only = scenario.get("items")
    return [i for i in items if only is None or i["id"] in only]


# --- 1. isolate ---------------------------------------------------------------------------------

def intruders(processes: str) -> list[str]:
    """Brains and other agent runs in `ps -axo pid=,command=` output. Shells that merely mention them do not count."""
    out = []
    for line in processes.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        exe = Path(cmd.split(" ")[0]).name.lower()
        if not exe.startswith(("python", "uv")) or pid == str(os.getpid()):
            continue
        if re.search(r"-m brain(\s|$)|dev\.py brain", cmd):
            out.append(f"the brain is running (pid {pid}): it could offer to take over mid-run")
        elif re.search(r"executor[./]prototype_cua_", cmd):
            out.append(f"another agent run is active (pid {pid})")
    return out


def isolation() -> list[str]:
    ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
    found = intruders(ps)
    if not found:
        port = int(os.getenv("PET_PORT", "8787"))
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                found.append(f"something listens on the brain's port {port}")
    return found


def count_windows(wf: dict, rows_by_app: dict[str, list[dict]], demo_pid: int | None) -> tuple[list[str], dict]:
    """(problems, where each window is). More windows of an app than the map allows is a problem, whatever their title."""
    bad, where = [], {}
    for name, w in wf["windows"].items():
        rows = [r for r in rows_by_app.get(w["app"], []) if r.get("layer", 0) == 0 and r.get("title")]
        if w.get("demo_chrome"):
            if demo_pid is None:
                bad.append(f"{name}: the demo Chrome is not running (bash demo/chrome.sh <url>)")
                continue
            rows = [r for r in rows if r.get("pid") == demo_pid]
        hits = [r for r in rows if w["title"].lower() in str(r["title"]).lower()]
        if len(hits) < w["min"]:
            bad.append(f"{name}: no {w['app']} window titled like {w['title']!r}")
        if len(rows) > w["max"]:
            bad.append(f"{name}: {len(rows)} {w['app']} windows open, at most {w['max']} allowed: {[r['title'] for r in rows]}")
        where[name] = [{"title": r["title"], "bounds": r.get("bounds") or r.get("frame")} for r in hits]
    return bad, where


def windows(wf: dict) -> tuple[list[str], dict]:
    from executor.cua_agent import cua, demo_chrome_pid, ensure_driver

    ensure_driver()
    apps = {w["app"] for w in wf["windows"].values()}
    return count_windows(wf, {a: cua("list_windows", {"app": a}).get("windows") or [] for a in apps}, demo_chrome_pid())


# --- 2. starting state --------------------------------------------------------------------------

def http(url: str, method: str = "GET") -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=10) as r:
        return json.loads(r.read())


def readback(wf: dict) -> list[dict]:
    try:
        return http(wf["target"]["readback"])[wf["target"]["list"]]
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"Cannot read the target system ({e}). Start it: {wf['target']['start']}")


def put_inputs(wf: dict, items: list[dict]) -> Path:
    """Fresh copies of the scenario's inputs. Only files we know are replaced; anything else stops the test."""
    spec = wf["inputs"]
    source, to = ROOT / spec["from"], Path(spec["to"]).expanduser()
    ours = {p.name for p in source.glob(spec["pattern"])} | set(spec.get("run_state", []))
    to.mkdir(parents=True, exist_ok=True)
    strange = sorted(p.name for p in to.iterdir() if p.name not in ours and not p.name.startswith("."))
    if strange:
        sys.exit(f"{to} holds files that are not test inputs: {', '.join(strange)}. Move them away first (nothing was changed).")
    for p in to.iterdir():
        if p.name in ours:
            p.unlink()
    for item in items:
        shutil.copyfile(source / item["input"], to / item["input"])
    return to


def prepare(wf: dict, scenario_name: str) -> dict:
    sc = scenario_of(wf, scenario_name)
    readback(wf)  # reachable? before anything is changed
    folder = put_inputs(wf, items_of(wf, sc))
    http(wf["target"]["reset"].format(seed=sc["seed"]), "POST")
    state = {"scenario": scenario_name, "baseline": readback(wf)}
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"prepared-{wf['name']}.json").write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Target reset, {len(state['baseline'])} item(s) already in it. Inputs: {folder}")
    if sc.get("by_hand"):
        print(f"\nNow by hand: {sc['by_hand']}")
    return state


# --- 4. judge -----------------------------------------------------------------------------------

def judge(wf: dict, scenario_name: str, baseline: list[dict], rows: list[dict], partial: bool = False) -> list[dict]:
    """One verdict per expected item plus one per thing nobody expected. partial: not finished yet, so missing is fine."""
    t, sc = wf["target"], scenario_of(wf, scenario_name)
    items = items_of(wf, sc)

    def key(v: object) -> str:
        return str(v).strip().casefold()

    def norm(field: str, v: object) -> str:
        s = str("" if v is None else v).strip()
        return re.sub(r"\s", "", s) if field in t.get("ignore_spaces", []) else s

    by_id: dict[str, list[dict]] = {}
    for r in rows:
        by_id.setdefault(key(r[t["id"]]), []).append(r)
    before = {key(r[t["id"]]): r for r in baseline}
    new = [r for r in rows if key(r[t["id"]]) not in before]
    out = []
    for item in items:
        k = key(item["id"])
        hits, why = by_id.pop(k, []), []
        if len(hits) > 1:
            why.append(f"{len(hits)} times in the target")
        if k in before:
            old = before.pop(k)
            if not hits:
                why.append("was already done and is gone")
            elif old not in hits:
                why.append("was already done and was changed")
        elif item["outcome"] == "absent":
            if hits:
                why.append("must not be in the target")
        elif not hits:
            if not partial:
                why.append("missing")
        else:
            why += [f"{f}: expected {want!r}, got {hits[0].get(f)!r}" for f, want in item["fields"].items()
                    if norm(f, hits[0].get(f)) != norm(f, want)]
        out.append({"id": item["id"], "ok": not why, "why": "; ".join(why)})
    for k, r in before.items():  # in the starting state but not part of this scenario
        if by_id.pop(k, []) != [r]:
            out.append({"id": r[t["id"]], "ok": False, "why": "was already done and was changed or is gone"})
    for hits in by_id.values():
        out.append({"id": hits[0][t["id"]], "ok": False, "why": "not expected in the target"})
    if sc.get("first") and new:
        first = min(new, key=lambda r: r[t["created"]])[t["id"]]
        if key(first) != key(sc["first"]):
            next(v for v in out if v["id"] == sc["first"]).update(ok=False, why=f"had to be finished first, but {first} was")
    return out


def show(verdicts: list[dict]) -> bool:
    for v in verdicts:
        print(f"  {'ok ' if v['ok'] else 'BAD'}  {v['id']}" + (f"  {v['why']}" if v["why"] else ""))
    good = sum(v["ok"] for v in verdicts)
    print(f"  {good}/{len(verdicts)} ok")
    return good == len(verdicts)


# --- 3. run -------------------------------------------------------------------------------------

def run_agent(cmd: list[str], interrupt_after: float | None = None) -> dict:
    """Run in this terminal: actions print live and questions are answered here. Ctrl-C goes to the runner."""
    began, sent, by_us = time.time(), None, False
    proc = subprocess.Popen(cmd, cwd=ROOT)
    clean = True
    while proc.poll() is None:
        try:
            if interrupt_after and sent is None and time.time() - began >= interrupt_after:
                print(f"\n--- Ctrl-C after {interrupt_after:.0f} s ---")
                proc.send_signal(signal.SIGINT)
                sent, by_us = time.time(), True
            if sent and time.time() - sent > STOP_GRACE_S:
                clean = False
                proc.kill()
            time.sleep(0.2)
        except KeyboardInterrupt:  # the terminal already sent it to the runner too
            sent = sent or time.time()
    return {"exit": proc.returncode, "seconds": round(time.time() - began, 1), "interrupted": sent is not None,
            "by_test": by_us, "stopped_cleanly": clean}


def sha(paths: list[str]) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update((ROOT / p).read_bytes())
    return h.hexdigest()[:12]


def history(name: str) -> list[dict]:
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RUNS.glob("*/record.json"))]
    return [r for r in recs if r["workflow"] == name]


def streak(records: list[dict], last: dict) -> int:
    """Passes in a row up to `last`, with the same scenario, settings, SOP and code. Invalid runs neither count nor break it."""
    same = [r for r in records if (r["scenario"], r["settings"], r["version"]) == (last["scenario"], last["settings"], last["version"])]
    n = 0
    for r in reversed(same):
        if r["invalid"]:
            continue
        if not r["passed"]:
            break
        n += 1
    return n


def run(wf: dict, scenario_name: str, extra: list[str]) -> int:
    sc = scenario_of(wf, scenario_name)
    missing = [p for p in (wf["runner_file"], wf["sop"]) if not (ROOT / p).exists()]
    if missing:
        sys.exit(f"Not in this checkout: {', '.join(missing)}. Runners are gitignored, so copy them from whoever wrote them.")
    if found := isolation():
        sys.exit("Not isolated, nothing was changed:\n  " + "\n  ".join(found))
    state = prepare(wf, scenario_name)
    if sc.get("by_hand"):
        input("\nPress Enter when that is done and nobody will touch the windows ... ")
    bad, where = windows(wf)
    if bad:
        sys.exit("The windows are not in the starting state:\n  " + "\n  ".join(bad))

    began = datetime.now()
    run_id = f"{began:%Y%m%d-%H%M%S}{began.microsecond // 1000:03d}-{wf['name']}-{scenario_name}"
    folder = RUNS / run_id
    folder.mkdir(parents=True)
    cmd = [sys.executable if c == "{python}" else c for c in wf["runner"]] + extra
    version = sha([wf["sop"], wf["runner_file"], wf["expectations"], *wf.get("code", [])])
    print(f"\n=== {run_id}: {' '.join(cmd)}\n")
    runs, invalid, verdicts = [], [], []
    if after := sc.get("interrupt_after_s"):
        runs.append(run_agent(cmd, after))
        if not runs[0]["by_test"]:
            invalid.append(f"the run ended before the Ctrl-C at {after} s, so nothing was interrupted")
        verdicts.append({"id": "Ctrl-C", "ok": runs[0]["stopped_cleanly"],
                         "why": "" if runs[0]["stopped_cleanly"] else f"still running {STOP_GRACE_S} s later"})
        half = judge(wf, scenario_name, state["baseline"], readback(wf), partial=True)
        verdicts += [{**v, "id": f"{v['id']} (at Ctrl-C)"} for v in half if not v["ok"]]
        print("\n--- and again, without a reset ---\n")
    runs.append(run_agent(cmd))
    if runs[-1]["interrupted"]:
        invalid.append("stopped by hand")
    invalid += [f"during the run: {f}" for f in isolation()]

    rows = readback(wf)
    (folder / "target.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    verdicts += judge(wf, scenario_name, state["baseline"], rows)
    print(f"\n=== {run_id}")
    passed = show(verdicts) and not invalid
    shots = [p for p in (ROOT / wf["screenshots"]).glob("**/*.png")
             if p.stat().st_mtime >= began.timestamp() and not p.name.endswith(".small.png")]
    rec = {"id": run_id, "workflow": wf["name"], "scenario": scenario_name, "started": began.isoformat(timespec="seconds"),
           "settings": extra, "version": version, "passed": passed, "invalid": invalid, "items": verdicts, "runs": runs,
           "seconds": round(sum(r["seconds"] for r in runs), 1), "screenshots": len(shots),
           "screenshot_dirs": sorted({str(p.parent) for p in shots}), "windows": where, "faults": []}
    (folder / "record.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    for line in invalid:
        print(f"  INVALID  {line}")
    print(f"  {rec['seconds']} s, {rec['screenshots']} screenshots: {', '.join(rec['screenshot_dirs']) or 'none found'}")
    if passed:
        print(f"  PASS, {streak(history(wf['name']), rec)} of {NEED_PASSES} in a row with these settings and this version")
    elif not invalid:
        print(f"  FAIL. Find the step in the screenshots, then: uv run python -m evals.cua_check note {run_id} --item <id> "
              f"--fault {'|'.join(FAULTS)} --fix \"...\"\n  One fix per run, then run the same scenario again.")
    return 0 if passed else 1


def note(run_id: str, item: str, fault: str, fix: str) -> None:
    path = RUNS / run_id / "record.json"
    if not path.exists():
        sys.exit(f"No run {run_id!r}")
    rec = json.loads(path.read_text(encoding="utf-8"))
    if item not in [v["id"] for v in rec["items"]]:
        sys.exit(f"No item {item!r} in this run. There are: {', '.join(v['id'] for v in rec['items'])}")
    rec["faults"].append({"item": item, "fault": fault, "fix": fix})
    path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")


def print_history(wf: dict) -> None:
    recs = history(wf["name"])
    for r in recs:
        verdict = "invalid" if r["invalid"] else "pass" if r["passed"] else "FAIL"
        good = sum(v["ok"] for v in r["items"])
        print(f"{r['started']}  {r['scenario']:<13} {verdict:<8}{good}/{len(r['items'])}  {r['seconds']:>6} s  "
              f"{r['screenshots']:>4} shots  {r['version']}  {' '.join(r['settings'])}")
        for v in r["items"]:
            if not v["ok"]:
                print(f"    BAD {v['id']}: {v['why']}")
        for f in r["faults"]:
            print(f"    {f['fault']} fault, {f['item']}: {f['fix']}")
    print("\nScenario (latest version and settings):")
    for name in wf["scenarios"]:
        mine = [r for r in recs if r["scenario"] == name and not r["invalid"]]
        n = streak(recs, mine[-1]) if mine else 0
        print(f"  {name:<13} {f'{n} of {NEED_PASSES} passes in a row' if mine else 'never run'}{'  trusted' if n >= NEED_PASSES else ''}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    argv, extra = (argv[: argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "prepare", "run", "judge", "history"):
        p = sub.add_parser(name)
        p.add_argument("workflow")
        if name in ("prepare", "run"):
            p.add_argument("--scenario", default="clean")
    p = sub.add_parser("note")
    p.add_argument("run_id")
    p.add_argument("--item", required=True)
    p.add_argument("--fault", required=True, choices=FAULTS)
    p.add_argument("--fix", required=True)
    args = ap.parse_args(argv)
    if extra and args.cmd != "run":
        ap.error("only `run` takes runner settings after --")
    if args.cmd == "note":
        note(args.run_id, args.item, args.fault, args.fix)
        return 0
    wf = load(args.workflow)
    if args.cmd == "run":
        return run(wf, args.scenario, extra)
    if args.cmd == "prepare":
        prepare(wf, args.scenario)
    elif args.cmd == "history":
        print_history(wf)
    elif args.cmd == "judge":
        path = RUNS / f"prepared-{wf['name']}.json"
        if not path.exists():
            sys.exit("Nothing prepared yet: run `prepare` (or `run`) first, so the starting state is known")
        state = json.loads(path.read_text(encoding="utf-8"))
        print(f"Scenario {state['scenario']}:")
        return 0 if show(judge(wf, state["scenario"], state["baseline"], readback(wf))) else 1
    else:
        bad = [f"missing: {p}" for p in (wf["runner_file"], wf["sop"]) if not (ROOT / p).exists()]
        try:
            http(wf["target"]["readback"])
        except (urllib.error.URLError, OSError):
            bad.append(f"the target system is not running: {wf['target']['start']}")
        bad += isolation() + windows(wf)[0]
        print("\n".join(f"  BAD  {b}" for b in bad) or "Ready.")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
