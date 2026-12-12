"""The capture stream in Langfuse: everything the sensor sees, as it sees it.

One `capture-stream` trace per batch of observations (same Langfuse session as the pet's
`pet-suggestion` / `run-skill` traces, so the session view shows input next to decisions):

    capture-stream                 span, output = counts by kind/app/actor, origins, time range
    ├─ obs:focus                   event per Observation, input = the observation (camelCase wire
    ├─ obs:text_commit             format, masked by ai.tracing.mask), metadata = app/actor/via
    ├─ source:snapshot             event when the Excel source changes (columns, rows, revision)
    ├─ ax:<kind>                   Apple Accessibility events (sensor/ax.py): focus, click, value,
    │                              selection, window, menu, app, and ax:tree (window snapshot);
    │                              input = element role/label/path/window/frame, never content
    └─ ...

Beyond the observations, one batch also carries what the sensor does not emit as an event:

    ├─ screenshot                  window image of an in-scope app per click (LangfuseMedia, JPEG),
    │                              metadata.frame_id joins it to its obs:* event
    ├─ mouse:trail                 cursor points [ts, x, y] (global screen points, top-left origin),
    │                              flushed every MOUSE_FLUSH_S; each human obs also gets `cursor`
    └─ recording:paused / :resumed an out-of-scope app came to the front: nothing is recorded

When a batch closes it also becomes an item of the Langfuse dataset CAPTURE_DATASET (default
`capture-sessions`): input = the observations, source_trace_id = the batch trace.

A batch closes after BATCH_MAX observations, after BATCH_IDLE_S without one, or when watching
stops or the scope changes, so traces stay readable. No-op when tracing is off or
CAPTURE_TRACE=off. Switches: CAPTURE_SCREENSHOTS, CAPTURE_MOUSE, CAPTURE_DATASET=off.
Events are created live (on ingest), so their timestamps are the capture times.

    cap = CaptureStream(user_id)
    cap.start(session_id); cap.add(obs); cap.snapshot(snap); cap.idle(); cap.close("why")
    cap.frame(frame_id, jpeg); cap.mouse(points); cap.mark("recording:paused")
    cap.ax(ax_event)
"""

import asyncio
import contextlib
import os
import subprocess
import tempfile
import time
from collections import Counter, deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import ai.llm as llm
from sensor.ax import AXEvent
from sensor.frames import FrameBuffer, learning_paused
from sensor.schema import Observation, SourceSnapshot


def _on(name: str, default: str = "on") -> bool:
    return os.getenv(name, default).lower() not in ("off", "0", "false", "")


ENABLED = llm.TRACING and _on("CAPTURE_TRACE")
SCREENSHOTS = _on("CAPTURE_SCREENSHOTS")
MOUSE = _on("CAPTURE_MOUSE")
DATASET = os.getenv("CAPTURE_DATASET", "capture-sessions")  # "off" = no dataset items
BATCH_MAX = int(os.getenv("CAPTURE_BATCH_MAX", "100"))  # observations per batch
BATCH_IDLE_S = float(os.getenv("CAPTURE_BATCH_IDLE_S", "30"))
AX_BATCH_MAX = int(os.getenv("CAPTURE_AX_BATCH_MAX", "400"))  # AX events per batch
AX_DATASET_MAX = 300  # AX events (trees excluded) that go into one dataset item
MOUSE_HZ = float(os.getenv("CAPTURE_MOUSE_HZ", "5"))
MOUSE_FLUSH_S = float(os.getenv("CAPTURE_MOUSE_FLUSH_S", "2"))
MOUSE_MIN_PX = 3  # smaller moves are not recorded
MOUSE_KEEP = 600  # points kept while no batch is open (about two minutes of movement)
FRAME_PX = 1280  # longest side of a screenshot in Langfuse
_HEAVY = {"click_crop", "frame_id"}  # image refs: not in the event input, see `screenshot` events
LOG = _on("CAPTURE_LOG")
_background = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capture").submit


def log(msg: str) -> None:
    """Print what goes to Langfuse (already masked), so the terminal shows the same stream."""
    if LOG:
        print(f"[langfuse] {msg}", flush=True)


def _short(value, n: int = 60) -> str:
    text = str(llm.mask(data=value)).replace("\n", " ")
    return text if len(text) <= n else text[: n - 1] + "…"


