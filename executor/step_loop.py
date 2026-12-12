# ruff: noqa: E501
"""One step = observe -> act -> verify, over the lanes in order (routine rules 6 and 8).

    result = await run_step(node, ctx, lanes, confirm, cancel)

  observe  every lane captures the pre-state (url, target visible, field value, DOM fingerprint).
  act      lanes in order; a lane returns None for "not applicable" and the next one runs.
  verify   node.expect, or a default per verb, judged through the lane that acted:
             input/paste -> the field equals the slot value; click/submit -> state_changed
             (a click into a text field: nothing, the input after it is checked);
             navigate -> url_contains; write_field -> the cell equals the value.
           A failed verify first asks the lanes that can look (`detect_popup`, a Decisions-API Predicate on a
           screenshot) whether an unexpected dialog is in the way: yes -> raise UnexpectedScreen, the caller
           parks the row (nothing is clicked blindly). Never on the happy path, never for an irreversible step.
           Otherwise a failed verify moves to the next lane, EXCEPT for an irreversible step: once a lane acted
           on one, nothing else is tried (a second lane would send twice).
  rule 8   node.risk == "irreversible": `await confirm(node, ctx)` must be True before anything acts,
           else status "handed_back" (the record goes back to the human). No confirm = no.
  abort    the `cancel` Event is checked before every phase.

ok means "acted and (verified, or the verb has nothing to check)"; `verified` is True only when at
least one check passed. MissingInput (no value for the slot) propagates so the caller can park the record.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from brain.schema import Check, SopNode
from executor.drivers import BrowserDriver, DriverUnavailable, StepCtx, StepError
from executor.rules import MissingInput, resolve_slot

if TYPE_CHECKING:
    from executor.lanes import Lane


class UnexpectedScreen(MissingInput):
    """A verify check failed and an unexpected popup/dialog seems to block the page: park the row.
    (A MissingInput subclass, so callers that only know MissingInput park the row too.)"""


Confirm = Callable[[SopNode, StepCtx], Awaitable[bool]]


@dataclass
class StepResult:
    ok: bool
    lane: str  # the lane that acted ("" when none did)
    note: str
    verified: bool
    status: Literal["done", "failed", "handed_back", "cancelled"] = "done"
    attempts: list[str] = field(default_factory=list)  # "lane: what happened", in order, for the log


def default_checks(node: SopNode, ctx: StepCtx) -> list[Check]:
    verb = node.verb
    if verb in ("input", "paste") and node.target is not None:
        return [Check(kind="field_equals", target=node.target, value=ctx.value_for(node))]
    if verb == "write_field":
        header = node.field or ((node.target.hints or {}).get("field") if node.target else None)
        if header:
            return [Check(kind="field_equals", field=header, value=resolve_slot(node.slot, ctx.record, ctx.plan.drafts))]
        return []
    if verb == "navigate":
        url = BrowserDriver.nav_url(node, ctx)
        return [Check(kind="url_contains", value=url)] if url else [Check(kind="state_changed")]
    if verb == "click" and node.target is not None and node.target.role in ("textfield", "textbox"):
        return []  # focusing a field changes nothing visible; the input/paste after it is verified
    if verb in ("click", "submit", "input", "paste", None):
        return [Check(kind="state_changed")]
    if verb == "wait" and node.target is not None:
        return [Check(kind="target_visible", target=node.target)]
    return []  # read_field, focus_app, bare wait: nothing observable to check


async def _verify(lane: Lane, checks: list[Check], node: SopNode, ctx: StepCtx, pre: dict) -> str | None:
    """None when every check passes, else why the first failing one failed."""
    for check in checks:
        try:
            if not await lane.verify(check, node, ctx, pre):
                what = check.target.label if check.target and check.target.label else check.field or check.value
                return f"{check.kind} {what or ''}".strip()
        except (MissingInput, DriverUnavailable):
            raise
        except Exception as e:
            return f"{check.kind} raised {type(e).__name__}: {e}"[:120]
    return None


async def _popup_reason(lanes: list[Lane], node: SopNode, ctx: StepCtx) -> str | None:
    for lane in lanes:
        probe = getattr(lane, "detect_popup", None)
        if probe is None:
            continue
        try:
            if reason := await probe(node, ctx):
                return reason
        except Exception:
            continue  # a failed look must never turn into a failed step
    return None


async def run_step(node: SopNode, ctx: StepCtx, lanes: list[Lane], confirm: Confirm | None = None,
                   cancel: asyncio.Event | None = None) -> StepResult:
    attempts: list[str] = []

    def cancelled(phase: str) -> StepResult | None:
        if cancel is not None and cancel.is_set():
            return StepResult(False, "", f"cancelled before {phase}", False, "cancelled", attempts)
        return None

    if node.type == "DECIDE":
        return StepResult(False, "", "DECIDE is decided in code (executor/rules.py), not by a lane", False,
                          "failed", attempts)

    # -- observe
    if stop := cancelled("observe"):
        return stop
    pre: dict[str, dict] = {}
    for lane in lanes:
        try:
            pre[lane.name] = await lane.observe(node, ctx)
        except Exception:
            pre[lane.name] = {}
    checks = list(node.expect) or default_checks(node, ctx)  # before acting: a missing value raises MissingInput

    # -- rule 8
    irreversible = node.risk == "irreversible"
    if irreversible:
        if stop := cancelled("confirm"):
            return stop
        if confirm is None or not await confirm(node, ctx):
            return StepResult(False, "", "irreversible step not confirmed: handed back to the human", False,
                              "handed_back", attempts)

    # -- act + verify, lane by lane
    unavailable: DriverUnavailable | None = None
    popup_checked = False
    reached = False  # some lane really tried (not just "unavailable" / "not applicable")
    for lane in lanes:
        if stop := cancelled(f"act ({lane.name})"):
            return stop
        try:
            acted = await lane.act(node, ctx)
        except MissingInput:
            raise
        except DriverUnavailable as e:
            unavailable = e
            attempts.append(f"{lane.name}: unavailable ({e})")
            continue
        except Exception as e:
            reached = True
            attempts.append(f"{lane.name}: {type(e).__name__}: {e}"[:200])
            if irreversible and not (isinstance(e, StepError) and not e.dispatched):
                return StepResult(False, lane.name, "irreversible step failed mid-way; not retrying in another lane",
                                  False, "failed", attempts)
            continue
        if acted is None:
            attempts.append(f"{lane.name}: not applicable")
            continue
        reached = True
        if not acted.ok:
            attempts.append(f"{lane.name}: {acted.note or 'failed'}")
            continue
        if stop := cancelled(f"verify ({lane.name})"):
            stop.lane = lane.name
            return stop
        why = await _verify(lane, checks, node, ctx, pre.get(lane.name, {}))
        if why is None:
            attempts.append(f"{lane.name}: ok")
            return StepResult(True, lane.name, acted.note or "", bool(checks), "done", attempts)
        attempts.append(f"{lane.name}: verify failed ({why})")
        if not irreversible and not popup_checked:
            popup_checked = True  # one look per step, only now that a check failed
            if reason := await _popup_reason(lanes, node, ctx):
                raise UnexpectedScreen(f"{reason} (after {node.goal!r}: {why})")
        if irreversible:
            return StepResult(False, lane.name, f"acted but could not verify ({why}); not retrying an irreversible step",
                              False, "failed", attempts)

    if unavailable is not None and not reached:
        raise unavailable  # the tool itself is gone (Chrome not on 9222): the caller aborts the run
    return StepResult(False, "", "; ".join(attempts) or "no lane could do this step", False, "failed", attempts)
