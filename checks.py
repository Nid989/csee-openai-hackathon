"""Team health checks that board.py prints: ownership, work in progress, idle tasks, dead code.

Why: building code is a one-off payment, keeping it is a subscription. Code nobody owns, a task
nobody works on and a second version of the same tool all cost attention later. These checks
name the problem and the person who decides. Rules in AGENTS.md → Ownership and Cost of ownership.

Pure functions over task files, the git log and `git ls-files`, so tests need no repo.
Activity of a task = its newest commit that changes its task file or names its id in the subject.
The team is the Team table of PROGRESS.md (`| @handle (Git Name) | ...`).
"""

import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

WIP_LIMIT = 2  # tasks in doing per owner: finish before you start the next one
REMIND_HOURS = 4  # an owned open task idle this long: its owner confirms or releases it
FREE_HOURS = 12  # idle this long: anyone may claim it
RECENT_HOURS = 24  # window for commits without a task and authors without an open task
FREE_OWNERS = {"", "@team", "@unassigned"}
SHARED = ("ai/", "board.py", "checks.py", "notify.py", "dev.py", "smoke.py", "setup.sh")
IGNORED = ("use cases/",)  # generated sample data, like ruff's extend-exclude
CODE = re.compile(r"\.(py|ts|tsx|js|mjs|sh)$")
VARIANT = re.compile(
    r"(^|[/_.-])(prototype|proto|old|copy|backup|bak|legacy|tmp|draft|deprecated|unused|v\d+)"
    r"([/_.-]|$)",
    re.IGNORECASE,
)
TASK_ID = re.compile(r"\bT\d{4}\b")
TEAM_ROW = re.compile(r"^\|\s*(@[\w-]+)\s*(?:\(([^)]*)\))?")


class Task(NamedTuple):
    path: Path
    meta: dict
    body: str

    @property
    def id(self) -> str:
        return self.meta.get("id", "")

    @property
    def owner(self) -> str:
        return self.meta.get("owner", "")

    @property
    def status(self) -> str:
        return self.meta.get("status", "")


class Commit(NamedTuple):
    time: int
    author: str
    subject: str
    files: tuple[str, ...]


class Finding(NamedTuple):
    line: str  # one line for the board
    details: tuple[str, ...] = ()  # the full list, printed by `board.py audit`


def parse_log(text: str) -> list[Commit]:
    """Output of `git log --name-only --format=%x1e%ct%x1f%an%x1f%s`, newest first."""
    commits = []
    for chunk in text.split("\x1e")[1:]:
        head, *files = chunk.split("\n")
        when, author, subject = head.split("\x1f", 2)
        commits.append(Commit(int(when), author, subject, tuple(f for f in files if f)))
    return commits


def parse_team(progress: str) -> dict[str, str]:
    """Team table of PROGRESS.md: lowercase handle, handle without @ or git name -> handle."""
    people = {}
    for line in progress.splitlines():
        if match := TEAM_ROW.match(line):
            handle, name = match.group(1), match.group(2) or ""
            for alias in (handle, handle[1:], name):
                if alias:
                    people[alias.strip().lower()] = handle
    return people


def task_paths(meta: dict, field: str = "paths") -> list[str]:
    """A task's `paths` (or `keep`) list, without the trailing # comment."""
    value = meta.get(field, "").split("#", 1)[0].strip().strip("[]")
    return [p.strip().strip("\"'") for p in value.split(",") if p.strip()]


def owns(spec: str, file: str) -> bool:
    return file == spec or file.startswith(spec.rstrip("/") + "/")


def is_free(owner: str) -> bool:
    return owner.lower() in FREE_OWNERS


def idle_hours(task: Task, commits: list[Commit], now: float) -> float:
    """Hours since the task's newest commit; no commit in the log counts as idle forever."""
    file = task.path.as_posix()
    named = re.compile(rf"\b{re.escape(task.id)}\b") if task.id else None
    for commit in commits:
        if file in commit.files or (named and named.search(commit.subject)):
            return (now - commit.time) / 3600
    return float("inf")


def hours(value: float) -> str:
    if value == float("inf"):
        return "long"
    if value < 1:
        return "<1 h"
    return f"{value:.0f} h" if value < 48 else f"{value / 24:.0f} d"


def next_free_id(tasks: list[Task]) -> int:
    return max((int(t.id[1:]) for t in tasks if TASK_ID.fullmatch(t.id)), default=0) + 1