def describe(obs: Observation) -> str:
    """One line per observation: kind, actor, app, target, text, origin (masked)."""
    parts = [f"obs:{obs.kind}", obs.actor, obs.app.name]
    if obs.target:
        label = f' "{_short(obs.target.label, 40)}"' if obs.target.label else ""
        parts.append(f"{obs.target.role}{label} via {obs.target.via}")
    if obs.key:
        parts.append(f"key={obs.key}")
    if obs.text:
        parts.append(f'text="{_short(obs.text)}"')
    if obs.record_ref:
        parts.append(f"record={obs.record_ref.get('record_id')}/{obs.record_ref.get('field')}")
    if origin := _origin(obs.url):
        parts.append(origin)
    if obs.outcome:
        parts.append(f"outcome={obs.outcome.get('state')}")
    return " · ".join(parts)


def _origin(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.netloc else None


def cursor_position() -> tuple[int, int] | None:
    """Mouse position in global screen points (origin top-left). Needs no permission."""
    try:
        import Quartz

        p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
        return round(p.x), round(p.y)
    except Exception:
        return None


def to_jpeg(png: bytes, px: int = FRAME_PX, quality: int = 70) -> tuple[bytes, str]:
    """A smaller JPEG of a frame for Langfuse (about 5x smaller than the PNG). On any failure the
    PNG is returned unchanged. Blocking (sips): call it from a worker thread, not the event loop."""
    with contextlib.suppress(Exception), tempfile.TemporaryDirectory(prefix="pet-cap-") as tmp:
        src, dst = Path(tmp) / "f.png", Path(tmp) / "f.jpg"
        src.write_bytes(png)
        cmd = ["sips", "-Z", str(px), "-s", "format", "jpeg", "-s", "formatOptions", str(quality),
               str(src), "--out", str(dst)]
        if subprocess.run(cmd, capture_output=True, timeout=5).returncode == 0 and dst.exists():
            return dst.read_bytes(), "image/jpeg"
    return png, "image/png"


class TracedFrameBuffer(FrameBuffer):
    """The T0016 frame buffer, plus a callback for every new frame (runs on the grab thread)."""

    def __init__(self, on_frame: Callable[[str, bytes], None] | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.on_frame = on_frame

    def put(self, frame_id: str, png: bytes) -> None:
        super().put(frame_id, png)
        if self.on_frame:
            with contextlib.suppress(Exception):
                self.on_frame(frame_id, png)


class CaptureStream:
    def __init__(
        self,
        user_id: str | None = None,
        cursor_fn: Callable[[], tuple[int, int] | None] | None = None,
        screen: tuple[float, float] | None = None,
    ) -> None:
        self.user_id = user_id
        self.cursor_fn = cursor_fn  # live sensor only: replays and tests have no real mouse
        self.screen = screen
        self.session_id: str | None = None
        self._span = None
        self._trace_id: str | None = None
        self._seq = 0  # events in the batch (all kinds)
        self._obs = 0  # observations in the batch: they decide when a batch is full
        self._last = 0.0
        self._counts: dict[str, Counter] = {}
        self._extra: Counter = Counter()  # screenshots, mouse_points, marks
        self._wire: list[dict] = []  # the batch's observations, for the dataset item
        self._ax: list[dict] = []  # the batch's AX events (no trees), for the dataset item
        self._ax_n = 0
        self._marks: list[tuple[str, dict]] = []  # pauses seen while no batch was open
        self._origins: set[str] = set()
        self._first_ts: int | None = None
        self._last_ts: int | None = None
        self._revision: str | None = None
        self._dataset_ready = False
        self.trace_ids: list[str] = []  # every capture-stream trace this process opened

    @property
    def is_open(self) -> bool:
        return self._span is not None

    @property
    def wants_frames(self) -> bool:
        return ENABLED and SCREENSHOTS and bool(self.session_id)

    # ---- lifecycle --------------------------------------------------------------------------
    def start(self, session_id: str, scope: dict | None = None) -> None:
        self.close("new session")
        if not ENABLED:
            log("capture stream not sent: " + ("CAPTURE_TRACE=off" if llm.TRACING
                                               else "tracing off (no LANGFUSE_SECRET_KEY)"))
        self.session_id = session_id
        self._scope = scope
        self._revision = None

    def _attrs(self):
        if not ENABLED:
            return contextlib.nullcontext()
        from langfuse import propagate_attributes

        return propagate_attributes(
            session_id=self.session_id,
            user_id=self.user_id,
            trace_name="capture-stream",
            tags=["capture"],
        )

    def _open(self) -> None:
        trace_id = llm.new_trace_id()
        from langfuse import get_client

        with self._attrs():
            self._span = get_client().start_observation(
                name="capture-stream",
                trace_context={"trace_id": trace_id},
                input={"session": self.session_id, "scope": getattr(self, "_scope", None),
                       "screen": list(self.screen) if self.screen else None,
                       "batch": len(self.trace_ids) + 1,
                       "records": {"screenshots": self.wants_frames,
                                   "mouse": MOUSE and bool(self.cursor_fn)}},
            )
        self._trace_id = trace_id
        self.trace_ids.append(trace_id)
        log(f"capture-stream batch {len(self.trace_ids)} opened, trace {trace_id}, "
            f"session {self.session_id}")
        self._seq = self._obs = 0
        self._last = time.monotonic()
        self._counts = {k: Counter() for k in ("kind", "app", "actor", "ax_kind", "ax_role")}
        self._extra = Counter()
        self._wire = []
        self._ax = []
        self._ax_n = 0
        self._origins = set()
        self._first_ts = self._last_ts = None
        marks, self._marks = self._marks, []
        for name, fields in marks:
            self._event(name, input=fields)
            self._extra["pauses"] += name.endswith(":paused")

    def close(self, reason: str = "done") -> None:
        span, self._span = self._span, None
        if span is None:
            return
        trace_id = self._trace_id
        with contextlib.suppress(Exception):
            span.update(output={
                "events": self._seq,
                "observations": self._obs,
                "closed": reason,
                "by_kind": dict(self._counts["kind"]),
                "by_app": dict(self._counts["app"]),
                "by_actor": dict(self._counts["actor"]),
                "screenshots": self._extra["screenshots"],
                "mouse_points": self._extra["mouse_points"],
                "pauses": self._extra["pauses"],
                "ax_events": self._ax_n,
                "ax_by_kind": dict(self._counts["ax_kind"]),
                "ax_top_roles": dict(self._counts["ax_role"].most_common(8)),
                "origins": sorted(self._origins),
                "first_ts": self._first_ts,
                "last_ts": self._last_ts,
            })
            span.end()
            log(f"capture-stream batch closed ({reason}): {self._obs} observations, "
                f"kinds {dict(self._counts['kind'])}, actors {dict(self._counts['actor'])}, "
                f"{self._extra['screenshots']} screenshots, "
                f"{self._extra['mouse_points']} mouse points, {self._ax_n} AX events")
        self._dataset_item(trace_id, reason)

    def idle(self) -> None:
        """Call on every tick: closes the batch after BATCH_IDLE_S without observations."""
        if self._span is not None and time.monotonic() - self._last > BATCH_IDLE_S:
            self.close("idle")

    # ---- the stream -------------------------------------------------------------------------
    def _event(self, name: str, **fields) -> None:
        if self._span is None:
            self._open()
        with self._attrs():
            self._span.start_observation(as_type="event", name=name, **fields)
        self._seq += 1

    def add(self, obs: Observation) -> None:
        """One Observation from the sensor (human or agent). Never raises."""
        if not ENABLED or not self.session_id:
            return
        try:
            if self._obs >= BATCH_MAX:  # checked here, so the screenshot of the last obs still fits
                self.close("full")
            wire = obs.model_dump(by_alias=True, exclude_none=True, exclude=_HEAVY)
            cursor = self._cursor() if obs.actor == "human" else None
            if cursor:
                wire["cursor"] = cursor
            meta = {
                "seq": self._seq + 1,
                "app": obs.app.name,
                "app_class": obs.app.app_class,
                "actor": obs.actor,
                "via": obs.target.via if obs.target else None,
                "context_id": obs.context_id,
                "origin": _origin(obs.url),
                "has_crop": bool(obs.click_crop or obs.frame_id),
                "frame_id": obs.frame_id,
                "record": obs.record_ref,
            }
            self._event(f"obs:{obs.kind}", input=wire, metadata=meta,
                        level="DEBUG" if obs.actor == "agent" else None)
            self._last = time.monotonic()
            self._obs += 1
            self._wire.append(wire)
            log(f"#{self._seq} {describe(obs)}" + (f" · cursor {cursor['x']},{cursor['y']}"
                                                    if cursor else ""))
            self._counts["kind"][obs.kind] += 1
            self._counts["app"][obs.app.name] += 1
            self._counts["actor"][obs.actor] += 1
            if origin := meta["origin"]:
                self._origins.add(origin)
            self._first_ts = self._first_ts or obs.ts
            self._last_ts = obs.ts
        except Exception:
            pass

    def ax(self, ev: AXEvent) -> None:
        """One Apple Accessibility event (sensor/ax.py). Never raises. Own cap per batch."""
        if not ENABLED or not self.session_id:
            return
        try:
            if self._span is not None and self._ax_n >= AX_BATCH_MAX:
                self.close("full")
            wire = ev.wire()
            node = ev.node
            self._event(
                f"ax:{ev.kind}", input=wire,
                metadata={
                    "seq": self._seq + 1, "app": ev.app, "bundle_id": ev.bundle_id,
                    "role": node.role if node else None,
                    "label": node.label if node else None,
                    "window": node.window if node else None,
                    "notification": ev.notification, "via": "ax",
                })
            self._last = time.monotonic()
            self._ax_n += 1
            self._counts["ax_kind"][ev.kind] += 1
            if node:
                self._counts["ax_role"][node.role] += 1
            if ev.kind != "tree":
                self._ax.append(wire)
            self._first_ts = self._first_ts or ev.ts
            self._last_ts = ev.ts
            what = f'{node.role} "{_short(node.label, 40)}"' if node and node.label else (
                node.role if node else "")
            log(f"#{self._seq} ax:{ev.kind} · {ev.app} · {what}"
                + (f" · {len(ev.tree)} nodes" if ev.tree else ""))
        except Exception:
            pass

    def _cursor(self) -> dict | None:
        """Where the mouse is right now (a human observation is emitted within ms of the action)."""
        if not (MOUSE and self.cursor_fn):
            return None
        pos = self.cursor_fn()
        return {"x": pos[0], "y": pos[1]} if pos else None

    def frame(self, frame_id: str, image: bytes, content_type: str = "image/jpeg") -> None:
        """Window screenshot of an in-scope app for the batch that is open (the obs it belongs to
        was just added). Sent as Langfuse media; metadata.frame_id joins it to its obs event."""
        if not (self.wants_frames and self._span is not None):
            return
        try:
            from langfuse.media import LangfuseMedia

            media = LangfuseMedia(content_bytes=image, content_type=content_type)
            self._event("screenshot", input={"image": media}, metadata={
                "frame_id": frame_id, "bytes": len(image), "content_type": content_type})
            self._extra["screenshots"] += 1
            log(f"#{self._seq} screenshot {frame_id} · {len(image) // 1024} KB")
        except Exception:
            pass

    def mouse(self, points: list[list[int]]) -> None:
        """Cursor points [ts_ms, x, y] of the last seconds, for the batch that is open."""
        if not (ENABLED and self.session_id and self._span is not None and points):
            return
        with contextlib.suppress(Exception):
            xs, ys = [p[1] for p in points], [p[2] for p in points]
            self._event("mouse:trail", input={"points": points}, metadata={
                "n": len(points), "from_ts": points[0][0], "to_ts": points[-1][0],
                "bbox": [min(xs), min(ys), max(xs), max(ys)]})
            self._extra["mouse_points"] += len(points)

    def mark(self, name: str, **fields) -> None:
        """A state change of the recording itself, e.g. recording:paused. Kept until a batch is
        open, so the gap before the next observation is explained."""
        if not (ENABLED and self.session_id):
            return
        fields["ts"] = int(time.time() * 1000)
        if self._span is None:
            self._marks = [*self._marks, (name, fields)][-20:]
            return
        with contextlib.suppress(Exception):
            self._event(name, input=fields)
            self._extra["pauses"] += name.endswith(":paused")
        log(f"#{self._seq} {name}")

    def snapshot(self, snap: SourceSnapshot | None) -> None:
        """The data source the brain reads (Excel). Logged only when its revision changes."""
        if not ENABLED or not self.session_id or snap is None or snap.revision == self._revision:
            return
        self._revision = snap.revision
        with contextlib.suppress(Exception):
            self._event(
                "source:snapshot",
                input={"source": snap.source_id, "revision": snap.revision},
                output={"columns": snap.columns, "rows": len(snap.records),
                        "statuses": dict(Counter(r.status or "" for r in snap.records))},
            )
            log(f"#{self._seq} source:snapshot {snap.source_id} rev {snap.revision}: "
                f"{len(snap.records)} rows, columns {snap.columns}")

    # ---- dataset ----------------------------------------------------------------------------
    def _dataset_item(self, trace_id: str | None, reason: str) -> None:
        """A closed batch with observations becomes one item of the Langfuse dataset (background
        thread: a blocking HTTP call). id = trace id, so a retry overwrites, not duplicates."""
        if not (ENABLED and trace_id and (self._wire or self._ax)):
            return
        if DATASET.lower() in ("off", "0", "false", ""):
            return
        scope = getattr(self, "_scope", None)
        item = {
            "input": llm.mask(data={
                "session": self.session_id, "scope": scope,
                "screen": list(self.screen) if self.screen else None,
                "observations": self._wire,
                "ax_events": self._ax[:AX_DATASET_MAX],
            }),
            "metadata": {
                "session_id": self.session_id, "trace_id": trace_id, "closed": reason,
                "observations": self._obs, "ax_events": self._ax_n,
                "ax_by_kind": dict(self._counts["ax_kind"]),
                "screenshots": self._extra["screenshots"],
                "mouse_points": self._extra["mouse_points"],
                "by_kind": dict(self._counts["kind"]), "by_app": dict(self._counts["app"]),
                "origins": sorted(self._origins),
            },
        }
        _background(self._send_item, trace_id, item)

    def _send_item(self, trace_id: str, item: dict) -> None:
        try:
            from langfuse import get_client

            client = get_client()
            if not self._dataset_ready:
                client.create_dataset(
                    name=DATASET, description="What the pet recorded: one item per capture batch")
                self._dataset_ready = True
            client.create_dataset_item(dataset_name=DATASET, id=trace_id, source_trace_id=trace_id,
                                       **item)
            log(f"dataset {DATASET}: item {trace_id} ({item['metadata']['observations']} obs)")
        except Exception as err:
            log(f"dataset item failed: {err!r}")


class MouseRecorder:
    """Samples the cursor at MOUSE_HZ while an in-scope app is in front and hands the moves to the
    capture stream every MOUSE_FLUSH_S. In front: any other app = nothing recorded, and a
    recording:paused / :resumed mark says so (without naming the app)."""

    def __init__(
        self,
        cap: CaptureStream,
        front_fn: Callable[[], tuple[str, str] | None] | None = None,
        cursor_fn: Callable[[], tuple[int, int] | None] = cursor_position,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cap = cap
        self._front_fn = front_fn
        self._cursor = cursor_fn
        self._clock = clock
        self._points: deque[list[int]] = deque(maxlen=MOUSE_KEEP)
        self._last: tuple[int, int] | None = None
        self._paused: bool | None = None

    def _front(self):
        if self._front_fn:
            return self._front_fn()
        from sensor.observer import get_frontmost_app

        return get_frontmost_app()

    def sample(self) -> None:
        paused = learning_paused(self._front())
        if paused != self._paused:
            if self._paused is not None:
                self.cap.mark("recording:paused" if paused else "recording:resumed",
                              why="out-of-scope app in front" if paused else "in-scope app back")
            self._paused, self._last = paused, None
        if paused:
            return
        pos = self._cursor()
        if pos is None:
            return
        last = self._last
        if last and max(abs(pos[0] - last[0]), abs(pos[1] - last[1])) < MOUSE_MIN_PX:
            return
        self._last = pos
        self._points.append([int(self._clock() * 1000), pos[0], pos[1]])

    def flush(self) -> None:
        """Send the points to the open batch. Without one they stay (bounded) for the next."""
        if self._points and self.cap.is_open:
            points, self._points = list(self._points), deque(maxlen=MOUSE_KEEP)
            self.cap.mouse(points)

    async def run(self) -> None:
        next_flush = time.monotonic() + MOUSE_FLUSH_S
        while True:
            with contextlib.suppress(Exception):
                self.sample()
                if time.monotonic() >= next_flush:
                    self.flush()
                    next_flush = time.monotonic() + MOUSE_FLUSH_S
            await asyncio.sleep(1 / MOUSE_HZ)
