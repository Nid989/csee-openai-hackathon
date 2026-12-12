# ruff: noqa: E501
"""RunImpl: replays an approved typed SOP over the approved records (executor/api.py is the contract).

Per record, per SopNode: EXECUTE | DECIDE | GENERATE. Rules:
  * Every EXECUTE/GENERATE step goes through `step_loop.run_step` over the lanes (routine rule 6):
    API -> selector (Playwright / AppleScript) -> vision, each observe -> act -> verify. The lane that
    acted is reported in Progress ("via vision", "via api") and in the report's results.
  * DECIDE is code: name filter, rules, learned rules. Exactly one left -> go on; otherwise the record
    is PARKED (Question, blocking=False) and the run continues with the next record.
  * Irreversible steps (rule 8): `confirm` is True only for a record whose draft was approved in the
    preflight (`plan.drafts`); anything else is handed back, never sent. The send is verified (API state
    or the conversation DOM); only then "Sent" is written to the spreadsheet.
  * The ledger (run_id + record_id) makes a retry, resume or cancel unable to send twice.
  * pause() and cancel() reach into the running step through the step loop's cancel event: a paused
    step stops before its next phase and is redone after resume (a send is never redone: its delivery
    is checked instead); cancel() stops and counts the rest as skipped.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import time
from collections import deque
from dataclasses import dataclass

from brain.schema import Progress, Question, Rule, RunPlan, RunReport, SopNode, ValueRef
from executor.api import RunHooks
from executor.drivers import (
    BrowserDriver,
    Driver,
    DriverUnavailable,
    ExcelDriver,
    StepCtx,
    StepError,
    StepResult,
    infer_app_class,
)
from executor.excel import ExcelBook
from executor.lanes import Lane, SelectorLane, default_lanes
from executor.ledger import Ledger
from executor.notes import NotesBook
from executor.pdf import PdfBook  # T0024
from executor.rules import MissingInput, decide, header_value, question_options, subst
from executor.step_loop import StepResult as LaneResult
from executor.step_loop import UnexpectedScreen, run_step
from executor.suggest import UNSET, default_decide, suggest_profile
from sensor.notes import is_notes_source
from sensor.pdf import is_pdf_source  # T0024
from sensor.schema import SourceRecord

HAND_BACK = {"skip", "self", "none"}  # answers that give the record back to the human
RETRY = "retry"  # answer to a stuck step: run the record again from the start
SECONDS_SAVED_PER_RECORD = 165
_ENV = object()


def park_timeout_from_env() -> float | None:
    """PET_PARK_TIMEOUT_S: how long the run waits for answers once only parked rows are left
    (default 30 s for the demo; 0 or less = wait forever)."""
    try:
        t = float(os.getenv("PET_PARK_TIMEOUT_S", "30"))
    except ValueError:
        t = 30.0
    return t if t > 0 else None

def step_label(node: SopNode, rec: SourceRecord | None = None) -> str:
    """Short label of a step for the pet ("Click Search"). Without a record: the generic step."""
    if node.type == "DECIDE":
        return "Pick profile"
    if node.type == "GENERATE":
        return "Write message"
    what = (node.target.label if node.target and node.target.label else None) or node.field or ""
    if rec is not None and "{" in what:  # "Click {lead.Name}" -> "Click Jan Weber"
        what = subst(what, rec) or ""
    what = re.sub(r"\{[^{}]*\}", "", what).strip()  # never show a raw placeholder
    verb = VERB_LABEL.get(node.verb or "", "")
    if node.verb == "click" and node.target and node.target.role == "textfield":
        verb = "Click in"  # "Click in Message" (the box), not "Click Message" (the button)
    if not what:
        return node.goal[:28]
    return f"{verb} {what}".strip()


VERB_LABEL = {"navigate": "Open", "click": "Click", "input": "Type in", "paste": "Paste in",
              "submit": "Submit", "wait": "Wait for", "read_field": "Read", "focus_app": "Focus",
              "write_field": "Mark"}


class Cancelled(Exception):
    pass


class _Stop:
    """The step loop's cancel event: set while the run is cancelled or paused."""

    def __init__(self, run: RunImpl) -> None:
        self.run = run

    def is_set(self) -> bool:
        return self.run._cancelled or not self.run._running.is_set()


