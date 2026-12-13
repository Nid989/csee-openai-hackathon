"""Print the kanban board from tasks/*.md frontmatter, and claim, confirm or release a task.

Run: uv run board.py [@handle]          the board, its checks, open needs for @handle
     uv run board.py audit               the checks with their full file lists
     uv run board.py claim T####         take a task: owner = you, status doing (limit 2)
     uv run board.py confirm T####       say you still work on it (resets its idle time)
     uv run board.py release T####       give it back: owner @unassigned, status next
claim, confirm and release pull, edit the task file, commit only that file and push.

Without an argument the handle comes from `git config hackathon.handle` (set it once).
After `uvx pre-commit install`, the board prints itself after every `git pull`.

Each task file is owned by one person, so the board itself never causes merge conflicts.
With a handle, it also lists the open "Needs from others" lines that mention that handle
(case-insensitive, whole handle only: @ben does not match @benjamin).
Task ids are T + four digits (T0001-T9999); the board sorts them by number.
Open tasks with priority critical get their own lane on top (🚨, rules in AGENTS.md).
The checks (ownership, idle tasks, dead code) live in checks.py; rules in AGENTS.md.
"""

import re
import subprocess
import sys
import time
from pathlib import Path

import checks
from checks import FREE_HOURS, WIP_LIMIT, Task, hours, idle_hours, is_free

LANES = ["doing", "blocked", "next", "done"]
PRIORITY = {"critical": "🚨", "high": "⏫", "medium": "🔼", "low": "🔽"}
LOG_FORMAT = "--format=%x1e%ct%x1f%an%x1f%s"
LOG_DAYS = 30  # older commits do not change any check


def read_task(path: Path) -> tuple[dict, str]:
    return parse_task(path.read_text())


def parse_task(text: str) -> tuple[dict, str]:
    _, front, body = text.split("---", 2)
    meta = {}
    for line in front.strip().splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"')
    return meta, body


def open_needs(body: str) -> list[str]:
    """The open "- [ ] ..." lines under "Needs from others", without the checkbox."""
    needs = body.split("## Needs from others", 1)[-1].split("##", 1)[0]
    return [line[6:] for line in needs.splitlines() if line.startswith("- [ ]")]


def task_number(meta: dict) -> int:
    digits = re.sub(r"\D", "", meta.get("id", ""))
    return int(digits) if digits else 0


def load_tasks() -> list[Task]:
    tasks = [Task(path, *read_task(path)) for path in Path("tasks").glob("T*.md")]
    return sorted(tasks, key=lambda task: task_number(task.meta))


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def git_handle() -> str | None:
    handle = git("config", "hackathon.handle").stdout.strip()
    return "@" + handle.lstrip("@") if handle else None


def git_log() -> str:
    return git("log", "--no-merges", f"--since={LOG_DAYS}.days", "--name-only", LOG_FORMAT).stdout


def findings(tasks: list[Task]) -> list[checks.Finding]:
    progress = Path("PROGRESS.md")
    files = git("ls-files").stdout.splitlines()
    text = progress.read_text() if progress.exists() else ""
    return checks.run(tasks, git_log(), text, files)


def print_board(tasks: list[Task], handle: str | None) -> None:
    critical = [
        t.meta for t in tasks if t.meta.get("priority") == "critical" and t.status != "done"
    ]
    if critical:
        print(f"\n🚨 CRITICAL ({len(critical)}), help here first")
        for m in critical:
            print(f"  {m['id']} [{m.get('status')}] {m['title']}  {m.get('owner', '')}")
    for lane in LANES:
        rows = [t.meta for t in tasks if t.status == lane and t.meta not in critical]
        print(f"\n{lane.upper()} ({len(rows)})")
        for m in rows:
            prio = PRIORITY.get(m.get("priority", ""), " ")
            print(f"  {m['id']} {prio} {m['title']}  {m.get('owner', '')}")


def print_checks(tasks: list[Task], handle: str | None, audit: bool = False) -> None:
    """One line per problem; 👉 marks the lines that name you. audit adds the file lists."""
    found = findings(tasks)
    print(f"\nCHECKS ({len(found)})" + ("" if audit or not found else ", lists: board.py audit"))
    mine = re.compile(re.escape(handle) + r"(?![\w-])", re.IGNORECASE) if handle else None
    for finding in found:
        mark = "👉" if mine and mine.search(finding.line) else " "
        print(f" {mark} {finding.line}")
        for detail in finding.details if audit else ():
            print(f"      {detail}")


