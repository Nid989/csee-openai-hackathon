"""The pet backend: WebSocket ws://127.0.0.1:8787/pet (app/src/shared/protocol.ts), the sensor,
the detector tick, the LLM steps and the executor run, in one asyncio process.

    uv run python -m brain

Env: PET_TOKEN (require ?token=), PET_PORT (8787), PET_FEEDBACK_PORT (8788, POST /feedback),
PET_WORKBOOK (leads.xlsx), PET_SHEET, PET_ORIGINS (comma separated, default :8790 :8791 :8793),
PET_REPLAY (fixture .jsonl instead of the live sensor), PET_FAKE_EXECUTOR=1 (simulated run),
BRAIN_LLM=off (template fallbacks even with an API key), PET_WS_ORIGINS (extra allowed WebSocket
Origin headers; the pet's file:// page and Origin-less clients always pass, a web page does not),
PET_MUTE_S (brain/gate.py, "Not now" default), PET_PARK_TIMEOUT_S (executor/run.py).
"""

import asyncio
import contextlib
import json
import os
import re
import time
import uuid
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from rapidfuzz import fuzz
from websockets.asyncio.server import ServerConnection, serve

import ai.llm as llm
from ai import guard
from brain import writer
from brain.capture_trace import (
    CaptureStream,
    MouseRecorder,
    TracedFrameBuffer,
    cursor_position,
    to_jpeg,
)
from brain.capture_trace import log as capture_log
from brain.forecast_live import LiveForecast
from brain.gate import Decision, Watcher
from brain.home import PET_SECONDS_PER_ROW, Allowlist, Recorder, Stats
from brain.home import routines as saved_routines
from brain.mining import RoutineCandidate, Session, token_app
from brain.mining_trace import MiningTrace
from brain.plan import RoutinePlan, build_plan, sop_to_plan
from brain.recipe_live import RecipeWatch
from brain.schema import Candidate, Preflight, Progress, Question, RunPlan, RunReport, Sop
from brain.skills import SkillStore, add_rule_to_sop, pick_skill
from brain.step_shots import offer_shots  # T0031
from executor.erp_run import (
    ERP_STEPS,
    ErpBookRun,
    detect_erp_origin,
    erp_sop,
    prepare_erp_preflight,
)
from review.digest import digest_session
from review.mine import mine_routine_candidates
from review.refine import key_frames, refine_candidate
from review.sop import draft_review_sop, save_review_candidate
from sensor.ax import AXEvent, AXSensor, to_observation
from sensor.frames import FrameRecorder, grab_window, thumbnail_url
from sensor.notes import NOTES_BUNDLE_ID, NotesSource, is_notes_source
from sensor.notes import PREFIX as NOTES_PREFIX
from sensor.pdf import PREFIX as PDF_PREFIX  # T0024
from sensor.pdf import PREVIEW_BUNDLE_ID, PdfSource, is_pdf_source
from sensor.schema import Observation, Scope, SourceRecord, SourceSnapshot

TICK_S = 0.25
SNAPSHOT_EVERY_S = 3.0
HR_WORKBOOK = "applicants.xlsx"  # T0033: its routine belongs to brain/forecast_live.py
USER_ID = "demo-user"
AX_FEED_MINER = os.getenv("AX_FEED_MINER", "off").lower() in ("on", "1", "true")
CHOICE_SCORE = {"accept": "do_all", "not_now": "not_now", "never": "never"}
GATE_SPANS_PER_TRACE = 12
ROOT_SPANS: dict[str, str] = {}  # pet-suggestion trace id -> its root span id (parent of `gate`)
REVIEW_THUMBS = 6  # Learning Mode (T0016): thumbnails per routine on the review card


def edit_ratio(original: dict[str, str], final: dict[str, str]) -> tuple[bool, float]:
    """(edited, ratio): did the user change a draft, and how much of an edited draft changed
    (0 = untouched, 1 = rewritten; mean over the edited drafts)."""
    edited = [rid for rid, t in final.items() if original.get(rid, t) != t]
    if not edited:
        return False, 0.0
    changed = sum(100 - fuzz.ratio(original[r], final[r]) for r in edited) / 100
    return True, round(changed / len(edited), 3)


def run_scores(report: RunReport, planned: int) -> dict[str, float | bool]:
    """Code scores of one run, from the executor's report (no LLM)."""
    failed = bool(report.failed_ids or report.unknown_ids) or any(
        r.get("ok") is False for r in report.results
    )
    sent = len(report.verified_ids)
    planned = max(planned, sent + len(report.failed_ids) + len(report.unknown_ids))
    scores: dict[str, float | bool] = {"executor_step_failed": failed}
    if planned:
        scores["run_success_rate"] = round(sent / planned, 3)
    return scores


def log(msg: str) -> None:
    print(f"[brain] {msg}", flush=True)


def window_shot(bundle: str) -> str | None:
    """T0030: the app's front window as a small JPEG data URL, for the HR offer's step cards."""
    png = grab_window(bundle)
    return thumbnail_url(png, 480) if png else None


def now_ms() -> int:
    return int(time.time() * 1000)


def screen_size() -> tuple[float, float]:
    try:
        from AppKit import NSScreen

        size = NSScreen.mainScreen().frame().size
        return float(size.width), float(size.height)
    except Exception:
        return 1512.0, 982.0


# ---- default adapters (fail soft when sensor/ or executor/ are not built yet) -----------------


def default_sensor(scope: Scope, emit: Callable[[Observation], None], session_id: str):
    try:
        from sensor.api import Sensor

        return Sensor(scope, emit, session_id)
    except Exception as err:
        log(f"sensor not available ({err!r}); watching produces no events (try PET_REPLAY=...)")
        return None


def default_snapshot(scope: Scope) -> SourceSnapshot | None:
    if not scope.workbook:
        return None
    if is_notes_source(scope.workbook):  # T0018: an Apple Notes folder as the record source
        try:
            return NotesSource(scope.workbook).snapshot()
        except Exception as err:
            log(f"no notes snapshot ({err!r})")
            return None
    if is_pdf_source(scope.workbook):  # T0024: a folder of invoice PDFs as the record source
        try:
            return PdfSource(scope.workbook).snapshot()
        except Exception as err:
            log(f"no pdf snapshot ({err!r})")
            return None
    try:
        from sensor.api import ExcelSource

        return ExcelSource(scope.workbook, scope.sheet).snapshot()
    except Exception as err:
        snap = openpyxl_snapshot(scope)
        if snap is None and _NO_SNAPSHOT.get("why") != repr(err):  # once per reason, not on every tick
            _NO_SNAPSHOT["why"] = repr(err)
            log(f"no sheet snapshot ({err!r})")
        return snap


_NO_SNAPSHOT: dict[str, str] = {}


def openpyxl_snapshot(scope: Scope) -> SourceSnapshot | None:
    """Fallback: read the workbook file directly (demo/<workbook>), headers from row 1."""
    path = Path(scope.workbook or "")
    if not path.exists():
        path = Path(__file__).resolve().parent.parent / "demo" / (scope.workbook or "")
    if not path.is_file():
        return None
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[scope.sheet] if scope.sheet else wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return None
    columns = [str(c or "").strip() for c in rows[0]]
    id_col = next((c for c in columns if c.lower() in ("leadid", "id")), None)
    records = []
    for i, row in enumerate(rows[1:], start=2):
        fields = {c: ("" if v is None else str(v)) for c, v in zip(columns, row, strict=False) if c}
        if not any(fields.values()):
            continue
        rid = fields.get(id_col) if id_col else None
        status = next((v for k, v in fields.items() if k.lower() == "status"), "") or None
        records.append(SourceRecord(id=rid or str(i), row=i, fields=fields, status=status))
    return SourceSnapshot(
        source_id=f"excel:{path.name}!{ws.title}",
        revision=str(path.stat().st_mtime),
        columns=columns,
        records=records,
    )


def connect_run_factory():
    """T0030: PET_CONNECT_LANE=cua lets the CUA agent send connection requests on the recruiting
    site and note them in Excel. Default None: the fixed clicks of WorkspaceDriver."""
    if os.getenv("PET_CONNECT_LANE", "").lower() != "cua":
        return None
    try:
        from executor.cua_connect import ConnectRun
    except Exception as err:
        log(f"connect lane: CUA not available, fixed clicks instead: {err!r}")
        return None
    log("connect lane: CUA")
    return ConnectRun


def default_run_factory():
    """The run class: the CUA lane by default; PET_LANE=classic for the step lanes
    (API -> selector -> vision)."""
    if os.getenv("PET_FAKE_EXECUTOR") == "1":
        from brain.sim import SimRun

        log("PET_FAKE_EXECUTOR=1: simulated run, no real clicks or Excel writes")
        return SimRun
    if os.getenv("PET_LANE", "cua").lower() != "classic":
        try:
            from executor.cua_lane import CuaRun

            log("lane: CUA (gpt-6.2-sol + cua-driver); PET_LANE=classic for the step lanes")
            return CuaRun
        except Exception as err:
            log(f"CUA lane not importable ({err!r}), falling back to the step lanes")
    try:
        from executor.api import Run

        return Run
    except Exception as err:
        log(f"executor not importable ({err!r})")
        return None


def allowed_workbooks() -> list[str]:
    """Workbooks the user allowed (PET_WORKBOOKS, comma list). The brain watches whichever of
    them is the active workbook in Excel, so opening the fresh sheet keeps the pet watching."""
    raw = os.getenv("PET_WORKBOOKS") or ",".join(
        dict.fromkeys([os.getenv("PET_WORKBOOK", "leads.xlsx"), "leads-fresh-reordered.xlsx",
                       HR_WORKBOOK,
                       NOTES_PREFIX + os.getenv("PET_NOTES_FOLDER", "Post ideas"),  # T0018
                       invoices_source()])  # T0024
    )
    return [w.strip() for w in raw.split(",") if w.strip()]


