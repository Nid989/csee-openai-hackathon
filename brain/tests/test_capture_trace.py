"""T0021: screenshots, mouse trail, pauses and the dataset item of brain/capture_trace.py."""

import contextlib

import pytest

import brain.capture_trace as ct
from sensor.schema import AppRef, Observation, Target

CHROME = AppRef(bundle_id="com.google.Chrome", name="Google Chrome", app_class="browser")


class FakeSpan:
    def __init__(self, sink):
        self.sink, self.output = sink, None

    def start_observation(self, **kw):
        self.sink.append(kw)

    def update(self, **kw):
        self.output = kw.get("output")

    def end(self):
        pass


class FakeClient:
    def __init__(self):
        self.events, self.datasets, self.items = [], [], []

    def start_observation(self, **kw):
        return FakeSpan(self.events)

    def create_dataset(self, **kw):
        self.datasets.append(kw)

    def create_dataset_item(self, **kw):
        self.items.append(kw)


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    ids = iter(f"trace-{i}" for i in range(1, 99))
    monkeypatch.setattr(ct, "ENABLED", True)
    monkeypatch.setattr(ct, "SCREENSHOTS", True)
    monkeypatch.setattr(ct, "MOUSE", True)
    monkeypatch.setattr(ct, "DATASET", "capture-sessions")
    monkeypatch.setattr(ct, "LOG", False)
    monkeypatch.setattr(ct, "_background", lambda fn, *a: fn(*a))
    monkeypatch.setattr(ct.llm, "new_trace_id", lambda seed=None: next(ids))
    monkeypatch.setattr("langfuse.get_client", lambda: fake)
    monkeypatch.setattr(ct.CaptureStream, "_attrs", lambda self: contextlib.nullcontext())
    return fake


def obs(kind="click", actor="human", frame_id=None, oid="o1"):
    return Observation(
        id=oid, ts=1000, session_id="s1", actor=actor, kind=kind, app=CHROME, context_id="tab-1",
        target=Target(role="button", label="Message", via="dom"), frame_id=frame_id,
    )


def stream(cursor=(120, 340), screen=(1512.0, 982.0)):
    cap = ct.CaptureStream("u1", cursor_fn=lambda: cursor, screen=screen)
    cap.start("s1", {"workbook": "leads.xlsx"})
    return cap


def names(client):
    return [e["name"] for e in client.events]


def test_human_observation_carries_the_cursor_and_the_frame_id(client):
    cap = stream()
    cap.add(obs(frame_id="fr-1"))
    event = client.events[0]
    assert event["input"]["cursor"] == {"x": 120, "y": 340}
    assert "frameId" not in event["input"]  # the image is its own event
    assert event["metadata"]["frame_id"] == "fr-1" and event["metadata"]["has_crop"] is True


def test_agent_observation_has_no_cursor(client):
    cap = stream()
    cap.add(obs(actor="agent"))
    assert "cursor" not in client.events[0]["input"]


def test_no_cursor_without_a_live_mouse(client):
    cap = ct.CaptureStream("u1", cursor_fn=None)
    cap.start("s1")
    cap.add(obs())
    assert "cursor" not in client.events[0]["input"]


def test_screenshot_is_a_media_event_joined_by_frame_id(client):
    from langfuse.media import LangfuseMedia

    cap = stream()
    cap.add(obs(frame_id="fr-1"))
    cap.frame("fr-1", b"\xff\xd8jpeg", "image/jpeg")
    shot = client.events[1]
    assert shot["name"] == "screenshot" and shot["metadata"]["frame_id"] == "fr-1"
    assert isinstance(shot["input"]["image"], LangfuseMedia)
    cap.close("test")
    assert client.items[0]["metadata"]["screenshots"] == 1


def test_screenshot_needs_an_open_batch_and_the_switch(client, monkeypatch):
    cap = stream()
    cap.frame("fr-0", b"x")  # no batch yet: a lone screenshot would open a trace of its own
    assert client.events == []
    cap.add(obs())
    monkeypatch.setattr(ct, "SCREENSHOTS", False)
    cap.frame("fr-1", b"x")
    assert names(client) == ["obs:click"] and not cap.wants_frames


