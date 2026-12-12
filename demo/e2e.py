# ruff: noqa: E501
"""End-to-end check of the real demo on this Mac: real Chrome (CDP 9222), real Excel, real sensor,
brain and executor. No PET_REPLAY, no PET_FAKE_EXECUTOR.

    uv run python -m demo.e2e                 # discovery + recall, prints the pet's timeline
    uv run python -m demo.e2e --skip-recall
    E2E=1 uv run pytest demo/test_e2e.py -s   # same, as a pytest (skipped unless E2E=1)

What it does:
  1. starts demo.site and demo/chrome.sh unless they already run (it only stops what it started),
     opens demo/leads.xlsx in Excel, `demo.reset --clean`, starts `python -m brain` with a temp
     skill store (PET_SKILLS_DIR) so an earlier saved skill cannot turn discovery into recall;
  2. connects as the pet (ws://127.0.0.1:8787/pet), watch:toggle on;
  3. demo.rehearse plays the human for L001 and L002;
  4. plays the pet: accept, approve the preflight without the flagged rows, answer Jan Weber with
     the option whose evidence says "company matches" (scope remember), save the proposed rule,
     skills:decision save on run:done;
  5. recall: opens demo/leads-fresh-reordered.xlsx, does only the first 3 steps of N001 by hand (copy
     the name, click search, paste) and expects an origin=recall offer for the saved skill, then runs
     it (no save prompt).
Routine-rule checks: discovery came from a PrefixSpan pattern (brain log), skills/<id>/plan.json holds
the step JSON {step, app, action, target, fallback, verify}, recall matched after <= 3 live steps.
At the end it runs `demo.reset` (rehearsal state) and stops the processes it started.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
SITE = "http://127.0.0.1:8790"
WS = "ws://127.0.0.1:8787/pet"
PEOPLE = {p["id"]: p for p in json.loads((DEMO / "mock-linkedin" / "people.json").read_text())}
T0 = time.monotonic()


def say(msg: str) -> None:
    print(f"[e2e {time.monotonic() - T0:6.1f}s] {msg}", flush=True)


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_port(port: int, timeout: float = 30) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if port_open(port):
            return
        time.sleep(0.3)
    raise RuntimeError(f"port {port} did not open")


def site_state() -> dict[str, list[dict]]:
    with urllib.request.urlopen(f"{SITE}/api/state", timeout=3) as r:
        return json.loads(r.read())["conversations"]


def excel_open(path: Path) -> None:
    subprocess.run(["open", "-a", "Microsoft Excel", str(path)], check=True)
    name = path.name
    end = time.monotonic() + 30
    while time.monotonic() < end:
        p = subprocess.run(["osascript", "-e", 'tell application "Microsoft Excel" to get name of every workbook'],
                           capture_output=True, text=True)
        if name in p.stdout:
            return
        time.sleep(0.5)
    raise RuntimeError(f"Excel did not open {name}")


def excel_close(name: str) -> None:
    subprocess.run(["osascript", "-e", f'tell application "Microsoft Excel"\nif (exists workbook "{name}") then close workbook "{name}" saving yes\nend tell'],
                   capture_output=True, text=True)


def sheet_status(workbook: str) -> dict[str, str]:
    from sensor.api import ExcelSource

    snap = ExcelSource(workbook, "Leads").snapshot()
    return {r.id: (r.status or "") for r in snap.records}


class Proc:
    """A process this harness started (and therefore may stop)."""

    def __init__(self, name: str, cmd: list[str], log: Path, env: dict | None = None) -> None:
        self.name, self.log = name, log
        self.fh = log.open("w")
        self.p = subprocess.Popen(cmd, cwd=ROOT, stdout=self.fh, stderr=subprocess.STDOUT,
                                  env={**os.environ, **(env or {})}, start_new_session=True)

    def stop(self) -> None:
        if self.p.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.p.pid, signal.SIGTERM)
            try:
                self.p.wait(8)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(self.p.pid, signal.SIGKILL)
        self.fh.close()


class Pet:
    """The pet's side of the WebSocket: a timeline of every frame, and waits by type."""

    def __init__(self) -> None:
        self.timeline: list[tuple[float, str, dict]] = []  # (t, "<-"|"->", msg)
        self.inbox: asyncio.Queue[dict] = asyncio.Queue()
        self.ws = None

    async def open(self) -> None:
        self.ws = await connect(WS, max_size=None)
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        async for raw in self.ws:
            msg = json.loads(raw)
            self.timeline.append((time.monotonic() - T0, "<-", msg))
            say(f"<- {brief(msg)}")
            await self.inbox.put(msg)

    async def send(self, msg: dict) -> None:
        self.timeline.append((time.monotonic() - T0, "->", msg))
        say(f"-> {brief(msg)}")
        await self.ws.send(json.dumps(msg))

    async def next(self, timeout: float) -> dict:
        return await asyncio.wait_for(self.inbox.get(), timeout)

    async def wait_for(self, kind: str, timeout: float) -> dict:
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"no {kind} within {timeout:.0f}s")
            msg = await self.next(left)
            if msg.get("type") == kind:
                return msg