def invoices_source() -> str:
    """T0024: the invoice PDF folder as a source id (env PET_INVOICES, default demo/invoices)."""
    return PDF_PREFIX + os.getenv("PET_INVOICES", "demo/invoices")


def _front_bundle() -> str | None:
    """Bundle id of the frontmost app (lsappinfo: no permission prompt)."""
    import subprocess

    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2)
        out = subprocess.run(["lsappinfo", "info", "-only", "bundleid", asn.stdout.strip()],
                             capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return None
    m = re.search(r'"CFBundleIdentifier"="([^"]+)"', out)
    return m.group(1) if m else None


def front_workbook() -> str | None:
    """The source in front: Excel's active workbook, or the Notes folder (T0018) while Notes is the
    front app. None while another app (Chrome) is in front, so going to the browser keeps the
    source. Never launches Excel or Notes."""
    import subprocess

    front = _front_bundle()
    if front == NOTES_BUNDLE_ID:
        return NOTES_PREFIX + os.getenv("PET_NOTES_FOLDER", "Post ideas")
    if front == PREVIEW_BUNDLE_ID:  # T0024: a PDF viewer in front = the invoice folder
        return invoices_source()
    if front is not None and front != "com.microsoft.Excel":
        return None
    if subprocess.run(["pgrep", "-x", "Microsoft Excel"], capture_output=True).returncode != 0:
        return None
    try:
        p = subprocess.run(
            [
                "osascript",
                "-e",
                'tell application "Microsoft Excel" to get name of active workbook',
            ],
            capture_output=True, text=True, timeout=5,
        )
    except Exception:
        return None
    return p.stdout.strip() or None if p.returncode == 0 else None


def scope_from_env() -> Scope:
    origins = os.getenv(  # T0023: :8791 is CRM, :8792/:3792 is ERP, :8793 is HR
        "PET_ORIGINS",
        "http://127.0.0.1:8790,http://127.0.0.1:8791,http://127.0.0.1:8792,http://127.0.0.1:3792,http://127.0.0.1:8793",
    )
    return Scope(
        workbook=os.getenv("PET_WORKBOOK", "leads.xlsx"),
        sheet=os.getenv("PET_SHEET") or None,
        origins=[o.strip() for o in origins.split(",") if o.strip()],
    )


def _rows_key(records: list[SourceRecord]) -> tuple:
    """What the drafts depend on: the rows and their values (Status aside)."""
    return tuple((r.id, tuple(sorted((k, v) for k, v in r.fields.items() if k.lower() != "status")))
                 for r in records)


def _minutes(v) -> float | None:
    """The pet's "Not now" pick (1, 2 or 5 min); anything else falls back to PET_MUTE_S."""
    try:
        return float(v) if v is not None and float(v) > 0 else None
    except (TypeError, ValueError):
        return None


# ---- traced pipeline steps (run in a worker thread) ------------------------------------------


@llm.observe(name="detect-pattern")
def _detect_span(cand: Candidate, routine: RoutineCandidate | None) -> dict:
    out = {
        "result": "matched_skill" if cand.matched_skill_id else "candidate",
        "candidate": cand.id,
        "confidence": cand.confidence,
        "llm_calls": 0,
        "workflow_key": cand.workflow_key,  # T0025
        "workflow_name": cand.workflow_name,
    }
    if routine is not None:
        out.update(method="prefixspan", support=routine.support, steps=len(routine.tokens),
                   score=round(routine.score, 2), params=[p.name for p in routine.params])
    return out


@llm.observe(name="pet-suggestion")
def suggestion_trace(
    cand: Candidate,
    routine: RoutineCandidate | None,
    sessions: list[Session],
    snapshot,
    saved: Sop | None,
) -> tuple[Sop, RoutinePlan | None, str | None]:
    """The LLM runs only here, on a found candidate (rule 4): never while watching."""
    if (tid := llm.current_trace_id()) and (span := llm.current_observation_id()):
        if len(ROOT_SPANS) > 200:
            ROOT_SPANS.pop(next(iter(ROOT_SPANS)))
        ROOT_SPANS[tid] = span
    _detect_span(cand, routine)
    if saved is not None:
        return saved, None, llm.current_trace_id()
    sop, plan = writer.draft_sop(routine, sessions, snapshot)
    return sop, plan, llm.current_trace_id()


def trace_run(report: RunReport, planned: int) -> None:
    """Under the run-skill trace: one `record` span per row (outcome, lane, attempts) and the run's
    code scores (run_success_rate, executor_step_failed)."""
    trace_id, parent = llm.current_trace_id(), llm.current_observation_id()
    if not trace_id:
        return
    outcome = {}
    for name, ids in (("verified", report.verified_ids), ("failed", report.failed_ids),
                      ("unknown", report.unknown_ids), ("skipped", report.skipped_ids),
                      ("handed_back", report.handed_back_ids)):
        outcome.update(dict.fromkeys(ids, name))
    for rid, out in outcome.items():
        steps = [r for r in report.results if r.get("record_id") == rid]
        lanes = [r.get("via") for r in steps if r.get("via") in ("api", "selector", "vision")]
        llm.add_span("record", trace_id, parent, input={"record_id": rid},
                     output={"outcome": out, "lane": lanes[-1] if lanes else None,
                             "lanes": sorted(set(lanes)), "attempts": len(steps),
                             "failed_steps": sum(1 for r in steps if r.get("ok") is False)})
    for name, value in run_scores(report, planned).items():
        llm.score(name, value, trace_id)


def trace_step(p: Progress) -> None:
    """One `tool` observation per executor step under the run-skill trace (live, so the timeline
    shows what the pet did when). Called from the run's own task, so the trace is current."""
    with contextlib.suppress(Exception):
        if llm.current_trace_id():
            extra = (" · verified" if p.verified else "") + (f" · {p.note}" if p.note else "")
            capture_log(f"run-skill step:{p.label} · {p.name} ({p.record_id}/{p.node_id}){extra}")
        llm.add_span(
            f"step:{p.label}", llm.current_trace_id(), llm.current_observation_id(),
            as_type="tool",
            input={"record_id": p.record_id, "name": p.name, "node_id": p.node_id,
                   "screen_point": p.screen_point},
            output={"verified": p.verified, "note": p.note},
        )


# ---- the brain ----------------------------------------------------------------------------------


def plan_steps(sop) -> list[dict]:
    """Every step of the plan, in order, for the pet's step list while it runs."""
    from executor.run import step_label

    return [
        {"id": n.id, "label": step_label(n),
         "app": "sheet" if n.app_class == "spreadsheet" else "browser"}
        for sg in sop.subgoals
        for n in sg.nodes
    ]


def step_chips(tokens: list[str], limit: int = 3) -> list[dict]:
    """The routine's key steps as short chips for the offer card (Copy name -> Paste -> Send).
    Only steps a person would name; clicks into fields and outcome markers are left out."""
    out: list[dict] = []
    for tok in tokens:
        parts = tok.split("|", 2)
        if len(parts) != 3:
            continue
        app, act, el = token_app(tok), parts[1], parts[2]  # T0025: browser@crm -> browser
        kind, _, name = el.partition(":")
        name = name.strip("<>")
        if act == "copy":
            label = f"Copy {name}" if name and not name.startswith("param") else "Copy"
        elif act == "paste":
            label = "Paste"
        elif act == "text_commit" and app == "spreadsheet":
            label = f"Mark {name}" if name and not name.startswith("param") else "Update sheet"
        elif act == "text_commit" and "message" in name:
            label = "Write message"
        elif act == "click" and kind == "button" and "send" in name:
            label = "Send"
        else:
            continue
        chip = {"label": label, "app": "sheet" if app == "spreadsheet" else "browser"}
        if chip not in out:
            out.append(chip)
    # Room for three on the card: the hand-offs (copy, paste, send) say the most about the routine.
    keep = [c for c in out if c["label"].split()[0] in ("Copy", "Paste", "Send")]
    rest = [c for c in out if c not in keep]
    return (keep + rest)[:limit]


def offer_estimate(mean_duration_s: float | None, n: int) -> dict | None:
    """Minutes by hand (the user's own mean per lead) vs. the pet's measured pace, for n rows."""
    if not mean_duration_s or n <= 0:
        return None
    return {
        "byHandMin": max(1, round(mean_duration_s * n / 60)),
        "petMin": max(1, round(PET_SECONDS_PER_ROW * n / 60)),
    }


# T0032: learned-routine offers; off by default (pattern recognition of stored recipes only).
LEARNING = os.getenv("PET_LEARNING", "0") == "1"

class Brain:
    def __init__(
        self,
        store: SkillStore | None = None,
        scope: Scope | None = None,
        sensor_factory=default_sensor,
        snapshot_fn=default_snapshot,
        run_factory=None,
        clock: Callable[[], int] = now_ms,
        screen: tuple[float, float] | None = None,
        workbook_fn: Callable[[], str | None] | None = None,
    ) -> None:
        self.store = store or SkillStore()
        # T0021: the user's allowlist (skills/allowlist.json, env seeds the defaults). An explicit
        # scope (tests, replays) wins until the user edits the allowlist.
        self.allowlist = Allowlist(self.store.root, scope_from_env(), allowed_workbooks())
        self.scope = scope or self.allowlist.scope(os.getenv("PET_SHEET") or None)
        self.stats = Stats(self.store.root)
        rec_dir = os.getenv("PET_RECORDINGS_DIR") or Path(__file__).parent.parent / "recordings"
        self.recorder = Recorder(Path(rec_dir))  # debug recordings, replayable with PET_REPLAY
        self.sensor_factory, self.snapshot_fn = sensor_factory, snapshot_fn
        self.run_factory = run_factory if run_factory is not None else default_run_factory()
        self.clock = clock
        self.screen = screen or screen_size()
        self.clients: set[ServerConnection] = set()
        self.watcher = Watcher(skills=self.store.load_all, suppressed=self.store.is_suppressed,
                               tiebreak=pick_skill, background_tiebreak=True)
        self.mining = MiningTrace(USER_ID, session_fn=lambda: self.session_id or None)
        self.watcher.on_mined = lambda sessions, patterns, ranked_all, kept: (
            self.mining.record(sessions, patterns, ranked_all, kept))
        self.watching = False
        self.session_id = ""
        self.sensor = None
        self.tasks: list[asyncio.Task] = []
        self.replay: str | None = os.getenv("PET_REPLAY")
        self.offer: dict | None = None  # suggestionId, candidate, key, origin, skill_id, sop_task
        self.run: dict | None = None  # run state, see _approve
        self.done: dict | None = None  # finished discovery run waiting for skills:decision
        self._review_obs: list[Observation] = []
        self._review_choices: list[dict] = []
        self._review_state: dict[str, dict] = {}
        self._last_snapshot = 0.0
        # follow the active allowlisted workbook (live only; tests and replays keep their scope)
        self.workbook_fn = workbook_fn if workbook_fn is not None else (
            front_workbook if sensor_factory is default_sensor else None
        )
        self.workbooks = self.allowlist.workbooks()
        shoot = window_shot if sensor_factory is default_sensor else None  # step cards, live only
        self.forecast = LiveForecast(self.send, agent_active=self._agent_active, log=log,  # T0030
                                     connect_run=connect_run_factory(), screen=self.screen,
                                     shoot=shoot)
        if os.getenv("PET_RECOGNISER") == "model":  # T0034: see workflow_watch.py
            from brain.workflow_watch import WorkflowWatch
            self.recipe = WorkflowWatch(self.send, agent_active=self._agent_active)
        else:
            self.recipe = RecipeWatch(self.send, agent_active=self._agent_active)  # T0032
        # one card at a time: no recogniser offer over the ERP check's offer or a run
        self.recipe.other_busy = lambda: bool(self.offer or self.run)
        # sensor stream as capture-stream traces (T0021: + screenshots, mouse, dataset; live only)
        # (restored: merge 008d1f4 dropped these lines)
        live = sensor_factory is default_sensor
        self.capture = CaptureStream(USER_ID, cursor_fn=cursor_position if live else None,
                                     screen=self.screen)
        self.mouse = MouseRecorder(self.capture) if live else None
        # Apple Accessibility sensor (sensor/ax.py): live only, goes to Langfuse; AX_FEED_MINER=on
        # also lets the miner read it (off by default: the Chrome/Excel sensors already cover it)
        self.ax: AXSensor | None = None
        self._ax_live = live
        # the ERP check offers a whole batch without watching a round first; with the model recogniser
        # (the demo) the recogniser alone offers the invoice workflow (decision @Duysburg 2026-12-13)
        self._erp_live = live and os.getenv("PET_RECOGNISER") != "model"
        self._erp_poll_at = 0.0
        self._erp_offered: frozenset[str] = frozenset()  # the unbooked invoices last offered: same set, no new card
        self._erp_origin_fn: Callable[[str | None], str | None] = detect_erp_origin
        self._loop: asyncio.AbstractEventLoop | None = None
        # Learning Mode (T0016): window frames per human action, live sensor only
        self.frames = FrameRecorder(TracedFrameBuffer(self._frame_ready)) if live else None
        self._learn_since = 0
        self._learn_sent: int | None = None

    def _frame_ready(self, frame_id: str, png: bytes) -> None:
        """A window frame was grabbed (grab thread): its JPEG goes to Langfuse on the event loop."""
        loop = self._loop
        if loop is None or not self.capture.wants_frames:
            return
        image, content_type = to_jpeg(png)
        loop.call_soon_threadsafe(self.capture.frame, frame_id, image, content_type)

    def _sensor_emit(self, emit: Callable[[Observation], None]) -> Callable[[Observation], None]:
        return self.frames.wrap(emit) if self.frames else emit

    async def _send_learn_state(self) -> None:
        """Learning Mode indicator (T0016): steps seen."""
        if not self.frames or not self.watching:
            return
        steps = len(self._review_obs)
        if steps == self._learn_sent:
            return
        self._learn_sent = steps
        await self.send({"type": "learn:state", "since": self._learn_since, "steps": steps})

    async def send(self, msg: dict) -> None:
        data = json.dumps(msg)
        for ws in list(self.clients):
            with contextlib.suppress(Exception):
                await ws.send(data)

    async def handler(self, ws: ServerConnection) -> None:
        self.clients.add(ws)
        self.recipe.forget_offer()  # watch:state clears the pet's card: the recogniser may offer again
        self._forget_cards()  # the same for this brain's own offer, preflight or save card
        await ws.send(json.dumps({"type": "watch:state", "watching": self.watching}))
        await ws.send(json.dumps(self.home_state()))  # T0021
        if self.forecast.case or self.forecast.batch:  # T0030: a pet that reconnects sees it
            await ws.send(json.dumps(self.forecast.state()))
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    log(f"bad frame ignored: {str(raw)[:80]}")
                    continue
                try:
                    await self.handle(msg)
                except Exception as err:  # keep the socket alive on one bad message
                    log(f"error handling {msg.get('type')}: {err!r}")
        finally:
            self.clients.discard(ws)

    async def handle(self, msg: dict) -> None:
        kind = msg.get("type")
        handlers = {
            "watch:toggle": self._watch_toggle,
            "pet:shown": self._shown,
            "pet:choice": self._choice,
            "run:approve": self._approve,
            "run:answer": self._answer,
            "run:pause": self._pause,
            "run:resume": self._resume,
            "run:cancel": self._cancel,
            "cua:reply": self._cua_reply,
            "cua:stop": self._cancel,
            "skill:rule-decision": self._rule_decision,
            "skills:decision": self._skills_decision,
            "review:list": self._review_list,
            "review:decision": self._review_decision,
            "demo:restart": self._demo_restart,
            "search:query": self.recipe.search,  # T0035
            "pet:pick": self.recipe.pick,
            "other:submit": self.recipe.other,  # T0034: the "Other" field's words (Enter)
            "home:get": self._home_get,  # T0021
            "allowlist:set": self._allowlist_set,
            "record:toggle": self._record_toggle,
            "forecast:finish": self.forecast.finish,  # T0030
            "forecast:ok": self.forecast.ok,
            "forecast:followup": self.forecast.follow_up,
            "forecast:contact": self.forecast.contact,
            "forecast:dismiss": self.forecast.dismiss,
            "forecast:stop": self.forecast.stop,
        }
        fn = handlers.get(kind)
        if fn:
            await fn(msg)
        else:
            log(f"unknown message {kind}")

    # ---- watching ----
    async def _watch_toggle(self, msg: dict) -> None:
        if msg.get("watching"):
            await self.start_watching()
        else:
            await self.stop_watching()
            await self.stop_run("watch off")  # hiding the pet always stops sending
        await self.send({"type": "watch:state", "watching": self.watching})

    async def stop_run(self, why: str) -> None:
        """Cancel a running run (its run:done follows from _drive) or drop an open preflight."""
        run = self.run
        if not run or run["phase"] not in ("running", "preflight"):
            return
        log(f"{why}: cancelling run {run['run_id']} ({run['phase']})")
        await self._cancel({"runId": run["run_id"]})
        task = run.get("task")
        if task is not None:  # wait for run:done, so the pet sees the run end before watch:state
            with contextlib.suppress(Exception):
                await asyncio.wait_for(asyncio.shield(task), 10)

    async def _demo_restart(self, _msg: dict) -> None:
        """The pet's demo restart: forget mutes (saved "never" stays)."""
        self.watcher.clear_mutes()
        self.recipe.reset_offers()  # the recogniser's open offer, "never" and mutes too
        self._forget_cards()
        self._erp_offered = frozenset()
        log("demo:restart: mutes cleared")
        await self.send({"type": "watch:state", "watching": self.watching})

    async def start_watching(self) -> None:
        if self.watching:
            return
        self.watching = True
        self.session_id = f"s-{uuid.uuid4().hex[:8]}"
        self.watcher.reset()
        self.watcher.busy = False
        self._review_obs = []
        self._review_choices = []
        self._review_state = {}
        self.capture.start(self.session_id, self.scope.model_dump(by_alias=True))
        self._learn_since, self._learn_sent = self.clock(), None
        if self.frames:
            self.frames.buffer.clear()
        loop = self._loop = asyncio.get_running_loop()

        def emit(obs: Observation) -> None:  # may be called from a sensor thread
            loop.call_soon_threadsafe(self.ingest, obs)

        if self.replay:
            self.tasks.append(asyncio.create_task(self._replay(self.replay)))
        else:
            self.sensor = self.sensor_factory(self.scope, self._sensor_emit(emit), self.session_id)
            if self.sensor:
                try:
                    await self.sensor.start()
                except Exception as err:
                    log(f"sensor failed to start ({err!r})")
                    self.sensor = None
        self.tasks.append(asyncio.create_task(self._tick_loop()))
        if self.mouse and not self.replay:
            self.tasks.append(asyncio.create_task(self.mouse.run()))
        if self._ax_live and not self.replay:
            self._start_ax(loop)
        self.recipe.start()  # T0032: recognise the stored invoice workflow
        log(f"watching, session {self.session_id}, scope {self.scope.model_dump()}")

    def _agent_active(self, on: bool) -> None:
        if self.sensor and hasattr(self.sensor, "set_agent_active"):
            self.sensor.set_agent_active(on)

    async def stop_watching(self) -> None:
        await self.forecast.reset()  # T0030: not watching = no forecast, and nothing keeps acting
        await self.recipe.stop()  # T0032
        self.watching = False
        for t in self.tasks:
            t.cancel()
        self.tasks = []
        if self.sensor:
            with contextlib.suppress(Exception):
                await self.sensor.stop()
            self.sensor = None
        if self.mouse:
            self.mouse.flush()
        if self.ax:
            self.ax.stop()
            self.ax = None
        self.capture.close("watch off")
        if self.recorder.on:
            log(f"recording saved: {self.recorder.stop()}")
        log("watching off")

    def _start_ax(self, loop: asyncio.AbstractEventLoop) -> None:
        ax = AXSensor(lambda ev: loop.call_soon_threadsafe(self._ax_event, ev))
        if ax.start():
            self.ax = ax
            scope = "all apps" if ax.allowed is None else ", ".join(sorted(ax.allowed))
            log(f"AX sensor on ({scope})")
        else:
            log(f"AX sensor off: {ax.error}")

    def _ax_event(self, ev: AXEvent) -> None:
        if not self.watching:
            return
        self.capture.ax(ev)
        if AX_FEED_MINER and (obs := to_observation(ev, self.session_id)):
            self._review_obs.append(obs)
            self.watcher.ingest(obs)

    def ingest(self, obs: Observation) -> None:
        self.capture.add(obs)
        self.recorder.add(obs)
        if obs.actor == "human":
            self._review_obs.append(obs)
        # T0034: PET_FORECAST=0 keeps the forecast quiet: one HR offer, the recogniser's
        forecast_on = os.getenv("PET_FORECAST") != "0"
        if forecast_on and self.watching and obs.app.app_class in ("browser", "spreadsheet"):
            self.forecast.observe(obs)  # T0030, T0033: a name copied from the applicant sheet
        if self.scope.workbook != HR_WORKBOOK:  # else the miner would offer the same a second time
            self.watcher.ingest(obs)

    async def _replay(self, path: str) -> None:
        """Play a fixture as if it were live (PET_REPLAY), 4x faster, re-stamped to now."""
        speed = float(os.getenv("PET_REPLAY_SPEED", "4"))
        lines = [
            Observation.model_validate_json(x) for x in Path(path).read_text().splitlines() if x
        ]
        snap_path = Path(path.replace(".jsonl", ".snapshot.json"))
        if snap_path.exists():
            snap = SourceSnapshot.model_validate_json(snap_path.read_text())
            self.snapshot_fn = lambda _scope: snap
        t0, start = lines[0].ts, self.clock()
        for obs in lines:
            due = start + (obs.ts - t0) / speed
            await asyncio.sleep(max(0.0, (due - self.clock()) / 1000))
            self.ingest(
                obs.model_copy(update={"ts": int(due), "session_id": self.session_id})
            )
        log(f"replay of {path} finished")

    async def refresh_snapshot(self) -> SourceSnapshot | None:
        snap = await asyncio.to_thread(self.snapshot_fn, self.scope)
        if snap:
            self.watcher.snapshot = snap
            self.capture.snapshot(snap)
            self.recorder.snapshot(snap)
        self._last_snapshot = time.monotonic()
        return self.watcher.snapshot

    async def _tick_loop(self) -> None:
        while self.watching:
            try:
                await self.tick()
                await self._send_learn_state()
            except Exception as err:
                log(f"tick failed: {err!r}")
            await asyncio.sleep(TICK_S)

    async def follow_workbook(self) -> None:
        """The user switched to another workbook/source: watch that one. Never during an offer,
        preflight or run."""
        if not self.workbook_fn or self.replay or self.watcher.busy or self.run:
            return
        name = await asyncio.to_thread(self.workbook_fn)
        if not name or name == self.scope.workbook:
            return
        log(f"scope -> {name} (was {self.scope.workbook})")
        self.scope = self.scope.model_copy(update={"workbook": name})
        self.capture.start(self.session_id, self.scope.model_dump(by_alias=True))
        self.watcher.reset()
        self.watcher.snapshot = None
        if self.sensor:
            with contextlib.suppress(Exception):
                await self.sensor.stop()
            self.sensor = None
        if self.watching:
            loop = asyncio.get_running_loop()

            def emit(obs: Observation) -> None:
                loop.call_soon_threadsafe(self.ingest, obs)

            self.sensor = self.sensor_factory(self.scope, self._sensor_emit(emit), self.session_id)
            if self.sensor:
                try:
                    await self.sensor.start()
                except Exception as err:
                    log(f"sensor failed to restart ({err!r})")
                    self.sensor = None

    async def _check_erp_app(self) -> None:
        """Detect when the user is in ACME Finanzen (:8792 / :3792) and propose taking over
        the invoice booking workflow."""
        if not self._erp_live or self.replay or self.watcher.busy or self.offer or self.run:
            return
        if self.recipe.offer or self.recipe.run:  # the recogniser's card or agent is on screen
            return
        now_m = time.monotonic()
        if now_m - self._erp_poll_at < 1.5:
            return
        self._erp_poll_at = now_m
        key = "pdf|erp"
        if self.store.is_suppressed(key):
            return
        if self.clock() < self.watcher.muted_until.get(key, 0):
            return
        front = await asyncio.to_thread(_front_bundle)
        origin = await asyncio.to_thread(self._erp_origin_fn, front)
        if not origin:
            return
        source_id = invoices_source()
        try:
            records, drafts, flagged, payloads = await asyncio.to_thread(
                prepare_erp_preflight, origin, source_id
            )
        except Exception as err:
            log(f"erp preflight check failed ({err!r})")
            return
        ids = frozenset(r.id for r in records)
        bookable = ids - {f["rowId"] for f in flagged}
        if not bookable:  # nothing, or nothing it could book (every record flagged)
            return
        if ids == self._erp_offered:  # already offered (answered, cancelled or skipped): wait for a change
            return
        # the awaits above take a moment: a card or run may have started meanwhile (one card at a time)
        if self.offer or self.run or self.watcher.busy or self.recipe.offer or self.recipe.run:
            return
        self._erp_offered = ids
        n = len(bookable)  # flagged invoices are shown in the preflight, not counted here
        suggestion_id = f"sg-{uuid.uuid4().hex[:8]}"
        self.offer = {
            "kind": "erp",
            "suggestion_id": suggestion_id,
            "key": key,
            "origin": "discovery",
            "skill_id": None,
            "trace_id": None,
            "by_hand_s": 60.0,
            "erp_origin": origin,
            "erp_source": source_id,
            "erp_records": records,
            "erp_drafts": drafts,
            "erp_flagged": flagged,
            "erp_payloads": payloads,
        }
        self.watcher.busy = True
        await self.send(
            {
                "type": "pet:suggest",
                "suggestionId": suggestion_id,
                "origin": "discovery",
                "skillId": None,
                "sopReady": True,
                "message": f"You're in ACME Finanzen. Book the {n} unbooked invoices?",
                "eligibleCount": n,
                "traceId": None,
                "choices": ["accept", "not_now", "never"],
                "steps": [{"label": s["label"], "app": s["app"]} for s in ERP_STEPS],
                "estimate": offer_estimate(60.0, n),
                "workflowName": "Invoices → ERP",
                "workflowKey": key,
            }
        )
        log(f"offer erp: detected {origin}, {n} unbooked invoices")

    async def tick(self) -> None:
        if time.monotonic() - self._last_snapshot > SNAPSHOT_EVERY_S:
            await self.follow_workbook()
            await self.refresh_snapshot()
        self.capture.idle()
        await self._check_erp_app()
        if self.watcher.busy or self.offer or self.run:
            return
        decision = self.watcher.tick(self.clock())
        cand = decision.candidate
        if cand and not self.watcher.busy:
            self._ensure_draft(decision)
        self._trace_gate(decision)
        if decision.action == "offer" and LEARNING:  # T0032: off = pattern recognition only
            await self._offer(decision)

    def _trace_gate(self, d: Decision) -> None:
        """One `gate` span per distinct verdict (offer, or quiet + reason) under the candidate's
        pet-suggestion trace, so a quiet pet is explained too. Not every tick: only changes."""
        offer = self.offer
        if not d.candidate or not offer or offer.get("draft_for") != d.candidate.id:
            return
        verdict = (d.action, d.reason)
        gates: dict = offer.setdefault("gates", {})  # verdict -> recorded?
        if verdict not in gates and len(gates) < GATE_SPANS_PER_TRACE:
            gates[verdict] = False
            offer.setdefault("gate_input", {
                "candidate": d.candidate.id,
                "origin": "recall" if d.candidate.matched_skill_id else "discovery",
            })
        self._flush_gates(offer)

    def _flush_gates(self, offer: dict) -> None:
        """Record the verdicts seen so far once the trace's root span exists (the draft thread
        may start after the first tick)."""
        trace_id = offer.get("trace_id")
        root = ROOT_SPANS.get(trace_id or "")
        if not root:
            return
        for (action, reason), done in offer.get("gates", {}).items():
            if not done:
                offer["gates"][(action, reason)] = True
                with contextlib.suppress(Exception):
                    llm.add_span(
                        "gate", trace_id, root,
                        input=offer.get("gate_input"), output={"action": action, "reason": reason},
                    )

    def _ensure_draft(self, d: Decision) -> None:
        """Start the SOP draft (and its pet-suggestion trace) as soon as a candidate exists, so the
        offer is usually sopReady by the time the user accepts."""
        cand = d.candidate
        if self.offer and self.offer.get("draft_for") == cand.id:
            return
        saved = self.store.get(cand.matched_skill_id) if cand.matched_skill_id else None
        if saved is None and d.routine is None:
            return
        snap = self.watcher.snapshot
        session = self.session_id
        if d.routine is not None:
            log(
                f"discovery: PrefixSpan pattern {d.routine.key} support={d.routine.support} "
                f"steps={len(d.routine.tokens)} score={d.routine.score:.1f} "
                f"params={[p.name for p in d.routine.params]}"
            )
            for t in d.routine.tokens:
                log(f"  pattern | {t}")
        else:
            log(f"recall: skill {cand.matched_skill_id} matched after {d.recall_steps} live steps")

        trace_id = llm.new_trace_id()  # known now, so the pet can send it back with the choice
        # T0025: dashboards split pet-suggestion traces by workflow
        workflow = {k: v for k, v in (("workflow_key", cand.workflow_key),
                                      ("workflow_name", cand.workflow_name)) if v}

        def work():
            with llm.trace_context(session_id=session, user_id=USER_ID, metadata=workflow):
                return suggestion_trace(
                    cand, d.routine, d.sessions, snap, saved, **llm.with_trace_id(trace_id)
                )

        self.offer = offer = {
            "draft_for": cand.id,
            "trace_id": trace_id,
            "sop_task": asyncio.ensure_future(asyncio.to_thread(work)),
            "routine": d.routine,
            "sessions": d.sessions,
        }
        offer["sop_task"].add_done_callback(lambda _t: self._flush_gates(offer))
        self._prefetch_drafts(offer, d, saved, snap)

    def _prefetch_drafts(self, offer: dict, d: Decision, saved: Sop | None, snap) -> None:
        """Write the message drafts while the offer is on screen, in parallel with naming the
        routine: the drafts need only the message template, which comes from the recorded round
        (code), not from the LLM plan. _preflight uses them when the template and rows still match,
        so "Do it" waits for max(naming, drafts) minus reading time instead of their sum."""
        if not writer.llm_enabled() or (saved is None and d.routine is None):
            return
        wanted = set(d.candidate.remaining_entities)
        records = [r for r in (snap.records if snap else []) if r.id in wanted]
        if not records:
            return
        run_id, draft_trace_id = f"run-{uuid.uuid4().hex[:8]}", llm.new_trace_id()
        session = self.session_id
        rc, sessions = d.routine, d.sessions

        def work():
            quick = saved or writer.template_sop(rc, sessions, snap, build_plan(rc, sessions))
            with llm.trace_context(session_id=session, user_id=USER_ID):
                pf = writer.plan(quick, records, run_id, **llm.with_trace_id(draft_trace_id))
            return quick.message_template, _rows_key(records), pf

        offer["drafts"] = {"run_id": run_id, "trace_id": draft_trace_id,
                           "task": asyncio.ensure_future(asyncio.to_thread(work))}

    async def _offer(self, d: Decision) -> None:
        cand, key = d.candidate, d.key
        self._ensure_draft(d)
        offer = self.offer
        task = offer["sop_task"]
        trace_id = offer.get("trace_id")
        if not trace_id and task.done() and not task.exception():
            trace_id = task.result()[2]
        origin = "recall" if cand.matched_skill_id else "discovery"
        n = len(cand.remaining_entities)
        if origin == "recall":
            saved = self.store.get(cand.matched_skill_id)
            message = (
                f"Use your saved routine “{saved.name if saved else 'skill'}” for the other {n}?"
            )
        else:
            message = f"You did this for {cand.repetitions}. Do the other {n}?"
        offer.update(
            suggestion_id=f"sg-{uuid.uuid4().hex[:8]}",
            candidate=cand,
            key=key,
            origin=origin,
            skill_id=cand.matched_skill_id,
            trace_id=trace_id,
            by_hand_s=getattr(d.routine, "mean_duration_s", None),
        )
        self.watcher.busy = True
        shot_steps, shot_frames = offer_shots(
            step_chips(list(getattr(d.routine, "tokens", None) or cand.signature)))
        await self.send(
            {
                "type": "pet:suggest",
                "suggestionId": offer["suggestion_id"],
                "origin": origin,
                "skillId": cand.matched_skill_id,
                "sopReady": task.done(),
                "message": message,
                "eligibleCount": n,
                "traceId": trace_id,
                "choices": ["accept", "not_now", "never"],
                # T0031: steps + screenshots from the recorded workflow when there is a pack
                "steps": shot_steps,
                **({"frames": shot_frames} if shot_frames else {}),
                "estimate": offer_estimate(getattr(d.routine, "mean_duration_s", None), n),
                # T0025/T0027: the offer card shows "Leads → CRM" with source/destination icons
                **({"workflowName": cand.workflow_name} if cand.workflow_name else {}),
                **({"workflowKey": cand.workflow_key} if cand.workflow_key else {}),
            }
        )
        log(f"offer {origin}: {cand.id} {cand.workflow_name or ''} score {cand.confidence} "
            f"remaining {n}")

    # ---- feedback (pet:choice and POST /feedback share this) ----
    def feedback(self, trace_id: str | None, choice: str, edited_text: str | None = None) -> None:
        if not trace_id:
            return
        with contextlib.suppress(Exception):
            llm.score("user_choice", CHOICE_SCORE.get(choice, choice), trace_id)
            if edited_text is not None:
                llm.score("message_edited", True, trace_id)

    async def _shown(self, msg: dict) -> None:
        log(f"suggestion {msg.get('suggestionId')} shown")

    async def _choice(self, msg: dict) -> None:
        if self.recipe.owns(msg.get("suggestionId")):  # T0032: an offer of recipe mode
            await self.recipe.choice(msg)
            return
        offer = self.offer
        if not offer or msg.get("suggestionId") != offer.get("suggestion_id"):
            return
        choice = msg.get("choice")
        # review matches choices by the mined pattern key (T0025: offer["key"] is the workflow)
        review_key = getattr(offer.get("routine"), "key", None) or offer["key"]
        self._review_choices.append({"key": review_key, "choice": choice})
        self.feedback(msg.get("traceId") or offer.get("trace_id"), choice, msg.get("editedText"))
        if choice == "not_now":
            until = self.watcher.mute(offer["key"], self.clock(), _minutes(msg.get("muteMinutes")))
            log(f"not now: {offer['key']} muted until {until}")
            self._end_offer()
            if offer.get("kind") == "erp":  # the ERP card's X: back to watching (nothing unmutes the pet later)
                await self.send({"type": "watch:state", "watching": self.watching})
            else:
                await self.send({"type": "pet:muted", "untilMs": until})
        elif choice == "never":
            self.store.suppress(offer["key"], offer.get("skill_id"))
            self._end_offer()
            await self.send({"type": "watch:state", "watching": self.watching})
        elif choice == "accept":
            await self._preflight(offer)

    def _end_offer(self) -> None:
        self.offer = None
        self.watcher.busy = False

    def _forget_cards(self) -> None:
        """watch:state clears the pet's card. An offer, a preflight or a save card it showed is gone
        with it; left set, it would keep the recogniser quiet (other_busy). A running run stays."""
        if self.offer:
            self._end_offer()
        if self.run and (self.run["phase"] == "preflight" or self.run is self.done):
            self.done = None
            self._back_to_watching()

    async def _preflight(self, offer: dict) -> None:
        if offer.get("kind") == "erp":
            origin = offer["erp_origin"]
            source_id = offer["erp_source"]
            try:
                records, drafts, flagged, payloads = await asyncio.to_thread(
                    prepare_erp_preflight, origin, source_id
                )
            except Exception:
                records = offer["erp_records"]
                drafts = offer["erp_drafts"]
                flagged = offer["erp_flagged"]
                payloads = offer["erp_payloads"]
            run_id = f"run-{uuid.uuid4().hex[:8]}"
            sop = erp_sop(origin)
            pf = Preflight(
                run_id=run_id,
                draft_version=1,
                recipients=[{"record_id": d["rowId"], "name": d["name"]} for d in drafts],
                drafts={d["rowId"]: d["text"] for d in drafts},
                issues=[{"record_id": f["rowId"], "text": f["issue"]} for f in flagged],
            )
            self.run = {
                "kind": "erp",
                "erp_origin": origin,
                "erp_payloads": payloads,
                "run_id": run_id,
                "phase": "preflight",
                "preflight": pf,
                "sop": sop,
                "routine_plan": None,
                "records": records,
                "origin": "discover",
                "skill_id": None,
                "by_hand_s": offer.get("by_hand_s"),
                "trace_id": None,
                "draft_trace_id": None,
                "source_id": source_id,
                "columns": ["InvoiceNo", "Vendor", "Date", "Due", "Net", "VAT", "Total", "IBAN", "Status"],
                "values": _values(records),
                "evidence": guard.Evidence(),
            }
            self.offer = None
            await self.send(
                {
                    "type": "run:preflight",
                    "runId": run_id,
                    "draftVersion": pf.draft_version,
                    "drafts": drafts,
                    "flagged": flagged,
                }
            )
            return

        cand: Candidate = offer["candidate"]
        plan: RoutinePlan | None = None
        _trace: str | None = None
        try:
            sop, plan, _trace = await offer["sop_task"]
        except Exception as err:
            log(f"SOP draft failed ({err!r}), template SOP")
            if cand.matched_skill_id:
                sop = self.store.get(cand.matched_skill_id)
            else:
                rc, sessions = offer["routine"], offer["sessions"]
                plan = build_plan(rc, sessions)
                sop = writer.template_sop(rc, sessions, self.watcher.snapshot, plan)
        log(f"SOP {sop.id} “{sop.name}”: " + " | ".join(
            f"{n.id} {n.type} {n.verb}{' !' if n.risk else ''}"
            f" {((n.target.hints or {}).get('testid') if n.target else None) or ''}".rstrip()
            for sg in sop.subgoals for n in sg.nodes))
        snap = await self.refresh_snapshot() or self.watcher.snapshot
        records = [r for r in (snap.records if snap else []) if r.id in cand.remaining_entities]
        run_id = f"run-{uuid.uuid4().hex[:8]}"
        session = self.session_id

        draft_trace_id = llm.new_trace_id()
        pf: Preflight | None = None
        pre = offer.get("drafts")
        if pre:
            try:
                tmpl, key, early = await pre["task"]
                if tmpl == sop.message_template and key == _rows_key(records):
                    pf, run_id, draft_trace_id = early, pre["run_id"], pre["trace_id"]
                    log("draft-messages: drafted while the offer was shown")
            except Exception as err:
                log(f"early drafts failed ({err!r}), drafting now")

        def work() -> Preflight:
            with llm.trace_context(session_id=session, user_id=USER_ID):
                return writer.plan(sop, records, run_id, **llm.with_trace_id(draft_trace_id))

        if pf is None:
            pf = await asyncio.to_thread(work)
        names = {r["record_id"]: r["name"] for r in pf.recipients}
        self.run = {
            "run_id": run_id,
            "phase": "preflight",
            "preflight": pf,
            "sop": sop,
            "routine_plan": plan,
            "records": records,
            "origin": "recall" if offer["origin"] == "recall" else "discover",
            "skill_id": offer.get("skill_id"),
            "by_hand_s": offer.get("by_hand_s"),  # T0021: for the time-saved stats
            "trace_id": offer.get("trace_id") or _trace,
            "draft_trace_id": draft_trace_id,
            "source_id": snap.source_id if snap else "",
            "columns": snap.columns if snap else [],
            "values": _values(records + (snap.records if snap else [])),
            # T0014 C4: what the user really showed, for the save gate
            "evidence": guard.evidence_from(
                [o for ses in offer.get("sessions") or [] for o in ses.observations],
                origins=self.scope.origins,
                columns=snap.columns if snap else [],
            ),
        }
        self.offer = None
        await self.send(
            {
                "type": "run:preflight",
                "runId": run_id,
                "draftVersion": pf.draft_version,
                "drafts": [
                    {"rowId": rid, "name": names.get(rid, rid), "text": t}
                    for rid, t in pf.drafts.items()
                ],
                "flagged": [{"rowId": i["record_id"], "issue": i["text"]} for i in pf.issues],
            }
        )

    # ---- run ----
    async def _approve(self, msg: dict) -> None:
        run = self.run
        if not run or run["phase"] != "preflight" or msg.get("runId") != run["run_id"]:
            return
        pf: Preflight = run["preflight"]
        if msg.get("draftVersion") != pf.draft_version:
            log("approve ignored: stale draftVersion")
            return
        skipped = set(msg.get("skippedIds") or [])
        drafts = {
            d["rowId"]: json.dumps(d["fields"]) if isinstance(d.get("fields"), dict) else d["text"]
            for d in msg.get("drafts") or []
            if d.get("rowId") not in skipped
        }
        held = {} if run.get("kind") == "erp" else self._guard_drafts(run, drafts)  # T0014 C6: held, never sent
        records = [r for r in run["records"] if r.id in drafts]
        self._score_edits(run, pf, drafts)
        plan = RunPlan(
            run_id=run["run_id"],
            origin=run["origin"],
            sop=run["sop"],
            records=records,
            drafts=drafts,
            source_id=run["source_id"],
        )
        run.update(
            phase="running",
            plan=plan,
            skipped=len(skipped),
            verified=set(),
            questions={},
            open=set(),
            answers=[],
            pending_rules={},
            total=len(records),
        )
        if held:
            await self.send(
                {
                    "type": "run:held",
                    "runId": run["run_id"],
                    "rows": [{"rowId": rid, "reason": why} for rid, why in held.items()],
                }
            )
        if not records:
            await self._finish(
                RunReport(
                    run_id=plan.run_id,
                    origin=plan.origin,
                    skill_id=run["skill_id"],
                    started=now_ms(),
                    finished=now_ms(),
                )
            )
            return
        if run.get("kind") == "erp":
            from executor.api import RunHooks

            hooks = RunHooks(on_progress=self._on_progress, on_question=self._on_question)
            hooks.on_question_cleared = self._on_question_cleared
            run["runner"] = ErpBookRun(
                plan, hooks, origin=run["erp_origin"], payloads=run["erp_payloads"]
            )
            run["task"] = asyncio.create_task(self._drive(run))
            return
        if not self.run_factory:
            log("no executor: handing every row back")
            await self._finish(
                RunReport(
                    run_id=plan.run_id,
                    origin=plan.origin,
                    skill_id=run["skill_id"],
                    started=now_ms(),
                    finished=now_ms(),
                    handed_back_ids=[r.id for r in records],
                )
            )
            return
        try:
            from executor.api import RunHooks
        except Exception:  # executor/ missing entirely: same shape
            from types import SimpleNamespace as RunHooks

        hooks = RunHooks(on_progress=self._on_progress, on_question=self._on_question)
        hooks.on_question_cleared = self._on_question_cleared
        try:
            run["runner"] = self.run_factory(plan, hooks)
        except Exception as err:  # executor/run.py not built yet
            log(f"executor failed to start ({err!r}): handing every row back")
            report = RunReport(
                run_id=plan.run_id,
                origin=plan.origin,
                skill_id=run["skill_id"],
                started=now_ms(),
                finished=now_ms(),
                handed_back_ids=[r.id for r in records],
            )
            await self._finish(report)
            return
        run["task"] = asyncio.create_task(self._drive(run))

    def _guard_drafts(self, run: dict, drafts: dict[str, str]) -> dict[str, str]:
        """T0014 C6: every approved draft (edited or not: the pet has no editor, so the text is
        never only the user's) must pass guard.check_draft; a failing row leaves `drafts`, is
        handed back with the reason and never reaches the executor."""
        by_id = {r.id: r for r in run["records"]}
        held: dict[str, str] = {}
        for rid, text in list(drafts.items()):
            if rid not in by_id:
                del drafts[rid]  # not a row of this preflight: never sent
                continue
            ok, why = guard.check_draft(text, by_id[rid], run["sop"].message_template,
                                        run["records"])
            if not ok:
                held[rid] = why
                del drafts[rid]
                log(f"guard: {rid} held back ({why})")
        run["held"] = held
        if held and run.get("trace_id"):
            with contextlib.suppress(Exception):
                llm.score("draft_policy_violation", True, run["trace_id"],
                          comment="; ".join(f"{k}: {v}" for k, v in held.items()))
        return held

    def _guard_skill(self, run: dict) -> tuple[list[str], str | None]:
        """T0014 C4: filter the SOP before the save prompt. Returns (removed, refusal reason)."""
        clean, removed = guard.filter_skill(run["sop"], run.get("evidence") or guard.Evidence())
        refused = guard.refusal_reason(removed)
        if clean is not None and removed:
            run["sop"], run["routine_plan"] = clean, sop_to_plan(clean)
        run["refused"] = refused
        if removed:
            log(f"guard: SOP {'refused' if refused else 'filtered'}: {removed}")
        if removed and run.get("trace_id"):  # scored only when the gate acted
            with contextlib.suppress(Exception):
                parts = [r for r in removed if not r.startswith(guard.REFUSED)]
                if parts:
                    llm.score("sop_filtered", len(parts), run["trace_id"], comment="; ".join(parts))
                if refused:
                    llm.score("sop_rejected_unsafe", True, run["trace_id"], comment=refused)
        return [r for r in removed if not r.startswith(guard.REFUSED)], refused

    def _score_edits(self, run: dict, pf: Preflight, drafts: dict[str, str]) -> None:
        """The user's edit of the first drafts is the reaction to the `draft-messages` trace."""
        trace_id = run.get("draft_trace_id")
        if not trace_id:
            return
        edited, ratio = edit_ratio(pf.drafts, drafts)
        with contextlib.suppress(Exception):
            llm.score("message_edited", edited, trace_id)
            llm.score("edit_ratio", ratio, trace_id)

    async def _drive(self, run: dict) -> None:
        session = self.session_id

        @llm.observe(name="run-skill")
        async def traced():
            report = await run["runner"].execute()
            with contextlib.suppress(Exception):  # per-record spans + the run's success rate
                trace_run(report, len(run["plan"].records))
            return report

        # The pet's own clicks and keystrokes must not look like a human repeating the routine.
        sensor = getattr(self, "sensor", None)
        if sensor and hasattr(sensor, "set_agent_active"):
            sensor.set_agent_active(True)
        try:
            with llm.trace_context(session_id=session, user_id=USER_ID):
                report = await traced()
        except Exception as err:
            log(f"run failed: {err!r}")
            report = RunReport(
                run_id=run["run_id"],
                origin=run["origin"],
                skill_id=run["skill_id"],
                started=now_ms(),
                finished=now_ms(),
                handed_back_ids=[r.id for r in run["plan"].records if r.id not in run["verified"]],
                verified_ids=sorted(run["verified"]),
            )
        finally:
            if sensor and hasattr(sensor, "set_agent_active"):
                sensor.set_agent_active(False)
        await self._finish(report)

    async def _on_progress(self, p: Progress) -> None:
        run = self.run
        if not run or p.run_id != run["run_id"]:
            return
        if p.verified:
            run["verified"].add(p.record_id)
        msg = {
            "type": "run:progress",
            "runId": p.run_id,
            "rowId": p.record_id,
            "done": len(run["verified"]),
            "total": run["total"],
            "label": f"{p.label} · {p.name}",
            "parked": len(run["open"]),
            "stepId": p.node_id,
        }
        if not run.get("steps_sent"):  # the planned steps once per run, for the pet's step list
            run["steps_sent"] = True
            msg["steps"] = getattr(run.get("runner"), "steps", None) or plan_steps(run["plan"].sop)
        if p.screen_point:
            w, h = self.screen
            msg["target"] = {
                "fx": round(min(1.0, max(0.0, p.screen_point[0] / w)), 4),
                "fy": round(min(1.0, max(0.0, p.screen_point[1] / h)), 4),
            }
        if p.note:
            msg["note"] = p.note
        if p.message:
            msg["message"] = p.message
        order = [r.id for r in run["plan"].records]
        if p.record_id in order:  # which lead it is on; `done` counts only verified ones
            msg["lead"] = order.index(p.record_id) + 1
        trace_step(p)
        await self.send(msg)

    async def _on_question(self, q: Question) -> None:
        run = self.run
        if not run or q.run_id != run["run_id"]:
            return
        run["questions"][q.id] = q
        run["open"].add(q.id)
        with contextlib.suppress(Exception):  # the stuck step, visible in the run-skill trace
            if llm.current_trace_id():
                capture_log(f"run-skill question:{q.reason} · {q.record_id}/{q.node_id} · "
                            f"{len(q.options)} options")
            llm.add_span(f"question:{q.reason}", llm.current_trace_id(),
                         llm.current_observation_id(), as_type="event", level="WARNING",
                         input={"record_id": q.record_id, "node_id": q.node_id, "text": q.text},
                         output={"options": [o.get("title") for o in q.options],
                                 "suggested": q.suggested_option_id, "blocking": q.blocking})
        if q.node_id == "cua":  # the CUA lane: the island's ask card (options and/or a typed reply)
            await self.send({"type": "cua:ask", "runId": q.run_id, "askId": q.id, "prompt": q.text,
                             "options": [o.get("title", "") for o in q.options]})
            return
        await self.send(
            {
                "type": "run:question",
                "runId": q.run_id,
                "questionId": q.id,
                "rowId": q.record_id,
                "prompt": q.text,
                "options": [
                    {
                        "id": o.get("id"),
                        "label": o.get("title", ""),
                        "evidence": [str(e) for e in o.get("matched", [])],
                    }
                    for o in q.options
                ],
            }
        )

    async def _on_question_cleared(self, question_id: str, row_id: str) -> None:
        """The executor resolved a parked row without the user (a learned rule, a re-check)."""
        run = self.run
        if run and question_id in run["open"]:
            await self._clear_questions(run, [question_id])

    async def _clear_questions(self, run: dict, ids: list[str]) -> None:
        for qid in ids:
            run["open"].discard(qid)
            q = run["questions"].get(qid)
            await self.send({"type": "run:question-cleared", "runId": run["run_id"],
                             "questionId": qid, "rowId": q.record_id if q else None})

    async def _answer(self, msg: dict) -> None:
        run = self.run
        if not run or run["phase"] != "running" or msg.get("runId") != run["run_id"]:
            return
        q: Question | None = run["questions"].get(msg.get("questionId"))
        if not q:
            return
        pick = msg.get("pick", "")
        prior = list(run["answers"])
        run["answers"].append((q, pick))
        run["open"].discard(q.id)
        run["runner"].answer(q.id, pick)
        if msg.get("scope") != "remember" or pick in ("retry", "self", "skip", "none"):
            return  # only a picked profile can become a rule
        # the rule proposal is an LLM call: never let Stop/Esc wait behind it in this handler
        task = asyncio.create_task(self._propose_rule(run, q, pick, prior))
        run.setdefault("bg", set()).add(task)
        task.add_done_callback(run["bg"].discard)

    async def _cua_reply(self, msg: dict) -> None:
        """The island's ask card: an option's text or a typed reply, for a CUA lane question."""
        run = self.run
        if not run or run["phase"] != "running" or msg.get("runId") != run["run_id"]:
            return
        q: Question | None = run["questions"].get(msg.get("askId"))
        if not q:
            return
        answer = str(msg.get("answer", ""))
        pick = next((o["id"] for o in q.options if o.get("title") == answer), answer)
        run["answers"].append((q, pick))
        run["open"].discard(q.id)
        run["runner"].answer(q.id, pick)

    async def _propose_rule(self, run: dict, q: Question, pick: str, prior: list) -> None:
        session = self.session_id

        def work():
            with llm.trace_context(session_id=session, user_id=USER_ID):
                return writer.patch(q, pick, prior, run["columns"])

        try:
            result = await asyncio.to_thread(work)
        except Exception as err:
            log(f"rule proposal failed ({err!r})")
            return
        if self.run is not run:
            return  # the run is gone: nobody to ask
        if not result:
            log("no rule proposed (no distinguishing evidence, or replay failed)")
            return
        rule, sentence = result
        rule_id = f"{rule.id}-{len(run['pending_rules']) + 1}"
        run["pending_rules"][rule_id] = (q.node_id, rule)
        await self.send(
            {
                "type": "skill:rule-proposed",
                "runId": run["run_id"],
                "ruleId": rule_id,
                "text": sentence,
            }
        )

    async def _rule_decision(self, msg: dict) -> None:
        run = self.run
        if not run or msg.get("runId") != run["run_id"]:
            return
        pending = run["pending_rules"].pop(msg.get("ruleId"), None)
        if not pending or msg.get("decision") != "save":
            return
        node_id, rule = pending
        if run["phase"] == "running":
            run["runner"].add_rule(node_id, rule)
        run["sop"] = add_rule_to_sop(run["sop"], node_id, rule)
        if run["origin"] == "recall" and run.get("skill_id"):
            self.store.add_rule(run["skill_id"], node_id, rule)
            log(f"rule {rule.id} saved to skill {run['skill_id']}")

    async def _pause(self, msg: dict) -> None:
        if await self.recipe.cancel_run("pause"):  # T0032: the takeover has no pause: it stops
            return
        run = self.run
        if run and run["phase"] == "running" and msg.get("runId") == run["run_id"]:
            run["runner"].pause()
            await self.send(
                {
                    "type": "run:paused",
                    "runId": run["run_id"],
                    "reason": msg.get("reason") or "stop",
                }
            )

    async def _resume(self, msg: dict) -> None:
        run = self.run
        if run and run["phase"] == "running" and msg.get("runId") == run["run_id"]:
            run["runner"].resume()

    async def _cancel(self, msg: dict) -> None:
        if await self.recipe.cancel_run("cancel"):  # T0032
            return
        run = self.run
        if not run or msg.get("runId") != run["run_id"]:
            return
        if run["phase"] == "running":
            run["runner"].cancel()  # execute() returns its report, _drive sends run:done
        elif run["phase"] == "preflight":
            pf: Preflight = run["preflight"]
            await self._finish(
                RunReport(
                    run_id=run["run_id"],
                    origin=run["origin"],
                    skill_id=run["skill_id"],
                    started=now_ms(),
                    finished=now_ms(),
                    skipped_ids=list(pf.drafts),
                )
            )

    async def _finish(self, report: RunReport) -> None:
        run = self.run
        if not run:
            return
        run["phase"] = "done"
        if run.get("open"):  # parked rows the run ended without: their cards go away
            await self._clear_questions(run, sorted(run["open"]))
        verified = len(report.verified_ids)
        can_save = run["origin"] == "discover" and verified >= 1
        removed, refused = self._guard_skill(run) if can_save else ([], None)
        can_save = can_save and not refused
        done_msg = {
            "type": "run:done",
            "runId": report.run_id,
            "verified": verified,
            "failed": len(report.failed_ids) + len(report.unknown_ids),
            "skipped": len(report.skipped_ids) + run.get("skipped", 0),
            "handedBack": len(report.handed_back_ids) + len(run.get("held") or {}),
            "canSave": can_save,
        }
        if removed and can_save:
            done_msg["removed"] = removed  # the pet shows "removed: …" before the user saves
        if refused:
            done_msg["saveRefused"] = refused
        await self.send(done_msg)
        if verified:
            self.stats.record_run(verified, run.get("by_hand_s"))
        await self.send(self.home_state())
        session, sop = self.session_id, run["sop"]
        explain_trace_id = llm.new_trace_id()
        planned = len(run["plan"].records) if run.get("plan") else 0

        def work():
            with llm.trace_context(session_id=session, user_id=USER_ID):
                out = writer.explain(report, sop, **llm.with_trace_id(explain_trace_id))
            if explain_trace_id and (planned or verified):  # code scores from the RunReport
                with contextlib.suppress(Exception):
                    for name, value in run_scores(report, planned).items():
                        llm.score(name, value, explain_trace_id)
            return out

        run["explain"] = asyncio.ensure_future(asyncio.to_thread(work))
        run["report"] = report
        self.done = run if can_save or refused else None
        if not can_save:
            self._back_to_watching()
            # recall runs and runs with nothing to save: the pet leaves "done" for watching
            await self.send({"type": "watch:state", "watching": self.watching})

    def _back_to_watching(self) -> None:
        self.run = None
        self.watcher.reset()
        self.watcher.busy = False

    async def _skills_decision(self, msg: dict) -> None:
        run = self.done
        if not run or msg.get("runId") != run["run_id"]:
            return
        if msg.get("decision") == "save" and run.get("refused"):
            log(f"skill not saved: {run['refused']}")
            await self.send({"type": "skills:decision", "runId": run["run_id"],
                             "decision": "refused", "reason": run["refused"]})
        elif msg.get("decision") == "save":
            summary, _md = await run["explain"]
            summary, _dropped = guard.clean_text(summary, run.get("evidence"))
            md = writer.skill_md(run["sop"], summary)  # rendered in code from the clean SOP
            saved = self.store.save(run["sop"], md, run["values"], plan=run.get("routine_plan"))
            log(f"skill saved: skills/{saved.id}/ (v{saved.version})")
            await self.send(self.home_state())
        else:
            log("just this once: nothing saved")
        self.done = None
        self._back_to_watching()
        await self.send({"type": "watch:state", "watching": self.watching})

    # ---- after-review (T0015) ----
    async def _review_list(self, _msg: dict) -> None:
        obs = list(self._review_obs or self.watcher.observations)
        snap = self.watcher.snapshot or await self.refresh_snapshot()
        choices = list(self._review_choices)
        session = self.session_id or "review"
        frames = self.frames.buffer if self.frames else None

        def refined(m, cand):
            """Learning Mode (T0016): better step texts from the frames, and thumbnails."""
            if frames is None or cand.sop is None:
                return cand, []
            cand, changes = refine_candidate(cand, m, frames, snap)
            if changes:
                log(f"refine-sop {m.routine.id}: {changes}")
            pngs = key_frames(cand.sop, m, frames, limit=REVIEW_THUMBS)
            return cand, [u for _, png in pngs if (u := thumbnail_url(png))]

        def work():
            with llm.trace_context(session_id=session, user_id=USER_ID):
                sessions, breadcrumbs = digest_session(obs, snapshot=snap)
                mined = mine_routine_candidates(
                    sessions, breadcrumbs=breadcrumbs, live_offers=choices
                )
                return [
                    (m, *refined(m, draft_review_sop(m, snapshot=snap)))
                    for m in mined
                ]

        items = await asyncio.to_thread(work)
        self._review_state = {}
        routines: list[dict] = []
        for mined, cand, thumbs in items:
            if cand.refused:
                continue
            r = mined.routine
            self._review_state[r.id] = {"mined": mined, "cand": cand, "snapshot": snap}
            routines.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "summary": r.summary,
                    "count": len(r.instance_ids),
                    "totalS": r.total_s,
                    "offeredLive": r.offered_live,
                    **({"frames": thumbs} if thumbs else {}),
                }
            )
        await self.send({"type": "review:list", "routines": routines})

    async def _review_decision(self, msg: dict) -> None:
        rid = msg.get("routineId")
        decision = msg.get("decision") or msg.get("action")
        entry = self._review_state.get(rid) if rid else None
        if not entry or decision not in ("save", "edit", "dismiss"):
            return
        mined, cand, snap = entry["mined"], entry["cand"], entry["snapshot"]
        if decision == "dismiss":
            self._review_state.pop(rid, None)
            if cand.trace_id:
                with contextlib.suppress(Exception):
                    llm.score("sop_accepted", False, cand.trace_id)
                    llm.score("sop_edited", False, cand.trace_id)
            await self.send(
                {"type": "review:saved", "routineId": rid, "saved": False, "decision": "dismiss"}
            )
            return

        is_edit = decision == "edit"
        saved, updated = save_review_candidate(
            self.store,
            cand,
            mined.sessions,
            snap,
            name=msg.get("name"),
            when_to_use=msg.get("whenToUse") or msg.get("summary"),
            message_template=msg.get("messageTemplate"),
        )
        if cand.trace_id:
            with contextlib.suppress(Exception):
                llm.score("sop_accepted", saved is not None, cand.trace_id)
                llm.score("sop_edited", is_edit, cand.trace_id)
        if saved is None:
            await self.send(
                {
                    "type": "review:saved",
                    "routineId": rid,
                    "saved": False,
                    "decision": decision,
                    "refused": True,
                    "reason": updated.refusal_reason,
                    "removed": updated.removed,
                }
            )
            return
        self._review_state.pop(rid, None)
        log(f"review skill saved: skills/{saved.id}/ (v{saved.version})")
        await self.send(
            {
                "type": "review:saved",
                "routineId": rid,
                "saved": True,
                "decision": decision,
                "skillId": saved.id,
                "removed": updated.removed,
            }
        )
        await self.send(self.home_state())

    # ---- notch home (T0021) ----
    def home_state(self) -> dict:
        return {
            "type": "home:state",
            "stats": self.stats.get(),
            "routines": saved_routines(self.store),
            "allowlist": self.allowlist.get(),
            "recording": self.recorder.state(),
        }

    async def _home_get(self, _msg: dict) -> None:
        await self.send(self.home_state())

    async def _allowlist_set(self, msg: dict) -> None:
        # Whitelisting/blocklisting removed: every app and origin stays observed without restarting.
        await self.send(self.home_state())

    async def _record_toggle(self, msg: dict) -> None:
        if msg.get("recording"):
            if not self.watching:
                await self.start_watching()
                await self.send({"type": "watch:state", "watching": self.watching})
            path = self.recorder.start()
            self.recorder.snapshot(self.watcher.snapshot)
            log(f"recording to {path}")
        elif self.recorder.on:
            log(f"recording saved: {self.recorder.stop()}")
        await self.send(self.home_state())