def test_full_batch_closes_on_the_next_obs_so_its_screenshot_still_fits(client, monkeypatch):
    monkeypatch.setattr(ct, "BATCH_MAX", 2)
    cap = stream()
    cap.add(obs(oid="a"))
    cap.add(obs(oid="b", frame_id="fr-b"))
    cap.frame("fr-b", b"x")  # arrives after the 2nd obs: still the same batch
    assert len(cap.trace_ids) == 1 and "screenshot" in names(client)
    cap.add(obs(oid="c"))
    assert len(cap.trace_ids) == 2 and len(client.items) == 1


def test_mouse_trail_event_and_bounds(client):
    cap = stream()
    cap.add(obs())
    cap.mouse([[1, 10, 20], [2, 50, 5]])
    trail = client.events[1]
    assert trail["name"] == "mouse:trail" and trail["metadata"]["bbox"] == [10, 5, 50, 20]
    cap.close("test")
    assert client.items[0]["metadata"]["mouse_points"] == 2


def test_dataset_item_per_closed_batch(client):
    cap = stream()
    cap.add(obs(oid="a"))
    cap.add(obs(kind="key_command", oid="b"))
    cap.close("idle")
    assert client.datasets[0]["name"] == "capture-sessions"
    item = client.items[0]
    assert item["dataset_name"] == "capture-sessions"
    assert item["id"] == item["source_trace_id"] == "trace-1"
    assert [o["kind"] for o in item["input"]["observations"]] == ["click", "key_command"]
    assert item["metadata"]["observations"] == 2 and item["metadata"]["by_kind"]["click"] == 1
    cap.close("again")  # closing twice makes no second item
    assert len(client.items) == 1


def test_dataset_item_is_masked_and_skipped_when_empty_or_off(client, monkeypatch):
    cap = stream()
    cap.close("empty")
    assert client.items == []  # no observations, no item
    o = obs(kind="text_commit").model_copy(update={"text": "mail ada@example.com"})
    cap.add(o)
    cap.close("idle")
    assert "ada@example.com" not in str(client.items[0]["input"])
    monkeypatch.setattr(ct, "DATASET", "off")
    cap.add(obs())
    cap.close("idle")
    assert len(client.items) == 1


def test_dataset_failure_never_raises(client, monkeypatch):
    monkeypatch.setattr(client, "create_dataset", lambda **kw: 1 / 0)
    cap = stream()
    cap.add(obs())
    cap.close("idle")  # logs, does not raise


def test_marks_wait_for_a_batch_and_count_pauses(client):
    cap = stream()
    cap.mark("recording:paused", why="x")
    assert client.events == []
    cap.add(obs())
    assert names(client) == ["recording:paused", "obs:click"]  # replayed first: it came first
    cap.mark("recording:resumed", why="y")
    assert names(client)[-1] == "recording:resumed"
    assert cap._extra["pauses"] == 1


class Front:
    def __init__(self):
        self.app = ("com.google.Chrome", "Google Chrome")

    def __call__(self):
        return self.app


def recorder(cap, positions, front=None):
    pos = iter(positions)
    clock = iter(range(1, 999))
    return ct.MouseRecorder(cap, front_fn=front or Front(), cursor_fn=lambda: next(pos),
                            clock=lambda: next(clock))


def test_mouse_recorder_skips_tiny_moves_and_flushes_into_the_open_batch(client):
    cap = stream()
    cap.add(obs())
    rec = recorder(cap, [(10, 10), (11, 11), (40, 10)])
    for _ in range(3):
        rec.sample()
    rec.flush()
    trail = client.events[-1]
    assert trail["name"] == "mouse:trail"
    assert [p[1:] for p in trail["input"]["points"]] == [[10, 10], [40, 10]]
    rec.flush()  # nothing new
    assert names(client).count("mouse:trail") == 1