def brief(m: dict) -> str:
    t = m.get("type")
    if t == "run:preflight":
        return f"run:preflight drafts={[d['rowId'] for d in m['drafts']]} flagged={m['flagged']}"
    if t == "run:approve":
        return f"run:approve {len(m['drafts'])} drafts, skipped={m['skippedIds']}"
    if t == "run:progress":
        return (f"run:progress {m['done']}/{m['total']} parked={m['parked']} {m['label']!r}"
                + (f" note={m['note']!r}" if m.get("note") else "") + (" ◎" if m.get("target") else ""))
    if t == "run:question":
        opts = [(o["id"], o["evidence"]) for o in m["options"]]
        return f"run:question {m['rowId']} {m['prompt']!r} options={opts}"
    return json.dumps(m)[:300]


class Check:
    def __init__(self) -> None:
        self.results: list[tuple[bool, str]] = []

    def __call__(self, ok: bool, what: str) -> bool:
        self.results.append((bool(ok), what))
        say(f"{'PASS' if ok else 'FAIL'}: {what}")
        return bool(ok)


async def run_offer(pet: Pet, check: Check, *, origin: str, skill_id: str | None, phase: str,
                    answer_rows: set[str], timeout: float) -> tuple[dict, list[dict]]:
    """Accept the offer, approve the preflight (skip the flagged rows), answer questions, return
    (run:done, every message seen during the run)."""
    sug = await pet.wait_for("pet:suggest", 90)
    check(sug["origin"] == origin, f"{phase}: pet:suggest origin={sug['origin']} (want {origin})")
    if skill_id is not None:
        check(sug.get("skillId") == skill_id, f"{phase}: pet:suggest skillId={sug.get('skillId')} (want {skill_id})")
    await pet.send({"type": "pet:shown", "suggestionId": sug["suggestionId"], "traceId": sug.get("traceId")})
    await pet.send({"type": "pet:choice", "suggestionId": sug["suggestionId"], "traceId": sug.get("traceId"),
                    "choice": "accept"})
    pf = await pet.wait_for("run:preflight", 120)
    skipped = [f["rowId"] for f in pf["flagged"]]
    drafts = [d for d in pf["drafts"] if d["rowId"] not in skipped]
    await pet.send({"type": "run:approve", "runId": pf["runId"], "draftVersion": pf["draftVersion"],
                    "drafts": drafts, "skippedIds": skipped})
    seen: list[dict] = [sug, pf]
    end = time.monotonic() + timeout
    while True:
        msg = await pet.next(max(1.0, end - time.monotonic()))
        seen.append(msg)
        t = msg.get("type")
        if t == "run:question":
            pick, scope = "skip", "this_row"
            if msg["rowId"] in answer_rows:
                hit = [o for o in msg["options"] if any("company matches" in e for e in o["evidence"])]
                if len(hit) == 1:
                    pick, scope = hit[0]["id"], "remember"
            await pet.send({"type": "run:answer", "runId": msg["runId"], "questionId": msg["questionId"],
                            "pick": pick, "scope": scope})
        elif t == "skill:rule-proposed":
            await pet.send({"type": "skill:rule-decision", "runId": msg["runId"], "ruleId": msg["ruleId"],
                            "decision": "save"})
        elif t == "run:done":
            return msg, seen
        if time.monotonic() > end:
            raise TimeoutError(f"{phase}: no run:done within {timeout:.0f}s")