class AbortRun(Exception):
    pass


@dataclass
class Parked:
    record: SourceRecord
    node_id: str
    question_id: str
    sig: str
    rules_version: int
    answer: str | None = None


@dataclass
class _Pending:
    outcome: str  # verified | failed | unknown | parked | handed_back | skipped
    note: str | None = None


class _Announcer:
    """ctx.announce for one step: emit Progress once the target is located (marble moves first),
    except for a send, whose Progress waits for the verification result."""

    def __init__(self, run: RunImpl, rec: SourceRecord, node: SopNode, defer: bool) -> None:
        self.run, self.rec, self.node, self.defer = run, rec, node, defer
        self.announced = False
        self.point: tuple[float, float] | None = None

    async def __call__(self, point: tuple[float, float] | None) -> None:
        if self.announced:
            return
        self.announced = True
        self.point = point
        if self.defer:
            return
        await self.run._emit(self.rec, self.node, point)
        await asyncio.sleep(self.run.pace)


def _done_status(source_id: str | None) -> str:
    """The Status a verified record gets: a note "Posted" (T0018), an invoice "Booked" (T0024)."""
    if is_notes_source(source_id):
        return "Posted"
    return "Booked" if is_pdf_source(source_id) else "Sent"


def now_ms() -> int:
    return int(time.time() * 1000)


