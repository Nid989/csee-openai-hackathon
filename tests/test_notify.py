"""Offline tests for notify.py: what a push posts to the team chat. Run: uv run pytest -q"""

import subprocess
import sys

import notify

TASK = """---
id: T0007
title: Upload flow
owner: "{owner}"
status: {status}
priority: {priority}
paths: []
---
## Needs from others
{needs}
## For others
"""


def task(status, needs, priority="high", owner="@ana"):
    return TASK.format(status=status, needs=needs, priority=priority, owner=owner)


def test_task_changes_posts_only_what_someone_must_act_on():
    old = task("next", "- [ ] T0002 @ben: API shape")
    new = task("doing", "- [ ] T0002 @ben: API shape\n- [ ] T0003 @cy: login")
    assert notify.task_changes(old, new) == ["needs: T0003 @cy: login"]
    assert notify.task_changes(new, new) == []
    assert notify.task_changes(None, task("next", "")) == []
    assert notify.task_changes(new, task("done", "")) == ["✅ is done, read its For others"]
    assert notify.task_changes(new, task("blocked", "")) == ["is blocked, can someone help?"]


def test_critical_task_posts_alarm_once_and_marks_its_needs():
    new = task("doing", "- [ ] T0002 @ben: fix the API", priority="critical")
    assert notify.task_changes(task("doing", ""), new) == [
        "🚨 is critical, help here first",
        "🚨 needs: T0002 @ben: fix the API",
    ]
    assert notify.task_changes(
        new, task("blocked", "- [ ] T0002 @ben: fix the API", "critical")
    ) == ["🚨 is blocked, can someone help?"]
    assert notify.task_changes(new, task("done", "", "critical")) == [
        "✅ is done, read its For others"
    ]


def test_new_owner_gets_the_open_lines_again():
    old = task("next", "- [ ] T0002 @ben: API shape", owner="@unassigned")
    new = task("doing", "- [ ] T0002 @ben: API shape")
    assert notify.task_changes(old, new) == ["needs: T0002 @ben: API shape"]


def test_message_is_one_work_package_with_bold_handles():
    meta, _ = notify.parse_task(task("doing", ""))
    text = notify.render(notify.header(meta), ["needs: T0002 @ben: API shape"])
    assert text == (
        "@everyone **T0007 · Upload flow** · **@ana** · run git pull\n"
        "- needs: T0002 **@ben**: API shape"
    )
    assert "🔥" not in text


def test_need_names_the_current_owner_of_the_task_it_waits_on(tmp_path, monkeypatch):
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "T0002-api.md").write_text(
        task("doing", "", owner="@cy").replace("T0007", "T0002")
    )
    monkeypatch.chdir(tmp_path)
    owners = notify.owners()
    assert owners == {"T0002": "@cy"}
    lines = ["🚨 needs: T0002 @ben: API shape", "needs: T0009 @dan: login"]
    assert notify.render("head", lines, owners).splitlines()[1:] == [
        "- 🚨 needs: T0002 **@cy**: API shape",  # @ben typed it when he owned T0002
        "- needs: T0009 **@dan**: login",  # unknown task: keep the typed handle
    ]


def run_push(tmp_path, monkeypatch, versions, actor=""):
    """Commit each task version in turn and run notify.py on every step; returns stdout chunks."""

    def git(*args):
        cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args]
        return subprocess.run(cmd, cwd=tmp_path, check=True, capture_output=True, text=True)

    git("init", "-q")
    (tmp_path / "tasks").mkdir()
    path = tmp_path / "tasks" / "T0007-upload.md"
    monkeypatch.chdir(tmp_path)
    if actor:
        monkeypatch.setenv("GITHUB_ACTOR", actor)
    else:
        monkeypatch.delenv("GITHUB_ACTOR", raising=False)  # CI sets it
    before = notify.EMPTY_TREE
    for text in versions:
        path.write_text(text)
        git("add", ".")
        git("commit", "-qm", "step")
        after = git("rev-parse", "HEAD").stdout.strip()
        monkeypatch.setattr(sys, "argv", ["notify.py", before, after])
        notify.main()
        before = after


