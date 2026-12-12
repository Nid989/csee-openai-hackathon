"""Offline tests for T0016 WP-1: sensor/frames.py (frame buffer and recorder)."""

import struct
import sys
import zlib

import pytest

from sensor.frames import FrameBuffer, FrameRecorder, learning_paused, thumbnail_url
from sensor.schema import AppRef, Observation, Target

CHROME = AppRef(bundle_id="com.google.Chrome", name="Google Chrome", app_class="browser")


def obs(kind="click", actor="human", role="button", label="Message", text=None):
    return Observation(
        id=f"o-{kind}-{label}",
        ts=1,
        session_id="s1",
        actor=actor,
        kind=kind,
        app=CHROME,
        context_id="tab-1",
        target=Target(role=role, label=label, via="dom"),
        text=text,
    )


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def recorder(png=b"PNG"):
    grabbed: list[str] = []

    def grab(bundle_id):
        grabbed.append(bundle_id)
        return png

    rec = FrameRecorder(FrameBuffer(), grab=grab, run=lambda f: f())  # synchronous for tests
    return rec, grabbed


def test_buffer_drops_old_frames_and_keeps_the_cap():
    clock = Clock()
    buf = FrameBuffer(ttl_s=10, max_frames=2, clock=clock)
    buf.put("a", b"1")
    clock.t = 5
    buf.put("b", b"2")
    buf.put("c", b"3")  # cap 2: "a" goes
    assert buf.get("a") is None and buf.get("b") == b"2"
    clock.t = 16  # "b" and "c" are older than 10 s
    assert len(buf) == 0
    assert buf.get(None) is None


def test_human_click_gets_a_frame_and_is_forwarded_at_once():
    rec, grabbed = recorder()
    seen: list[Observation] = []
    rec.wrap(seen.append)(obs())
    assert len(seen) == 1 and seen[0].frame_id
    assert grabbed == ["com.google.Chrome"]
    assert rec.buffer.get(seen[0].frame_id) == b"PNG"


def test_no_frame_for_agent_password_or_other_kinds():
    rec, grabbed = recorder()
    seen: list[Observation] = []
    emit = rec.wrap(seen.append)
    emit(obs(actor="agent"))
    emit(obs(role="password", label="Password"))
    emit(obs(kind="text_commit", text="[REDACTED]"))
    emit(obs(kind="focus"))
    emit(obs(kind="navigate"))
    assert grabbed == []
    assert all(o.frame_id is None for o in seen) and len(seen) == 5


def test_failed_grab_keeps_events_flowing():
    def boom(_):
        raise RuntimeError("no permission")

    rec = FrameRecorder(FrameBuffer(), grab=boom, run=lambda f: f())
    seen: list[Observation] = []
    rec.wrap(seen.append)(obs())
    assert len(seen) == 1 and len(rec.buffer) == 0


def test_wrap_returns_the_emit_result_for_async_emitters():
    rec, _ = recorder()
    assert rec.wrap(lambda o: "awaitable")(obs()) == "awaitable"


def test_paused_only_for_apps_outside_the_allowlist():
    assert learning_paused(("com.apple.mail", "Mail")) is True
    assert learning_paused(("com.google.Chrome", "Google Chrome")) is False
    assert learning_paused(("com.microsoft.Excel", "Microsoft Excel")) is False
    assert learning_paused(("com.github.Electron", "Pet")) is False  # clicking the pet
    assert learning_paused(None) is False


def tiny_png(w=40, h=20):
    raw = b"".join(b"\x00" + b"\x80\x80\x80" * w for _ in range(h))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


@pytest.mark.skipif(sys.platform != "darwin", reason="sips is macOS only")
def test_thumbnail_is_a_jpeg_data_url():
    url = thumbnail_url(tiny_png())
    assert url and url.startswith("data:image/jpeg;base64,")
