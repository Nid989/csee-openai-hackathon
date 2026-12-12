"""Post task changes to the team's Discord channel after a push. Run by the notify workflow.

Usage: python3 notify.py <before-sha> <after-sha>    (or: python3 notify.py --test)
Posts only what someone must act on, one message per task (work package), to keep the channel quiet:
- a new open need (someone waits for a teammate),
- a task that became blocked (its owner needs help),
- a task that became done (dependents can pull and read its "For others"), as one short line:
  who pushed it and what got solved (first sentence of its Goal, else the Log line of the push),
- a task that became critical (🚨 lane: help there first, rules in AGENTS.md).
Needs and blocks of a critical task carry 🚨.
Starting a task, new tasks and code-only pushes stay silent. A push alone notifies nobody on
GitHub, so this is the "please pull" message, sent for you.

Cleanup: a line that is no longer true (need ticked or removed, task no longer blocked or
critical) leaves its message, and an empty message is deleted. A new owner (a claimed task)
gets the task's open lines posted again under their handle; the old messages go.
The webhook cannot read the channel, so the ids of posted messages live in STATE, which the
workflow restores and saves through the Actions cache. A lost state only leaves old messages.
Every message starts with @everyone, so the whole team gets a ping. Edits never ping again.
The header names the GitHub user whose push triggered the message (GITHUB_ACTOR, set by Actions).
A need "T#### @handle: ..." shows the current owner of T####, not the handle typed when it was
written, so a claimed or handed-over task never pings its old owner.
--test (the workflow's manual run) posts one line that names who triggered it, pings nobody
and deletes itself after TEST_SECONDS, so smoke tests leave nothing in the channel.
Target: repo secret DISCORD_WEBHOOK_URL. Not set: the messages are only printed to the Actions log.
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from board import open_needs, parse_task

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
STATE = Path(os.getenv("NOTIFY_STATE", ".notify-state.json"))
CRITICAL = "🚨 "  # marks the alarm, and the needs and blocks of a critical task
HANDLE = re.compile(r"@[\w-]+")
NEED = re.compile(r"^((?:🚨 )?needs: (T\d{4}) )(@[\w-]+)")
PING = "@everyone "
TEST_SECONDS = 60  # a --test post deletes itself after this long
DONE = "✅ done"
SOLVED_CHARS = 120  # the "what got solved" part of a done line is cut to this length


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout


def section(body: str, name: str) -> list[str]:
    """The non-empty lines of one "## name" section of a task body, without a leading "- "."""
    if f"## {name}" not in body:
        return []
    text = body.split(f"## {name}", 1)[1].split("\n## ", 1)[0]
    return [line.strip().removeprefix("- ") for line in text.splitlines() if line.strip()]


def solved(old_body: str, body: str) -> str:
    """What a done task solved, short: its Goal's first sentence, else the newest Log line added."""
    known = set(section(old_body, "Log"))
    added = [line for line in section(body, "Log") if line not in known]
    text = (section(body, "Goal") or added[-1:] or [""])[0].split(". ", 1)[0]
    return text if len(text) <= SOLVED_CHARS else text[: SOLVED_CHARS - 1] + "…"


def task_changes(old: str | None, new: str, actor: str = "") -> list[str]:
    """One line per new open need, and per switch to blocked, done or critical, old to new.

    A new owner counts as a new task, so its open lines are posted again under the new handle.
    """
    meta, body = parse_task(new)
    old_meta, old_body = parse_task(old) if old else ({}, "")
    if old_meta.get("owner") != meta.get("owner"):
        old_meta, old_body = {}, ""
    status = meta.get("status", "")
    critical = meta.get("priority") == "critical" and status != "done"
    was_critical = old_meta.get("priority") == "critical" and old_meta.get("status") != "done"
    mark = CRITICAL if critical else ""
    lines = []
    if critical and not was_critical:
        lines.append(f"{CRITICAL}is critical, help here first")
    if status == "blocked" and old_meta.get("status") != "blocked":
        lines.append(f"{mark}is blocked, can someone help?")
    if status == "done" and old_meta.get("status") != "done":
        by = f" by {actor}" if actor else ""
        lines.append(f"{DONE}{by}: {solved(old_body, body)}".removesuffix(": "))
    known = set(open_needs(old_body))
    lines += [f"{mark}needs: {need}" for need in open_needs(body) if need not in known]
    return lines


def key(line: str) -> str:
    """A line without its 🚨 (a done line: without who and what), so it stays the same line."""
    return DONE if line.startswith(DONE) else line.removeprefix(CRITICAL)


def still_true(new: str) -> set[str]:
    """Keys of every line that is true for this version of the task."""
    return {key(line) for line in task_changes(None, new)}


def header(meta: dict, actor: str = "") -> str:
    task = f"{meta.get('id', '?')} · {meta.get('title', '')}"
    by = f" · pushed by {actor}" if actor else ""
    return f"**{task}** · {meta.get('owner', '')}{by} · run git pull"