def ownership(tasks: list[Task], commits: list[Commit], people: dict, now: float) -> list[Finding]:
    """Duplicate ids, unknown owners, too much work in progress, idle owned tasks."""
    findings = []
    free_id = next_free_id(tasks)
    by_id = defaultdict(list)
    for task in tasks:
        by_id[task.id].append(task)
    for task_id, group in by_id.items():
        if len(group) > 1:
            names = ", ".join(t.path.name for t in group)
            line = f"{task_id} is the id of {len(group)} task files ({names}): renumber the newer"
            findings.append(Finding(f"{line} to T{free_id:04d}"))
            free_id += 1
    for task in tasks:
        if not is_free(task.owner) and task.owner.lower() not in people:
            line = f"{task.id} owner {task.owner} is not in PROGRESS.md → Team"
            findings.append(Finding(f"{line}: a typo or a second handle?"))
    doing = defaultdict(list)
    for task in tasks:
        if task.status == "doing" and not is_free(task.owner):
            doing[task.owner.lower()].append(task)
    for group in doing.values():
        if len(group) > WIP_LIMIT:
            ids = ", ".join(t.id for t in group)
            line = f"{group[0].owner} has {len(group)} tasks in doing ({ids}), limit {WIP_LIMIT}"
            findings.append(Finding(f"{line}: finish or release one"))
    idle = defaultdict(list)  # owner -> "T0016 25 h 🆓" per idle open task
    for task in tasks:
        if task.status == "done" or is_free(task.owner):
            continue
        quiet = idle_hours(task, commits, now)
        if quiet >= REMIND_HOURS:
            free = " 🆓" if quiet >= FREE_HOURS else ""
            idle[task.owner].append(f"{task.id} {hours(quiet)}{free}")
    for owner, items in idle.items():
        line = f"{owner} idle: {', '.join(items)} (🆓 anyone may claim)."
        findings.append(Finding(f"{line} Still on it: board.py confirm T####, else release"))
    return findings


def contributors(
    tasks: list[Task], commits: list[Commit], people: dict, now: float
) -> list[Finding]:
    """Recent authors outside the team or without an open task, and commits that name no task."""
    findings = []
    recent = [c for c in commits if now - c.time < RECENT_HOURS * 3600]
    owners = {t.owner.lower() for t in tasks if t.status != "done"}
    for author in sorted({c.author for c in recent}):
        handle = people.get(author.lower())
        if not handle:
            line = f"git author '{author}' is not in PROGRESS.md → Team"
            findings.append(Finding(f"{line}: add '| @handle ({author}) |'"))
        elif handle.lower() not in owners:
            line = f"{handle} committed in the last {RECENT_HOURS} h but owns no open task"
            findings.append(Finding(f"{line}: claim or create the task for that work"))
    untagged = Counter(
        people.get(c.author.lower(), c.author) for c in recent if not TASK_ID.search(c.subject)
    )
    for who, count in sorted(untagged.items()):
        line = f"{who}: {count} commits in the last {RECENT_HOURS} h name no task"
        findings.append(Finding(f"{line} (start the message with T####:)"))
    return findings


def owner_of(file: str, tasks: list[Task]) -> str:
    """The owner of the most specific path that covers the file, else 'nobody'."""
    best = max(
        ((len(spec), t.owner) for t in tasks for spec in task_paths(t.meta) if owns(spec, file)),
        default=(0, "nobody"),
    )
    return best[1]


def dead_code(tasks: list[Task], files: list[str]) -> list[Finding]:
    """Owned paths that are gone, code no task owns, files that look like a second version."""
    findings = []
    existing = set(files)
    for task in tasks:
        for spec in task_paths(task.meta):
            if not any(owns(spec, f) for f in existing) and not Path(spec).exists():
                line = f"{task.id} {task.owner} owns {spec}, which does not exist"
                findings.append(Finding(f"{line}: drop it from paths"))
    files = [f for f in files if not f.startswith(IGNORED)]
    specs = [spec for t in tasks for spec in task_paths(t.meta)]
    orphans = [
        f
        for f in files
        if CODE.search(f) and not f.startswith(SHARED) and not any(owns(s, f) for s in specs)
    ]
    if orphans:
        line = f"{len(orphans)} code files belong to no task: add them to the paths of the task"
        findings.append(Finding(f"{line} that made them, or delete them", tuple(orphans)))
    kept = [spec for t in tasks for spec in task_paths(t.meta, "keep")]
    variants = [
        f"{f}  {owner_of(f, tasks)}"
        for f in files
        if VARIANT.search(f) and not any(owns(k, f) for k in kept)
    ]
    if variants:
        line = f"{len(variants)} files look like an old or second version (v2, prototype, copy)"
        line += ": the owner keeps one current version, deletes the rest or lists it under keep"
        findings.append(Finding(line, tuple(variants)))
    return findings


def run(
    tasks: list[Task], log: str, progress: str, files: list[str], now: float | None = None
) -> list[Finding]:
    now = time.time() if now is None else now
    commits = parse_log(log)
    people = parse_team(progress)
    return (
        ownership(tasks, commits, people, now)
        + contributors(tasks, commits, people, now)
        + dead_code(tasks, files)
    )