def print_needs(tasks: list[Task], handle: str) -> None:
    mentions = re.compile(re.escape(handle) + r"(?![\w-])", re.IGNORECASE)
    print(f"\nOPEN NEEDS FOR {handle}")
    for task in tasks:
        for need in open_needs(task.body):
            if mentions.search(need):
                print(f"  from {task.id} {task.owner}: {need}")


def refusal(action: str, task: Task, handle: str, tasks: list[Task], idle: float) -> str:
    """Why this action on this task is not allowed for handle, or '' if it is."""
    mine = task.owner.lower() == handle.lower()
    if action != "claim":
        return "" if mine else f"{task.id} is owned by {task.owner}, not by {handle}."
    if task.status == "done":
        return f"{task.id} is done."
    if not mine and not is_free(task.owner) and idle < FREE_HOURS:
        return (
            f"{task.id} is owned by {task.owner}, last active {hours(idle)} ago. Ask them,"
            f" or claim it once it is idle {FREE_HOURS} h."
        )
    doing = [
        t.id
        for t in tasks
        if t.status == "doing" and t.owner.lower() == handle.lower() and t.id != task.id
    ]
    if len(doing) >= WIP_LIMIT:
        return (
            f"You already have {len(doing)} tasks in doing ({', '.join(doing)}), limit"
            f" {WIP_LIMIT}. Finish, block or release one first."
        )
    return ""


def set_field(text: str, key: str, value: str) -> str:
    """Replace one frontmatter field (the first line that starts with `key:`)."""
    return re.sub(rf"^{key}:.*$", f"{key}: {value}", text, count=1, flags=re.MULTILINE)


def edit(action: str, task: Task, handle: str, idle: float) -> str:
    """The task file after the action, with a Log line at the end (Log is the last section)."""
    text = task.path.read_text()
    if action == "claim":
        text = set_field(set_field(text, "owner", f'"{handle}"'), "status", "doing")
        taken = not is_free(task.owner) and task.owner.lower() != handle.lower()
        line = f"claimed by {handle}" + (f" from {task.owner} (idle {hours(idle)})" * taken)
    elif action == "release":
        text = set_field(set_field(text, "owner", '"@unassigned"'), "status", "next")
        line = f"released by {handle}"
    else:
        line = f"{handle} confirms: still on it"
    return text.rstrip("\n") + f"\n- {time.strftime('%m-%d %H:%M')} {line}\n"


def act(action: str, task_id: str, handle: str | None) -> int:
    if not handle:
        print("Set your handle once: git config hackathon.handle @your-github-handle")
        return 1
    pulled = git("pull", "--rebase", "--autostash")
    if pulled.returncode:
        print(f"git pull failed, nothing changed:\n{pulled.stderr}")
        return 1
    tasks = load_tasks()
    matches = [t for t in tasks if t.id == task_id]
    if len(matches) != 1:
        print(f"{task_id}: {len(matches)} task files have this id, need exactly one.")
        return 1
    task = matches[0]
    idle = idle_hours(task, checks.parse_log(git_log()), time.time())
    if reason := refusal(action, task, handle, tasks, idle):
        print(reason)
        return 1
    task.path.write_text(edit(action, task, handle, idle))
    for step in (["commit", "-m", f"{task_id}: {action}", "--", str(task.path)], ["push"]):
        result = git(*step)
        if result.returncode:
            print(f"git {step[0]} failed:\n{result.stderr}")
            return 1
    print(f"{task_id}: {action} done and pushed.")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if len(args) == 2 and args[0] in ("claim", "confirm", "release"):
        return act(args[0], args[1].upper(), git_handle())
    audit = args[:1] == ["audit"]
    handle = args[0] if args and not audit else git_handle()
    tasks = load_tasks()
    if not audit:
        print_board(tasks, handle)
    print_checks(tasks, handle, audit)
    if handle and not audit:
        print_needs(tasks, handle)
    return 0


if __name__ == "__main__":
    sys.exit(main())