class RunImpl:
    def __init__(
        self,
        plan: RunPlan,
        hooks: RunHooks,
        *,
        drivers: list[Driver] | None = None,
        ledger: Ledger | None = None,
        workbook_path: str | None = None,
        pace: float = 0.25,
        park_timeout: float | None = _ENV,  # type: ignore[assignment]
        lanes: list[Lane] | None = None,
        decide=UNSET,
    ) -> None:
        self.plan = plan
        self._decide_fn = default_decide() if decide is UNSET else decide  # profile suggestion (Decisions API)
        self.hooks = hooks
        self.sop = plan.sop.model_copy(deep=True)  # learned rules live on this copy
        self.nodes: list[SopNode] = [n for sg in self.sop.subgoals for n in sg.nodes]
        self.ledger = ledger or Ledger()
        if drivers is None:
            book = (NotesBook(plan.source_id) if is_notes_source(plan.source_id)  # T0018
                    else PdfBook(plan.source_id) if is_pdf_source(plan.source_id)  # T0024
                    else ExcelBook(plan.source_id, workbook_path))
            browser, excel = BrowserDriver(), ExcelDriver(book)
            self.drivers: list[Driver] = [browser, excel]
            # API -> selector -> vision (rule 6); the selector and vision lanes share the run's page
            self.lanes: list[Lane] = lanes or default_lanes(browser.page, excel, browser=browser)
        else:  # tests / custom drivers: the selector lane over exactly these drivers
            self.drivers = drivers
            b = next((d for d in drivers if d.can_handle("browser", SopNode(id="", goal="", type="EXECUTE",
                                                                            verb="click"))), None)
            e = next((d for d in drivers if d is not b), None)
            self.lanes = lanes or [SelectorLane(b, e)]
        self.pace = pace
        self.park_timeout = park_timeout_from_env() if park_timeout is _ENV else park_timeout
        self._stop = _Stop(self)

        self._suggestions: dict[tuple, str | None] = {}
        self.outcomes: dict[str, str] = {}
        self.parked: dict[str, Parked] = {}
        self.results: list[dict] = []
        self.questions_asked = 0
        self.rules_used = 0
        self.summary_note = ""
        self._rules_version = 0
        self._cancelled = False
        self._running = asyncio.Event()
        self._running.set()
        self._wake = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._start_url = self._find_start_url()

    # ------------------------------------------------------------- control (api.py)
    def _poke(self) -> None:
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._wake.set)
        else:
            self._wake.set()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()
        self._poke()

    def cancel(self) -> None:
        self._cancelled = True
        self._running.set()
        self._poke()

    def answer(self, question_id: str, option_id: str) -> None:
        for p in self.parked.values():
            if p.question_id == question_id:
                p.answer = option_id
                self._poke()
                return

    def add_rule(self, node_id: str, rule: Rule) -> None:
        node = next((n for n in self.nodes if n.id == node_id and n.type == "DECIDE"), None)
        if node is None:
            decides = [n for n in self.nodes if n.type == "DECIDE"]
            node = decides[0] if len(decides) == 1 else None
        if node is None:
            return
        node.learned_rules.append(rule.model_copy(deep=True))
        self._rules_version += 1
        self._poke()

    async def _gate(self) -> None:
        while not self._running.is_set() and not self._cancelled:
            await self._running.wait()
        if self._cancelled:
            raise Cancelled

    # ------------------------------------------------------------- main loop
    async def execute(self) -> RunReport:
        self._loop = asyncio.get_running_loop()
        started = now_ms()
        try:
            await self._main_loop()
        except Cancelled:
            pass
        except AbortRun as e:
            self.summary_note = str(e)
            for rec in self.plan.records:
                self.outcomes.setdefault(rec.id, "failed")
        finally:
            for d in self.drivers:
                with contextlib.suppress(Exception):
                    await d.close()
        return self._report(started)

    async def _main_loop(self) -> None:
        queue = deque(self.plan.records)
        waited_since: float | None = None
        while not self._cancelled:
            await self._gate()
            answered = next((p for p in self.parked.values() if p.answer is not None), None)
            if answered:
                self.parked.pop(answered.record.id)
                if answered.answer in HAND_BACK:
                    self._done(answered.record, "handed_back", f"you chose {answered.answer}")
                else:
                    await self._process(answered.record, {answered.node_id: answered.answer})
                waited_since = None
                continue
            stale = next((p for p in self.parked.values() if p.rules_version != self._rules_version), None)
            if stale:  # a rule was added after it was parked: maybe it decides this one now
                stale.rules_version = self._rules_version
                await self._process(stale.record)
                continue
            if queue:
                await self._process(queue.popleft())
                continue
            if not self.parked:
                break
            waited_since = waited_since or time.monotonic()
            left = None if self.park_timeout is None else self.park_timeout - (time.monotonic() - waited_since)
            if left is not None and left <= 0:
                break
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), left)
            except TimeoutError:
                break

    def _find_start_url(self) -> str | None:
        for n in self.nodes:
            if infer_app_class(n) == "browser" and (n.verb == "navigate" or n.domain):
                url = BrowserDriver.nav_url(n, StepCtx(self.plan, SourceRecord(id="", row=0, fields={})))
                if url:
                    return url
        return None

    # ------------------------------------------------------------- per record
    def _done(self, rec: SourceRecord, outcome: str, note: str | None = None) -> None:
        self.outcomes[rec.id] = outcome
        if note:
            self.results.append({"record_id": rec.id, "node_id": "-", "ok": outcome == "verified",
                                 "via": "executor", "note": note})

    async def _process(self, rec: SourceRecord, forced: dict[str, str] | None = None) -> None:
        try:
            res = await self._run_record(rec, forced or {})
        except Cancelled:
            if rec.id not in self.parked:
                self.outcomes.setdefault(rec.id, "skipped")
            raise
        if res.outcome != "parked":
            was = self.parked.pop(rec.id, None)
            self._done(rec, res.outcome, res.note)
            if was is not None:  # resolved without the user (a learned rule, a re-check)
                await self._cleared(was.question_id, rec.id)

    async def _cleared(self, question_id: str, record_id: str) -> None:
        hook = getattr(self.hooks, "on_question_cleared", None)
        if hook:
            with contextlib.suppress(Exception):
                await hook(question_id, record_id)

    def _driver_for(self, node: SopNode) -> Driver:
        app_class = infer_app_class(node)
        for d in self.drivers:
            if d.can_handle(app_class, node):
                return d
        raise StepError(f"no driver can handle {app_class}/{node.verb}")

    @staticmethod
    def _is_send(node: SopNode) -> bool:
        if node.risk == "irreversible":
            return True
        return any(
            c.target and (c.target.hints or {}).get("testid") == "msg-sent" for c in node.expect
        )

    def _label(self, node: SopNode, rec: SourceRecord | None = None) -> str:
        return step_label(node, rec)

    async def _emit(self, rec: SourceRecord, node: SopNode, point=None, note=None, verified=False) -> None:
        p = Progress(
            run_id=self.plan.run_id, record_id=rec.id, name=header_value(rec, "Name") or rec.id,
            node_id=node.id, label=self._label(node, rec), screen_point=point, note=note, verified=verified,
        )
        with contextlib.suppress(Exception):
            await self.hooks.on_progress(p)

    def _log(self, rec: SourceRecord, node: SopNode, ok: bool, via: str, note: str | None) -> None:
        self.results.append({"record_id": rec.id, "node_id": node.id, "ok": ok, "via": via, "note": note})

    async def _park(self, rec: SourceRecord, node: SopNode, reason: str, text: str,
                    options: list[dict], suggested: str | None) -> _Pending:
        qid = f"{self.plan.run_id}:{rec.id}:{node.id}"
        sig = "|".join(o["id"] for o in options) + reason
        prev = self.parked.get(rec.id)
        self.parked[rec.id] = Parked(rec, node.id, qid, sig, self._rules_version)
        if prev is not None and prev.question_id != qid:  # the row now waits on another step
            await self._cleared(prev.question_id, rec.id)
        if prev is None or prev.question_id != qid or prev.sig != sig:
            q = Question(id=qid, run_id=self.plan.run_id, record_id=rec.id, node_id=node.id,
                         reason=reason, text=text, options=options, suggested_option_id=suggested,
                         blocking=False)
            self.questions_asked += 1
            with contextlib.suppress(Exception):
                await self.hooks.on_question(q)
            await self._emit(rec, node, note="parked: needs your answer, continuing with the next lead")
            self._log(rec, node, False, "executor", f"parked: {reason}")
        return _Pending("parked")

    async def _stuck(self, rec: SourceRecord, node: SopNode) -> _Pending:
        """Every lane missed a step (e.g. no "Message" button on this profile): park the lead with a
        question. "Try again" reruns the lead from the start (nothing was sent); "I'll do this one
        myself" hands it back; no answer within PET_PARK_TIMEOUT_S hands it back too."""
        name = header_value(rec, "Name") or rec.id
        what = self._label(node, rec)
        text = f"I couldn't do “{what}” for {name}. Do it yourself, or try again?"
        retry = {"id": RETRY, "title": "Try again", "detail": "", "matched": [], "missed": []}
        return await self._park(rec, node, "unexpected_screen", text, [retry], None)

    async def _check_expects(self, node: SopNode, drv: Driver, ctx: StepCtx) -> str | None:
        for check in node.expect:
            if check.kind == "target_visible" and (check.target and
                                                   (check.target.hints or {}).get("testid") == "msg-sent"):
                continue  # judged by the delivery verification, which also compares the text
            if not await drv.verify(check, ctx):
                what = check.target.label if check.target and check.target.label else check.field or check.value
                return f"expected {check.kind} {what or ''}".strip()
        return None

    async def _confirm(self, node: SopNode, ctx: StepCtx) -> bool:
        """Rule 8: an irreversible step may act only for a record approved in the preflight."""
        return ctx.record.id in self.plan.drafts

    async def _lane_step(self, node: SopNode, ctx: StepCtx) -> LaneResult:
        """One reversible step over the lanes; a pause mid-step redoes the step after resume."""
        while True:
            res = await run_step(node, ctx, self.lanes, self._confirm, self._stop)
            if res.status != "cancelled":
                return res
            await self._gate()  # raises Cancelled on cancel; returns on resume

    @staticmethod
    def _lane_note(res: LaneResult) -> str | None:
        return f"via {res.lane}" if res.ok and res.lane in ("api", "vision") else None

    async def _run_record(self, rec: SourceRecord, forced: dict[str, str]) -> _Pending:
        run_id = self.plan.run_id
        ctx = StepCtx(self.plan, rec, start_url=self._start_url)
        name = header_value(rec, "Name") or rec.id
        if (rec.status or "").strip().lower() in ("sent", "posted"):  # T0018: posted ideas
            return _Pending("skipped", f"already marked {rec.status.strip()} in the sheet")

        entry = self.ledger.get(run_id, rec.id)
        if not entry and (earlier := self.ledger.earlier(self.plan.source_id, rec.id, run_id)):
            if earlier["state"] == "verified":
                # an earlier run delivered it (maybe its Status write failed): never a second message
                return _Pending("skipped", "already sent in an earlier run (ledger)")
            # that run crashed mid-send or could not confirm it: take it over and check the conversation
            entry = self.ledger.mark(run_id, rec.id, "unknown", source=self.plan.source_id, record=rec.id,
                                     **{k: earlier.get(k) for k in ("url", "text", "target")})
        if entry:
            if entry["state"] == "verified":
                ctx.verified = True
            else:  # pending/unknown: never resend blindly, look at the conversation first
                drv = next((d for d in self.drivers if hasattr(d, "reconcile")), None)
                found = False
                # an entry from the CUA lane names no conversation: nothing to look at, so never guess
                if drv is not None and (entry.get("url") or entry.get("target")):
                    try:
                        found = await drv.reconcile(ctx, entry)
                    except DriverUnavailable as e:
                        raise AbortRun(str(e)) from e
                    except Exception:
                        found = False
                if not found:
                    self.ledger.mark(run_id, rec.id, "unknown")
                    return _Pending("unknown", "an earlier attempt may have sent this; not resending")
                self.ledger.mark(run_id, rec.id, "verified")
                ctx.verified = True
            if entry.get("status_written"):
                return _Pending("verified", "already sent and recorded (ledger)")
            # delivered but the sheet was not updated: only the write is missing
            return await self._finish_status(rec, ctx, resume=True)

        for i, node in enumerate(self.nodes):
            if not ctx.verified:
                await self._gate()
            try:
                if node.type == "DECIDE":
                    res = await self._decide(rec, node, i, ctx, forced)
                    if isinstance(res, _Pending):
                        return res
                    continue
                if node.verb == "write_field" and (not ctx.verified or (node.field or "").lower() == "status"):
                    continue  # the Status write happens once, after verification (_finish_status)
                is_send = self._is_send(node)
                ann = _Announcer(self, rec, node, defer=is_send)
                ctx.announce = ann
                if is_send:
                    res = await self._send(rec, node, ctx)
                    if isinstance(res, _Pending):
                        return res
                    note = "delivery verified" + (f" (via {res.lane})" if res.lane != "selector" else "")
                    await self._emit(rec, node, ann.point, note=note, verified=True)
                    self._log(rec, node, True, res.lane, f"delivery verified ({res.note})")
                    continue
                res = await self._lane_step(node, ctx)
                lane_note = self._lane_note(res)
                if not ann.announced or lane_note:
                    await self._emit(rec, node, ann.point, note=lane_note or (res.note if res.ok else None))
                self._log(rec, node, res.ok, res.lane or "-", res.note if res.ok else "; ".join(res.attempts))
                if not res.ok and ctx.verified:  # e.g. a stray click recorded after Send: the
                    continue  # message is delivered, so this step cannot change the outcome
                if not res.ok:  # every lane missed: ask the human, never drop the lead silently
                    return await self._stuck(rec, node)
            except MissingInput as e:  # incl. UnexpectedScreen: a dialog is in the way, park, never click blindly
                reason = "unexpected_screen" if isinstance(e, UnexpectedScreen) else "missing_input"
                return await self._park(rec, node, reason, f"{name}: {e.what}", [], None)
            except DriverUnavailable as e:
                raise AbortRun(str(e)) from e
        if not ctx.verified:
            return _Pending("unknown", "steps finished but no delivery was verified")
        return await self._finish_status(rec, ctx)

    async def _finish_status(self, rec: SourceRecord, ctx: StepCtx, resume: bool = False) -> _Pending:
        """Write Status "Sent" (header by name) once, only for a verified record."""
        node = next((n for n in self.nodes if n.verb == "write_field" and (n.field or "").lower() == "status"),
                    None) or SopNode(
            id="auto-status", goal="Mark the lead as Sent", type="EXECUTE", app_class="spreadsheet",
            verb="write_field", field="Status",  # T0018: a note is marked Posted (✅), a lead Sent
            slot=ValueRef(kind="constant", source=_done_status(self.plan.source_id)),
        )
        res = LaneResult(False, "", "not run", False, "failed")
        for _attempt in range(2):
            try:
                res = await self._lane_step(node, ctx)
            except Cancelled:
                res = await run_step(node, ctx, self.lanes, self._confirm)  # a verified row always gets its write
            except Exception as e:
                res = LaneResult(False, "", f"{type(e).__name__}: {e}"[:200], False, "failed")
            if res.ok:
                break
            await asyncio.sleep(0.4)
        await self._emit(rec, node, None, note=res.note if not res.ok else "marked Sent")
        self._log(rec, node, res.ok, res.lane or "excel", res.note)
        if res.ok:
            self.ledger.mark(self.plan.run_id, rec.id, "verified", status_written=True)
            return _Pending("verified", "resumed: wrote the missing Status" if resume else None)
        # delivered but the sheet write failed: still a verified delivery, the ledger remembers the rest
        return _Pending("verified", f"delivered; Status write failed ({res.note}); a resume will retry it")

    async def _send(self, rec: SourceRecord, node: SopNode, ctx: StepCtx):
        """The irreversible step: confirmed by the preflight approval, sent through ONE lane (the step
        loop never retries it in another lane), then verified before anything is written."""
        run_id = self.plan.run_id
        if not self.ledger.can_send(run_id, rec.id):
            return _Pending("unknown", "ledger blocks a second send")
        if not await self._confirm(node, ctx):
            self._log(rec, node, False, "-", "not approved in the preflight: handed back, never sent")
            return _Pending("handed_back", "irreversible step not approved: handed back, never sent")
        await self._gate()
        drv = self._driver_for(node)  # the browser: delivery is checked in the conversation DOM
        before = await drv.sent_count() if hasattr(drv, "sent_count") else 0
        url = await drv.current_url() if hasattr(drv, "current_url") else None
        self.ledger.mark(run_id, rec.id, "pending", url=url, text=ctx.message_text, target=ctx.selected,
                         source=self.plan.source_id, record=rec.id)
        try:
            res = await run_step(node, ctx, self.lanes, self._confirm, self._stop)
        except DriverUnavailable:
            self.ledger.mark(run_id, rec.id, "unknown")
            raise
        except MissingInput:
            self.ledger.discard(run_id, rec.id)
            raise
        if not res.lane:  # nothing reached the app: safe to forget
            self.ledger.discard(run_id, rec.id)
            if res.status == "handed_back":
                return _Pending("handed_back", res.note)
            if res.status == "cancelled":
                await self._gate()  # cancel raises; a pause before acting retries the send
                return await self._send(rec, node, ctx)
            self._log(rec, node, False, "-", "; ".join(res.attempts) or res.note)
            return await self._stuck(rec, node)  # nothing was sent, so "Try again" is safe
        # a lane acted: Sent only after verification (API state or the conversation DOM)
        verified = res.ok and res.verified
        if res.lane == "api":
            with contextlib.suppress(Exception):  # show the delivered message to the human
                await self._show_conversation(drv, ctx)
        elif hasattr(drv, "verify_delivery"):
            verified = await drv.verify_delivery(ctx, ctx.message_text, ctx.selected, sent_before=before)
            if verified:
                verified = await self._check_expects(node, drv, ctx) is None
        if not verified:
            self.ledger.mark(run_id, rec.id, "unknown")
            self._log(rec, node, False, res.lane, f"could not verify the delivery ({res.note})")
            await self._emit(rec, node, None, note="could not verify the delivery")
            return _Pending("unknown", "send acted but the message was not verified in the conversation")
        self.ledger.mark(run_id, rec.id, "verified", text=ctx.message_text, target=ctx.selected)
        ctx.verified = True
        return res

    async def _show_conversation(self, drv, ctx: StepCtx) -> None:
        if not (ctx.selected and ctx.start_url and hasattr(drv, "page")):
            return
        page = await drv.page(ctx)
        base = re.match(r"https?://[^/]+", ctx.start_url)
        if base:
            await page.goto(f"{base.group(0)}/messages/{ctx.selected}", wait_until="load")

    async def _decide(self, rec: SourceRecord, node: SopNode, index: int, ctx: StepCtx,
                      forced: dict[str, str]):
        drv = self._driver_for(node)
        name = header_value(rec, "Name") or rec.id
        cands = await drv.collect_candidates(node, ctx)
        d = decide(cands, node, rec)
        picked = None
        note = None
        if node.id in forced:
            picked = next((c for c in d.pool if c.id == forced[node.id]), None)
            if picked is None:
                return await self._park(rec, node, "several_matches", f"That profile is gone: who is {name}?",
                                        *question_options(d, rec))
            note = "you picked this profile"
        elif d.chosen is not None:
            picked = d.chosen
            if d.by_learned:
                note = "used your rule"
                self.rules_used += 1
                for r in d.used_rules:
                    r.uses += 1
                    hook = getattr(self.hooks, "on_rule_used", None)
                    if hook:
                        with contextlib.suppress(Exception):
                            await hook(r)
        else:
            options, suggested = question_options(d, rec)
            if suggested is None and d.reason == "several_matches":  # the user still confirms
                key = (rec.id, tuple(o["id"] for o in options))  # a re-check after a new rule: no second call
                if key not in self._suggestions:
                    self._suggestions[key] = await suggest_profile(self._decide_fn, rec, options)
                suggested = self._suggestions[key]
            if d.reason == "no_match" and not options:
                text = f"I couldn't find a profile for {name}."
                reason = "no_match"
            else:
                text = (f"Which {name} should I message?" if d.reason == "several_matches"
                        else f"None of the matches fit {name} (rules removed them all).")
                reason = d.reason or "several_matches"
            return await self._park(rec, node, reason, text, options, suggested)
        ctx.selected = picked.id
        nxt = self.nodes[index + 1] if index + 1 < len(self.nodes) else None
        opens = (nxt is not None and nxt.type == "EXECUTE" and nxt.verb in ("click", None) and nxt.target
                 and ((nxt.target.hints or {}).get("testid", "").startswith("result-")
                      or "{candidate}" in str((nxt.target.hints or {}).values())))
        point = None
        if not opens:
            res = await drv.open_candidate(picked, ctx)
            point = res.screen_point
        why = await self._check_expects(node, drv, ctx)
        if why:
            self._log(rec, node, False, drv.name, why)
            return _Pending("failed", f"{node.id}: {why}")
        await self._emit(rec, node, point, note=note or f"matched {picked.get('company')}".strip())
        self._log(rec, node, True, "rule" if d.by_learned else drv.name, note or f"picked {picked.id}")
        return StepResult(True, note, drv.name)

    # ------------------------------------------------------------- report
    def _report(self, started: int) -> RunReport:
        out: dict[str, list[str]] = {k: [] for k in ("verified", "failed", "unknown", "skipped", "handed_back")}
        for rec in self.plan.records:
            if rec.id in self.parked:
                out["handed_back"].append(rec.id)  # asked, never answered: never auto-picked
            else:
                out[self.outcomes.get(rec.id, "skipped")].append(rec.id)
        total = len(self.plan.records)
        v = len(out["verified"])
        parts = [f"{v} of {total} messages verified and marked Sent"]
        for k, label in (("failed", "failed"), ("unknown", "unconfirmed"), ("skipped", "skipped"),
                         ("handed_back", "handed back to you")):
            if out[k]:
                parts.append(f"{len(out[k])} {label}")
        if self.summary_note:
            parts.append(self.summary_note)
        return RunReport(
            run_id=self.plan.run_id, origin=self.plan.origin, skill_id=self.sop.id,
            started=started, finished=now_ms(),
            verified_ids=out["verified"], failed_ids=out["failed"], unknown_ids=out["unknown"],
            skipped_ids=out["skipped"], handed_back_ids=out["handed_back"],
            questions_asked=self.questions_asked, rules_used=self.rules_used, results=self.results,
            summary="; ".join(parts) + ".", seconds_saved_estimate=v * SECONDS_SAVED_PER_RECORD,
        )