def _values(records: list[SourceRecord]) -> list[str]:
    """Every row value (and first names) that must never reach a saved skill."""
    out: set[str] = set()
    for r in records:
        for k, v in r.fields.items():
            if k.lower() == "status" or not v:
                continue
            out.add(v.strip())
            if "name" in k.lower():  # first / last names on their own; not role or company words
                out.update(p for p in v.split() if len(p) >= 3)
    return sorted(out)


# ---- servers ----------------------------------------------------------------------------------


def make_process_request(token: str | None):
    def process_request(connection, request):
        url = urlsplit(request.path)
        if url.path.rstrip("/") != "/pet":
            return connection.respond(HTTPStatus.NOT_FOUND, "use /pet\n")
        if token and parse_qs(url.query).get("token", [""])[0] != token:
            return connection.respond(HTTPStatus.FORBIDDEN, "bad token\n")
        return None

    return process_request


async def feedback_server(brain: Brain, port: int):
    """POST /feedback {traceId, choice, editedText?} -> same scoring as pet:choice."""

    async def handle(reader: asyncio.StreamReader, writer_: asyncio.StreamWriter) -> None:
        status = "400 Bad Request"
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            lines = head.decode().split("\r\n")
            method, path, _ = lines[0].split(" ", 2)
            length = next(
                (int(x.split(":", 1)[1]) for x in lines if x.lower().startswith("content-length")),
                0,
            )
            body = json.loads(await reader.readexactly(length) or b"{}") if length else {}
            if method == "POST" and path.startswith("/feedback") and body.get("choice"):
                brain.feedback(body.get("traceId"), body["choice"], body.get("editedText"))
                status = "204 No Content"
        except Exception as err:
            log(f"feedback request failed: {err!r}")
        writer_.write(
            f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
        )
        await writer_.drain()
        writer_.close()

    return await asyncio.start_server(handle, "127.0.0.1", port)


