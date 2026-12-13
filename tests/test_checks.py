"""Offline tests for checks.py and the claim rules in board.py. Run: uv run pytest -q"""

from pathlib import Path

import board
import checks
from checks import Commit, Task

NOW = 1_000_000_000.0
HOUR = 3600
TEAM = "| Who | Focus |\n|---|---|\n| @ana (Ana Lee) | x |\n| @ben | y |\n"


def task(n: str, owner: str = "@ana", status: str = "doing", **extra: str) -> Task:
    meta = {"id": f"T{n}", "owner": owner, "status": status, "paths": "[]", **extra}
    return Task(Path(f"tasks/T{n}-x.md"), meta, "")


def commit(hours_ago: float, subject: str, author: str = "Ana Lee", *files: str) -> Commit:
    return Commit(int(NOW - hours_ago * HOUR), author, subject, files)


def lines(findings: list[checks.Finding]) -> str:
    return "\n".join(f.line for f in findings)


def test_parse_log_and_team():
    log = "\x1e100\x1fAna Lee\x1fT0001: start\n\ntasks/T0001-x.md\n\x1e90\x1fBen\x1fwip\n"
    assert checks.parse_log(log) == [
        Commit(100, "Ana Lee", "T0001: start", ("tasks/T0001-x.md",)),
        Commit(90, "Ben", "wip", ()),
    ]
    people = checks.parse_team(TEAM)
    assert people["ana lee"] == people["ana"] == people["@ana"] == "@ana"
    assert people["ben"] == "@ben" and "who" not in people


def test_ownership_duplicates_unknown_owner_wip_and_idle():
    tasks = [
        task("0001"),
        task("0001"),
        task("0002"),
        task("0003", owner="@zed", status="done"),
        task("0004", owner="@ben"),
        task("0005", owner="@unassigned"),
    ]
    commits = [commit(1, "T0002: work"), commit(5, "T0001: start"), commit(20, "T0004: start")]
    out = lines(checks.ownership(tasks, commits, checks.parse_team(TEAM), NOW))
    assert "T0001 is the id of 2 task files" in out and "to T0006" in out
    assert "T0003 owner @zed is not in PROGRESS.md" in out
    assert "@ana has 3 tasks in doing (T0001, T0001, T0002), limit 2" in out
    assert "@ana idle: T0001 5 h, T0001 5 h (" in out  # reminded, not free yet
    assert "@ben idle: T0004 20 h 🆓" in out
    assert "T0002" not in out.split("limit 2")[1]  # active an hour ago
    assert "T0005" not in out  # unowned tasks are never idle


def test_contributors_need_a_team_entry_an_open_task_and_task_ids():
    tasks = [task("0001", owner="@ana")]
    commits = [
        commit(1, "T0001: work"),
        commit(2, "fix typo"),
        commit(3, "more", "Ben"),
        commit(4, "x", "Stranger"),
        commit(30, "old, outside the window", "Ghost"),
    ]
    out = lines(checks.contributors(tasks, commits, checks.parse_team(TEAM), NOW))
    assert "git author 'Stranger' is not in PROGRESS.md" in out
    assert "@ben committed in the last 24 h but owns no open task" in out
    assert "@ana: 1 commits" in out and "@ben: 1 commits" in out
    assert "Ghost" not in out and "@ana committed" not in out


def test_dead_code_missing_paths_orphans_and_variants(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tasks = [
        task("0001", paths="[app/, gone.py]  # + call points in x.py"),
        task("0002", owner="@ben", paths="[lib/tool_v2.py]", keep="[lib/tool_v2.py]"),
    ]
    files = ["app/a.py", "app/old_a.py", "lib/b.ts", "lib/tool_v2.py", "ai/llm.py", "README.md"]
    found = checks.dead_code(tasks, files)
    out = lines(found)
    assert "T0001 @ana owns gone.py, which does not exist" in out
    assert "x.py" not in out  # the comment after # is not a path
    orphans = next(f for f in found if "belong to no task" in f.line)
    assert orphans.details == ("lib/b.ts",)  # ai/ is shared, README is not code
    variants = next(f for f in found if "second version" in f.line)
    assert variants.details == ("app/old_a.py  @ana",)  # tool_v2 is kept on purpose


def test_claim_rules():
    active = task("0001", owner="@ben")
    mine = [task("0002", owner="@ana"), task("0003", owner="@ana")]
    assert "owned by @ben, last active 1 h" in board.refusal("claim", active, "@ana", [], 1)
    assert board.refusal("claim", active, "@ana", [], 13) == ""  # idle 12 h: free to take
    assert "limit 2" in board.refusal("claim", task("0004", owner="@team"), "@Ana", mine, 0)
    assert board.refusal("confirm", active, "@ana", [], 0).startswith("T0001 is owned by @ben")
    assert board.refusal("release", active, "@BEN", [], 0) == ""


def test_claim_edits_owner_status_and_log(tmp_path):
    path = tmp_path / "T0001-x.md"
    path.write_text('---\nid: T0001\nowner: "@ben"\nstatus: next\n---\n## Log\n- 09:00 created\n')
    text = board.edit("claim", Task(path, *board.read_task(path)), "@ana", 20)
    assert 'owner: "@ana"' in text and "status: doing" in text
    assert text.rstrip().endswith("claimed by @ana from @ben (idle 20 h)")