def test_push_prints_changes_without_webhook(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    run_push(tmp_path, monkeypatch, [task("next", ""), task("doing", "- [ ] T0002 @ben: API")])
    out = capsys.readouterr().out
    assert (
        "@everyone **T0007 · Upload flow** · **@ana** · run git pull\n- needs: T0002 **@ben**: API"
        in out
    )
    assert "doing" not in out


def test_message_names_the_github_user_who_pushed(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    run_push(tmp_path, monkeypatch, [task("doing", "- [ ] T0002 @ben: API")], actor="octocat")
    out = capsys.readouterr().out
    assert "**T0007 · Upload flow** · **@ana** · pushed by octocat · run git pull" in out


def test_ticked_need_leaves_its_message_and_empty_message_goes(tmp_path, monkeypatch):
    calls = []

    def fake(method, url, payload=None):
        calls.append((method, url.removeprefix("https://hook"), payload and payload["content"]))
        return {"id": str(len(calls))} if method == "POST" else {}

    monkeypatch.setattr(notify, "discord", fake)
    monkeypatch.setattr(notify, "STATE", tmp_path / "state.json")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://hook")
    two = "- [ ] T0002 @ben: API\n- [ ] T0003 @cy: login"
    run_push(
        tmp_path,
        monkeypatch,
        [
            task("doing", two),
            task("doing", "- [x] T0002 @ben: API\n- [ ] T0003 @cy: login"),
            task("doing", "- [x] T0002 @ben: API\n- [x] T0003 @cy: login"),
        ],
    )
    head = "@everyone **T0007 · Upload flow** · **@ana** · run git pull\n"
    assert calls == [
        (
            "POST",
            "?wait=true",
            head + "- needs: T0002 **@ben**: API\n" + "- needs: T0003 **@cy**: login",
        ),
        ("PATCH", "/messages/1", head + "- needs: T0003 **@cy**: login"),
        ("DELETE", "/messages/1", None),
    ]
    assert notify.load_state() == []


def test_claimed_task_replaces_the_unassigned_message(tmp_path, monkeypatch):
    calls = []

    def fake(method, url, payload=None):
        calls.append((method, url.removeprefix("https://hook")))
        return {"id": str(len(calls))} if method == "POST" else {}

    monkeypatch.setattr(notify, "discord", fake)
    monkeypatch.setattr(notify, "STATE", tmp_path / "state.json")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://hook")
    need = "- [ ] T0002 @ben: API"
    run_push(tmp_path, monkeypatch, [task("next", need, owner="@unassigned"), task("doing", need)])
    assert calls == [("POST", "?wait=true"), ("DELETE", "/messages/1"), ("POST", "?wait=true")]
    assert [m["owner"] for m in notify.load_state()] == ["@ana"]


def test_test_post_names_who_triggered_it_and_deletes_itself(monkeypatch):
    calls = []

    def fake(method, url, payload=None):
        calls.append((method, url.removeprefix("https://hook"), payload))
        return {"id": "9"} if method == "POST" else {}

    monkeypatch.setattr(notify, "discord", fake)
    monkeypatch.setattr(notify.time, "sleep", lambda seconds: calls.append(("sleep", seconds)))
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://hook")
    monkeypatch.setenv("GITHUB_ACTOR", "octocat")
    monkeypatch.setattr(sys, "argv", ["notify.py", "--test"])
    notify.main()
    post, sleep, delete = calls
    assert post[2]["content"].startswith("**Test** · triggered by octocat\n")
    assert post[2]["allowed_mentions"] == {"parse": []}
    assert sleep == ("sleep", notify.TEST_SECONDS)
    assert delete == ("DELETE", "/messages/9", None)


def test_done_message_says_what_was_finished():
    old = task("doing", "") + "## Log\n- 01:00 claimed\n"
    log = "## Log\n- 01:00 claimed\n- 09:00 done: upload works, 5 tests\n"
    new = task("done", "") + log
    assert notify.task_changes(old, new) == [
        "✅ is done, read its For others\n  - 09:00 done: upload works, 5 tests"
    ]
    goal = task("doing", "").replace("## Needs", "## Goal\nUsers upload a file.\n\n## Needs")
    assert notify.task_changes(goal, goal.replace("doing", "done")) == [
        "✅ is done, read its For others\n  - Users upload a file."
    ]
    assert notify.key(notify.task_changes(old, new)[0]) == "✅ is done, read its For others"
    assert notify.render("head", notify.task_changes(old, new)).endswith(
        "- ✅ is done, read its For others\n  - 09:00 done: upload works, 5 tests"
    )