async def scenario(args, brain_log: Path, skills_dir: Path) -> Check:
    check = Check()
    pet = Pet()
    await pet.open()
    st = await pet.wait_for("watch:state", 10)
    await pet.send({"type": "watch:toggle", "watching": True})
    st = await pet.wait_for("watch:state", 30)
    check(st["watching"] is True, "watch:toggle -> watch:state watching=true")
    await asyncio.sleep(3)  # sensor attaches to Chrome and Excel

    # ---------------- discovery ----------------
    before = site_state()
    say("rehearse: the human does L001 and L002")
    reh = await asyncio.create_subprocess_exec(sys.executable, "-m", "demo.rehearse", "--leads", "L001,L002",
                                               cwd=ROOT)
    if await reh.wait() != 0:
        check(False, "rehearse L001,L002 exited 0")
        return check
    done, seen = await run_offer(pet, check, origin="discovery", skill_id=None, phase="discovery",
                                 answer_rows={"L003"}, timeout=args.run_timeout)
    blog = brain_log.read_text()
    m = re.search(r"discovery: PrefixSpan pattern (\w+) support=(\d+) steps=(\d+)", blog)
    check(bool(m) and int(m.group(2)) >= 2,
          f"discovery came from a PrefixSpan pattern ({m.group(0) if m else 'no pattern line in the brain log'})")
    after = site_state()

    # who got a message during the run
    new: dict[str, list[str]] = {}
    for pid, msgs in after.items():
        n = len(msgs) - len(before.get(pid, []))
        if n > 0:
            new[pid] = [m["text"] for m in msgs[-n:]]
    by_name = {}
    from demo.data import LEADS

    for lid, name, company, _role in LEADS:
        by_name[lid] = (name, company)
    sent_to = {pid: PEOPLE[pid] for pid in new}
    rehearsed = {"p-anna-keller", "p-marco-rossi"}
    run_sent = {pid: p for pid, p in sent_to.items() if pid not in rehearsed}
    check(rehearsed <= set(sent_to), f"rehearsal sent to Anna Keller and Marco Rossi ({sorted(rehearsed & set(sent_to))})")
    check("p-jan-weber-kestrel" not in sent_to and "p-lena-fischer-atlas" not in sent_to,
          "no message to the wrong namesake (Jan Weber @ Kestrel, Lena Fischer @ Atlas)")
    check("p-jana-weber" not in sent_to, "no message to the decoy Jana Weber")
    wrong = [pid for pid, p in run_sent.items()
             if not any(p["name"] == n and p["company"] == c for n, c in by_name.values())]
    check(not wrong, f"every run message went to a sheet lead at the sheet's company (wrong: {wrong})")
    check(all(len(v) == 1 for v in new.values()), f"one message per person ({ {k: len(v) for k, v in new.items()} })")
    status = sheet_status("leads.xlsx")
    sent_leads = {lid for lid, (n, c) in by_name.items()
                  if any(p["name"] == n and p["company"] == c for p in sent_to.values())}
    marked = {lid for lid, s in status.items() if s.strip().lower() == "sent"}
    check(marked == sent_leads, f"Excel Status 'Sent' exactly for delivered leads: marked={sorted(marked)} delivered={sorted(sent_leads)}")
    check(done["verified"] == len(run_sent), f"run:done verified={done['verified']} == site deliveries {len(run_sent)}")
    pf = next(m for m in seen if m["type"] == "run:preflight")
    total = len(pf["drafts"])
    accounted = done["verified"] + done["failed"] + done["skipped"] + done["handedBack"]
    check(accounted == total, f"run:done adds up: verified+failed+skipped+handedBack = {accounted} == {total} offered rows")
    check(done["canSave"] is True, "run:done canSave=true (discovery)")
    check(any(f["rowId"] == "L008" for f in pf["flagged"]), "preflight flags L008 (no company)")
    progress = [m for m in seen if m["type"] == "run:progress"]
    check(any(m.get("note") == "used your rule" and "Lena Fischer" in m["label"] for m in progress),
          "Lena Fischer resolved with note 'used your rule'")
    check(any(m["type"] == "run:question" and m["rowId"] == "L003" for m in seen), "Jan Weber parked with a question")
    check(any(m["type"] == "skill:rule-proposed" for m in seen), "a rule was proposed after 'remember'")
    check(not any("{" in m["label"] for m in progress), "no raw {placeholder} in progress labels")
    check(any(m.get("target") for m in progress), "progress frames carry marble targets")
    fails = {lid for lid in ("L007",) if lid not in sent_leads}
    say(f"known honest failure (altered selector): {sorted(fails)}")

    await pet.send({"type": "skills:decision", "runId": done["runId"], "decision": "save"})
    st = await pet.wait_for("watch:state", 60)
    dirs = [d for d in skills_dir.iterdir() if d.is_dir()] if skills_dir.exists() else []
    check(len(dirs) == 1 and (dirs[0] / "sop.json").exists() and (dirs[0] / "SKILL.md").exists(),
          f"skill saved: {[d.name for d in dirs]}")
    if not dirs:
        return check
    skill_id = dirs[0].name
    blob = "\n".join(p.read_text() for p in dirs[0].iterdir() if p.is_file())
    values = set()
    for _lid, name, company, _role in LEADS:
        values.add(name)
        values.update(w for w in name.split() if len(w) >= 3)
        if company:
            values.add(company)
    for p in PEOPLE.values():
        values.add(p["name"])
        values.add(p["id"])
    leaked = sorted(v for v in values if re.search(rf"\b{re.escape(v)}\b", blob, re.IGNORECASE))
    check(not leaked, f"skills/{skill_id}/ has no names, companies or profile ids (leaked: {leaked})")
    check(not re.search(r"[\w.+-]+@[\w-]+\.\w+", blob), f"skills/{skill_id}/ has no email addresses")
    plan_path = dirs[0] / "plan.json"
    steps = json.loads(plan_path.read_text()).get("steps", []) if plan_path.exists() else []
    fields = {"step", "app", "action", "target", "fallback", "verify"}
    check(bool(steps) and all(fields <= set(st) for st in steps),
          f"skills/{skill_id}/plan.json has {len(steps)} steps with the step JSON fields {sorted(fields)}")
    check(any(st.get("irreversible") for st in steps), "plan.json marks the send step irreversible")
    sop = json.loads((dirs[0] / "sop.json").read_text())
    learned = [r for sg in sop["subgoals"] for n in sg["nodes"] for r in n.get("learnedRules", n.get("learned_rules", []))]
    check(any(r.get("valueFrom") == "lead.company" for r in learned),
          f"saved skill keeps the learned rule intact (valueFrom lead.company): {[r.get('valueFrom') for r in learned]}")
    say(f"saved skill {skill_id}: {sum(len(sg['nodes']) for sg in sop['subgoals'])} nodes, learned rules {learned}")

    if args.skip_recall:
        return check

    # ---------------- recall ----------------
    say("recall: open the fresh, reordered workbook")
    excel_open(DEMO / "leads-fresh-reordered.xlsx")
    end = time.monotonic() + 30
    while "scope -> leads-fresh-reordered.xlsx" not in brain_log.read_text():
        if time.monotonic() > end:
            check(False, "brain switched its scope to leads-fresh-reordered.xlsx")
            return check
        await asyncio.sleep(0.5)
    await asyncio.sleep(2)
    before = site_state()
    reh = await asyncio.create_subprocess_exec(sys.executable, "-m", "demo.rehearse", "--workbook",
                                               "leads-fresh-reordered.xlsx", "--leads", "N001",
                                               "--stop-at-search", cwd=ROOT)
    if await reh.wait() != 0:
        check(False, "rehearse N001 exited 0")
        return check
    done2, _seen2 = await run_offer(pet, check, origin="recall", skill_id=skill_id, phase="recall",
                                   answer_rows=set(), timeout=args.run_timeout)
    m = re.search(r"recall: skill (\S+) matched after (\d+) live steps", brain_log.read_text())
    check(bool(m) and m.group(1) == skill_id and int(m.group(2)) <= 3,
          f"recall fired after <= 3 steps ({m.group(0) if m else 'no recall line in the brain log'})")
    after = site_state()
    new2 = {pid for pid, msgs in after.items() if len(msgs) > len(before.get(pid, []))}
    want = {"p-ravi-menon", "p-clara-dubois", "p-oskar-lund", "p-yuki-tanaka"}
    check(new2 == want, f"recall sent to N002-N005 only: {sorted(new2)}")
    check(done2["canSave"] is False, "recall run:done canSave=false (no save prompt)")
    check(done2["verified"] == len(new2), f"recall run:done verified={done2['verified']} == deliveries {len(new2)}")
    st2 = sheet_status("leads-fresh-reordered.xlsx")
    check({k for k, v in st2.items() if v.lower() == "sent"} == {"N002", "N003", "N004", "N005"},
          f"fresh sheet Status: {st2}")
    with contextlib.suppress(TimeoutError):
        extra = await pet.wait_for("skills:decision", 3)  # never sent by the brain; just drain
        say(f"unexpected {extra}")
    return check


