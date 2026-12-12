"""The capture stream in Langfuse: everything the sensor sees, as it sees it.

One `capture-stream` trace per batch of observations (same Langfuse session as the pet's
`pet-suggestion` / `run-skill` traces, so the session view shows input next to decisions):

    capture-stream                 span, output = counts by kind/app/actor, origins, time range
    ├─ obs:focus                   event per Observation, input = the observation (camelCase wire
    ├─ obs:text_commit             format, masked by ai.tracing.mask), metadata = app/actor/via
    ├─ source:snapshot             event when the Excel source changes (columns, rows, revision)
    └─ ...

A batch closes after BATCH_MAX events, after BATCH_IDLE_S without events, or when watching stops
or the scope changes, so traces stay readable. No-op when tracing is off or CAPTURE_TRACE=off.
Events are created live (on ingest), so their timestamps are the capture times.

    cap = CaptureStream(user_id)
    cap.start(session_id); cap.add(obs); cap.snapshot(snap); cap.idle(); cap.close("why")
"""

import contextlib
import os
import time
from collections import Counter
from urllib.parse import urlsplit

import ai.llm as llm
from sensor.schema import Observation, SourceSnapshot

ENABLED = llm.TRACING and os.getenv("CAPTURE_TRACE", "on").lower() not in ("off", "0", "false")
BATCH_MAX = int(os.getenv("CAPTURE_BATCH_MAX", "100"))
BATCH_IDLE_S = float(os.getenv("CAPTURE_BATCH_IDLE_S", "30"))
_HEAVY = {"click_crop", "frame_id"}  # image refs: flagged in metadata, not shipped
LOG = os.getenv("CAPTURE_LOG", "on").lower() not in ("off", "0", "false")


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


class CaptureStream:
    def __init__(self, user_id: str | None = None) -> None:
        self.user_id = user_id
        self.session_id: str | None = None
        self._span = None
        self._seq = 0
        self._last = 0.0
        self._counts: dict[str, Counter] = {}
        self._origins: set[str] = set()
        self._first_ts: int | None = None
        self._last_ts: int | None = None
        self._revision: str | None = None
        self.trace_ids: list[str] = []  # every capture-stream trace this process opened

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
                       "batch": len(self.trace_ids) + 1},
            )
        self.trace_ids.append(trace_id)
        log(f"capture-stream batch {len(self.trace_ids)} opened, trace {trace_id}, "
            f"session {self.session_id}")
        self._seq = 0
        self._counts = {"kind": Counter(), "app": Counter(), "actor": Counter()}
        self._origins = set()
        self._first_ts = self._last_ts = None

    def close(self, reason: str = "done") -> None:
        span, self._span = self._span, None
        if span is None:
            return
        with contextlib.suppress(Exception):
            span.update(output={
                "events": self._seq,
                "closed": reason,
                "by_kind": dict(self._counts["kind"]),
                "by_app": dict(self._counts["app"]),
                "by_actor": dict(self._counts["actor"]),
                "origins": sorted(self._origins),
                "first_ts": self._first_ts,
                "last_ts": self._last_ts,
            })
            span.end()
            log(f"capture-stream batch closed ({reason}): {self._seq} events, "
                f"kinds {dict(self._counts['kind'])}, actors {dict(self._counts['actor'])}")

    def idle(self) -> None:
        """Call on every tick: closes the batch after BATCH_IDLE_S without events."""
        if self._span is not None and time.monotonic() - self._last > BATCH_IDLE_S:
            self.close("idle")

    # ---- the stream -------------------------------------------------------------------------
    def _event(self, name: str, **fields) -> None:
        if self._span is None:
            self._open()
        with self._attrs():
            self._span.start_observation(as_type="event", name=name, **fields)
        self._seq += 1
        self._last = time.monotonic()

    def add(self, obs: Observation) -> None:
        """One Observation from the sensor (human or agent). Never raises."""
        if not ENABLED or not self.session_id:
            return
        try:
            wire = obs.model_dump(by_alias=True, exclude_none=True, exclude=_HEAVY)
            meta = {
                "seq": self._seq + 1 if self._span else 1,
                "app": obs.app.name,
                "app_class": obs.app.app_class,
                "actor": obs.actor,
                "via": obs.target.via if obs.target else None,
                "context_id": obs.context_id,
                "origin": _origin(obs.url),
                "has_crop": bool(obs.click_crop or obs.frame_id),
                "record": obs.record_ref,
            }
            self._event(f"obs:{obs.kind}", input=wire, metadata=meta,
                        level="DEBUG" if obs.actor == "agent" else None)
            log(f"#{self._seq} {describe(obs)}")
            self._counts["kind"][obs.kind] += 1
            self._counts["app"][obs.app.name] += 1
            self._counts["actor"][obs.actor] += 1
            if origin := meta["origin"]:
                self._origins.add(origin)
            self._first_ts = self._first_ts or obs.ts
            self._last_ts = obs.ts
            if self._seq >= BATCH_MAX:
                self.close("full")
        except Exception:
            pass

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