def test_mouse_points_wait_while_no_batch_is_open(client):
    cap = stream()
    rec = recorder(cap, [(10, 10), (50, 50)])
    rec.sample()
    rec.sample()
    rec.flush()
    assert client.events == []
    cap.add(obs())
    rec.flush()
    assert names(client)[-1] == "mouse:trail"


def test_out_of_scope_app_records_nothing_and_leaves_a_mark_without_its_name(client):
    cap = stream()
    cap.add(obs())
    front = Front()
    rec = recorder(cap, [(10, 10), (90, 90)], front)  # a third read would raise StopIteration
    rec.sample()  # in scope
    front.app = ("com.apple.MobileSMS", "Messages")
    rec.sample()  # paused: the cursor is not even read
    rec.sample()
    front.app = ("com.google.Chrome", "Google Chrome")
    rec.sample()
    rec.flush()
    marks = [e for e in client.events if e["name"].startswith("recording:")]
    assert [m["name"] for m in marks] == ["recording:paused", "recording:resumed"]
    assert "Messages" not in str(client.events)
    points = next(e for e in client.events if e["name"] == "mouse:trail")["input"]["points"]
    assert [p[1:] for p in points] == [[10, 10], [90, 90]]


def test_traced_frame_buffer_reports_every_frame_and_survives_a_bad_callback():
    seen = []
    buf = ct.TracedFrameBuffer(lambda fid, png: seen.append((fid, png)))
    buf.put("a", b"1")
    assert seen == [("a", b"1")] and buf.get("a") == b"1"
    broken = ct.TracedFrameBuffer(lambda *_: 1 / 0)
    broken.put("b", b"2")
    assert broken.get("b") == b"2"


def test_to_jpeg_falls_back_to_the_png(monkeypatch):
    def boom(*a, **k):
        raise OSError("no sips")

    monkeypatch.setattr(ct.subprocess, "run", boom)
    assert ct.to_jpeg(b"png-bytes") == (b"png-bytes", "image/png")


# ---- Apple Accessibility events (sensor/ax.py) -----------------------------------------------


def ax_event(kind="click", label="Send", tree=None):
    from sensor.ax import AXEvent, Node

    return AXEvent(kind=kind, ts=2000, bundle_id="com.google.Chrome", app="Google Chrome", pid=7,
                   node=Node(role="button", label=label, window="Inbox", path=["toolbar:Main"]),
                   cursor=(5, 6) if kind == "click" else None, tree=tree)


def test_ax_event_is_an_ax_kind_event_with_element_metadata(client):
    cap = stream()
    cap.ax(ax_event())
    e = client.events[0]
    assert e["name"] == "ax:click" and e["metadata"]["via"] == "ax"
    assert e["metadata"]["role"] == "button" and e["metadata"]["window"] == "Inbox"
    assert e["input"]["element"]["label"] == "Send" and e["input"]["cursor"] == {"x": 5, "y": 6}


def test_ax_events_open_a_batch_and_land_in_the_dataset_item_without_trees(client):
    cap = stream()
    cap.ax(ax_event())
    cap.ax(ax_event("tree", tree=[{"depth": 0, "role": "window"}]))
    cap.ax(ax_event("focus", label="Search"))
    cap.close("test")
    item = client.items[0]
    assert item["metadata"]["ax_events"] == 3
    assert item["metadata"]["ax_by_kind"] == {"click": 1, "tree": 1, "focus": 1}
    assert [e["kind"] for e in item["input"]["ax_events"]] == ["click", "focus"]
    assert item["input"]["observations"] == []


def test_ax_batch_is_capped_on_its_own(client, monkeypatch):
    monkeypatch.setattr(ct, "AX_BATCH_MAX", 2)
    cap = stream()
    for _ in range(3):
        cap.ax(ax_event())
    assert len(cap.trace_ids) == 2


def test_ax_needs_a_session_and_the_switch(client, monkeypatch):
    cap = ct.CaptureStream("u1")
    cap.ax(ax_event())  # no session yet
    assert client.events == []
    monkeypatch.setattr(ct, "ENABLED", False)
    cap.start("s1")
    cap.ax(ax_event())
    assert client.events == []
