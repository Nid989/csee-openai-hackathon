"""Learning Mode frames (T0016 WP-1): one image of the target window per human action.

    buffer = FrameBuffer()                          # in memory, last 10 min, never on disk
    recorder = FrameRecorder(buffer)
    sensor = Sensor(scope, recorder.wrap(emit), session_id)   # the one call point

`wrap` forwards every observation at once. For a human click / submit / commit / copy it sets
`frame_id` and grabs the app's front window in a background thread, so the sensor never waits.
Rules (PLAN_Reconciled_V2 §7): only the window of the observed in-scope app, never the full
desktop; nothing for agent actions or password fields; frames never leave the machine while
learning (review/refine.py sends a few key frames after Stop).

Needs the macOS Screen Recording permission for the process that runs the brain (the terminal).
Without it `grab_window` returns None and Learning Mode keeps working on events only.
"""

from __future__ import annotations

import base64
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.mining import is_password_observation
from sensor.schema import Observation

FRAME_KINDS = {"click", "submit", "text_commit", "copy"}
TTL_S = 600  # keep the last 10 minutes
MAX_FRAMES = 400  # hard cap, ~400 x 0.3 MB
MAX_PX = 1280  # longest side, enough for the model and ~1.1k image tokens


class FrameBuffer:
    """Thread-safe ring of PNG frames, keyed by frame_id, dropped after `ttl_s`."""

    def __init__(self, ttl_s: float = TTL_S, max_frames: int = MAX_FRAMES, clock=time.monotonic):
        self._ttl = ttl_s
        self._max = max_frames
        self._clock = clock
        self._frames: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, frame_id: str, png: bytes) -> None:
        with self._lock:
            self._frames[frame_id] = (self._clock(), png)
            self._prune()

    def get(self, frame_id: str | None) -> bytes | None:
        if not frame_id:
            return None
        with self._lock:
            self._prune()
            item = self._frames.get(frame_id)
            return item[1] if item else None

    def clear(self) -> None:
        with self._lock:
            self._frames.clear()

    def __len__(self) -> int:
        with self._lock:
            self._prune()
            return len(self._frames)

    def _prune(self) -> None:
        cutoff = self._clock() - self._ttl
        while self._frames and (
            len(self._frames) > self._max or next(iter(self._frames.values()))[0] < cutoff
        ):
            self._frames.popitem(last=False)


def _front_window_id(bundle_id: str) -> int | None:
    """The frontmost normal window of the app with `bundle_id` (CGWindowList is front to back)."""
    import Quartz
    from AppKit import NSRunningApplication

    apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id)
    pids = {a.processIdentifier() for a in apps}
    if not pids:
        return None
    opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    for w in Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []:
        if w.get("kCGWindowOwnerPID") in pids and w.get("kCGWindowLayer") == 0:
            return int(w["kCGWindowNumber"])
    return None


def grab_window(bundle_id: str) -> bytes | None:
    """PNG of the app's front window, longest side <= MAX_PX. None without permission or window."""
    import Quartz

    if not Quartz.CGPreflightScreenCaptureAccess():
        return None
    wid = _front_window_id(bundle_id)
    if wid is None:
        return None
    with tempfile.TemporaryDirectory(prefix="pet-frame-") as tmp:
        path = Path(tmp) / "f.png"
        # -x no sound, -o no shadow, -l one window only
        cmd = ["screencapture", "-x", "-o", "-l", str(wid), "-t", "png", str(path)]
        if subprocess.run(cmd, capture_output=True, timeout=5).returncode != 0:
            return None
        subprocess.run(["sips", "-Z", str(MAX_PX), str(path)], capture_output=True, timeout=5)
        return path.read_bytes() if path.exists() else None


def thumbnail_url(png: bytes, px: int = 320) -> str | None:
    """A small JPEG data URL for the pet's review card (longest side `px`)."""
    with tempfile.TemporaryDirectory(prefix="pet-thumb-") as tmp:
        src, dst = Path(tmp) / "f.png", Path(tmp) / "t.jpg"
        src.write_bytes(png)
        cmd = ["sips", "-Z", str(px), "-s", "format", "jpeg", str(src), "--out", str(dst)]
        if subprocess.run(cmd, capture_output=True, timeout=5).returncode != 0 or not dst.exists():
            return None
        return "data:image/jpeg;base64," + base64.b64encode(dst.read_bytes()).decode()


LEARN_BUNDLE_IDS = {"com.google.Chrome", "com.microsoft.Excel"}
PET_BUNDLE_IDS = {"com.github.Electron"}  # the pet runs as dev Electron; clicking it never pauses


def learning_paused(
    frontmost: tuple[str, str] | None, allowed: set[str] | frozenset[str] | None = None
) -> bool:
    """True when an app outside the allowlist is in front: nothing is recorded then.
    allowed: the user's allowlist (T0021, brain/home.py), else LEARN_BUNDLE_IDS."""
    if not frontmost:
        return False
    return frontmost[0] not in (LEARN_BUNDLE_IDS if allowed is None else allowed) | PET_BUNDLE_IDS


class FrameRecorder:
    """Wraps the sensor's emit callback and records one frame per wanted observation."""

    def __init__(
        self,
        buffer: FrameBuffer,
        grab: Callable[[str], bytes | None] = grab_window,
        run: Callable[[Callable[[], None]], Any] | None = None,
    ):
        self.buffer = buffer
        self._grab = grab
        self._pool = None if run else ThreadPoolExecutor(max_workers=1, thread_name_prefix="frames")
        self._run = run or self._pool.submit

    @staticmethod
    def wanted(obs: Observation) -> bool:
        return obs.actor == "human" and obs.kind in FRAME_KINDS and not is_password_observation(obs)

    def wrap(self, emit: Callable[[Observation], Any]) -> Callable[[Observation], Any]:
        def emit_with_frame(obs: Observation) -> Any:
            if self.wanted(obs):
                frame_id = f"fr-{uuid4().hex[:10]}"
                obs = obs.model_copy(update={"frame_id": frame_id})
                self._run(lambda: self._capture(frame_id, obs.app.bundle_id))
            return emit(obs)

        return emit_with_frame

    def _capture(self, frame_id: str, bundle_id: str) -> None:
        try:
            png = self._grab(bundle_id)
        except Exception:  # a failed grab never breaks learning; events still flow
            return
        if png:
            self.buffer.put(frame_id, png)