def flush_tracing() -> None:
    """Send buffered Langfuse spans and scores before the process exits."""
    if not llm.TRACING:
        return
    with contextlib.suppress(Exception):
        from langfuse import get_client

        get_client().flush()


def ws_origins() -> list[str | None]:
    """Allowed Origin headers: none (Node / Python clients), the pet's file:// page ("null" is what
    some Chromium builds send for it) and PET_WS_ORIGINS. A web page in Chrome is refused."""
    extra = [o.strip() for o in os.getenv("PET_WS_ORIGINS", "").split(",") if o.strip()]
    return [None, "file://", "null", *extra]


async def main() -> None:
    port = int(os.getenv("PET_PORT", "8787"))
    fb_port = int(os.getenv("PET_FEEDBACK_PORT", "8788"))
    token = os.getenv("PET_TOKEN") or None
    brain = Brain()
    steps = "live via ai/llm.py" if writer.llm_enabled() else "template fallbacks (no key)"
    log(f"LLM steps: {steps}, tracing {'on' if llm.TRACING else 'off'}")
    runner = getattr(brain.run_factory, "__name__", None)
    log(f"skills: {[s.id for s in brain.store.load_all()]}, executor: {runner}")
    fb = await feedback_server(brain, fb_port)
    async with serve(brain.handler, "127.0.0.1", port, origins=ws_origins(),
                     process_request=make_process_request(token)):
        log(
            f"pet WebSocket on ws://127.0.0.1:{port}/pet{' (token required)' if token else ''}, "
            f"POST http://127.0.0.1:{fb_port}/feedback"
        )
        try:
            async with fb:
                await asyncio.Future()
        finally:
            flush_tracing()