async def amain(args) -> int:
    logs = Path(args.logs or tempfile.mkdtemp(prefix="pet-e2e-"))
    logs.mkdir(parents=True, exist_ok=True)
    skills_dir = Path(args.skills_dir) if args.skills_dir else logs / "skills"
    if skills_dir.exists() and not args.skills_dir:
        shutil.rmtree(skills_dir)
    started: list[Proc] = []
    say(f"logs in {logs}")
    try:
        if not port_open(8790):
            started.append(Proc("site", [sys.executable, "-m", "demo.site"], logs / "site.log"))
            wait_port(8790)
        if not port_open(9222):
            started.append(Proc("chrome", [str(DEMO / "chrome.sh")], logs / "chrome.log"))
            wait_port(9222)
        if port_open(8787):
            raise RuntimeError("something already listens on 8787 (a brain?): stop it first")
        excel_close("leads-fresh-reordered.xlsx")
        excel_open(DEMO / "leads.xlsx")
        subprocess.run([sys.executable, "-m", "demo.reset", "--clean"], cwd=ROOT, check=True)
        brain_log = logs / "brain.log"
        started.append(Proc("brain", [sys.executable, "-u", "-m", "brain"], brain_log,
                            env={"PET_SKILLS_DIR": str(skills_dir), "PYTHONUNBUFFERED": "1"}))
        wait_port(8787, 60)
        check = await scenario(args, brain_log, skills_dir)
    finally:
        for p in reversed(started):
            if p.name == "brain" or not args.keep:
                p.stop()
        if not args.no_reset:
            excel_close("leads-fresh-reordered.xlsx")
            subprocess.run([sys.executable, "-m", "demo.reset"], cwd=ROOT)
    failed = [w for ok, w in check.results if not ok]
    say(f"{len(check.results) - len(failed)}/{len(check.results)} checks passed")
    for w in failed:
        say(f"FAILED: {w}")
    say(f"brain log: {logs / 'brain.log'}")
    return 1 if failed else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-recall", action="store_true")
    ap.add_argument("--run-timeout", type=float, default=420)
    ap.add_argument("--logs", help="log dir (default: a new temp dir)")
    ap.add_argument("--skills-dir", help="skill store for the run (default: <logs>/skills)")
    ap.add_argument("--keep", action="store_true", help="leave the site and Chrome running if this started them")
    ap.add_argument("--no-reset", action="store_true", help="do not run demo.reset at the end")
    sys.exit(asyncio.run(amain(ap.parse_args())))


if __name__ == "__main__":
    main()