def owners() -> dict[str, str]:
    """Task id -> current owner handle, from the checked-out tasks/ folder."""
    meta = [parse_task(path.read_text())[0] for path in Path("tasks").glob("T*.md")]
    return {m["id"]: m["owner"] for m in meta if m.get("id") and m.get("owner")}


def current_owner(line: str, owners: dict[str, str]) -> str:
    """Swap the typed handle of a need for the owner its task has now; unknown task: keep it."""
    return NEED.sub(lambda m: m.group(1) + owners.get(m.group(2), m.group(3)), line)


def highlight(text: str) -> str:
    """Bold every @handle, so people spot their name at a glance (Discord markdown)."""
    return HANDLE.sub(lambda m: f"**{m.group()}**", text)


def render(head: str, lines: list[str], owners: dict[str, str] | None = None) -> str:
    shown = [current_owner(line, owners or {}) for line in lines]
    text = PING + highlight(head) + "\n" + "\n".join(f"- {highlight(line)}" for line in shown)
    return text[:1900]


def base_commit(before: str, after: str) -> str:
    """The push's old tip; its parent after a force push; the empty tree on a first push."""
    for candidate in (before, f"{after}~1"):
        if git("rev-parse", "--verify", "--quiet", f"{candidate}^{{commit}}").strip():
            return candidate
    return EMPTY_TREE


def changed_tasks(before: str, after: str) -> list[tuple[str | None, str]]:
    """(old text or None, new text) of every task file the push added or changed."""
    base = base_commit(before, after)
    changed = git("diff", "--name-only", "--diff-filter=AM", base, after, "--", "tasks/")
    tasks = []
    for path in sorted(changed.split()):
        if not path.startswith("tasks/T") or not path.endswith(".md"):
            continue
        old = git("show", f"{base}:{path}") if base != EMPTY_TREE else ""
        tasks.append((old or None, git("show", f"{after}:{path}")))
    return tasks


def discord(method: str, url: str, payload: dict | None = None) -> dict:
    """One webhook call; waits once on a rate limit. Returns Discord's JSON answer, {} for none."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method,
        headers={"Content-Type": "application/json", "User-Agent": "hackathon-notify"},
    )
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                body = response.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 2:
                raise
            time.sleep(float(json.loads(error.read() or b"{}").get("retry_after", 1)))
    return {}


def cleanup(state: list[dict], meta: dict, true_now: set[str], url: str, owners: dict) -> None:
    """Take the lines that are no longer true out of this task's messages; delete empty ones."""
    for message in [m for m in state if m["task"] == meta.get("id")]:
        same_owner = message["owner"] == meta.get("owner")
        keep = [line for line in message["lines"] if same_owner and key(line) in true_now]
        if keep == message["lines"]:
            continue
        message["lines"] = keep
        target = f"{url}/messages/{message['id']}"
        try:
            if keep:
                discord("PATCH", target, {"content": render(message["header"], keep, owners)})
            else:
                discord("DELETE", target)
                state.remove(message)
        except urllib.error.HTTPError as error:
            print(f"Could not update message {message['id']}: HTTP {error.code}")
            if error.code == 404:  # deleted by hand
                state.remove(message)


def load_state() -> list[dict]:
    return json.loads(STATE.read_text()) if STATE.exists() else []


def main() -> None:
    url = os.getenv("DISCORD_WEBHOOK_URL")
    test = sys.argv[1:] == ["--test"]
    if test:
        by = os.getenv("GITHUB_ACTOR") or "someone"
        note = f"the notify bot can post here, this line deletes itself in {TEST_SECONDS} s"
        posts = [(f"**Test** · triggered by {by}", [note], {})]
        tasks = []
    else:
        tasks = changed_tasks(sys.argv[1], sys.argv[2])
        posts = []
    state = load_state() if url else []
    owner_of = owners()
    try:
        for old, new in tasks:
            meta, _ = parse_task(new)
            if url:
                cleanup(state, meta, still_true(new), url, owner_of)
            if lines := task_changes(old, new, os.getenv("GITHUB_ACTOR", "")):
                posts.append((header(meta, os.getenv("GITHUB_ACTOR", "")), lines, meta))
        if not posts:
            print("Nothing to act on, nothing to post.")
        for head, lines, meta in posts:
            text = render(head, lines, owner_of)
            if test:  # a test pings nobody
                text = text.removeprefix(PING)
            print(text)
            if not url:
                continue
            pings = [] if test else ["everyone"]
            payload = {"content": text, "allowed_mentions": {"parse": pings}}
            answer = discord("POST", f"{url}?wait=true", payload)
            if test:
                time.sleep(TEST_SECONDS)
                discord("DELETE", f"{url}/messages/{answer['id']}")
            if meta:
                message = {"id": answer["id"], "task": meta.get("id"), "owner": meta.get("owner")}
                state.append(message | {"header": head, "lines": lines})
    finally:
        if url:
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    if not url:
        print("DISCORD_WEBHOOK_URL is not set, posted nothing.")


if __name__ == "__main__":
    main()
