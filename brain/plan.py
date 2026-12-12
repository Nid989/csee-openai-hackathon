"""Routine plan schema, deterministic builder, SOP round-trip, and LLM naming (rules 4, 7, 8).

    sop_to_plan(sop)                            -> RoutinePlan
    plan_to_sop(plan, base_sop_id, version)     -> Sop
    build_plan(candidate, sessions)             -> RoutinePlan  (0 LLM calls)
    name_routine(candidate, sessions)           -> RoutinePlan  (LLM + validation + fallback)
"""

import json
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

import ai.llm as llm
from ai import guard
from brain.mining import (
    Param,
    RoutineCandidate,
    Session,
    _extract_testid,
    is_password_observation,
    token_app,
)
from brain.schema import Check, Sop, SopNode, Subgoal, Target, ValueRef

PROMPTS = Path(__file__).resolve().parent.parent / "ai" / "prompts"

FallbackLane = Literal["api", "selector", "vision"]

KNOWN_ACTIONS = (
    "read_field",
    "write_field",
    "focus_app",
    "navigate",
    "click",
    "input",
    "paste",
    "submit",
    "wait",
)
KNOWN_ACTION_SET = frozenset(KNOWN_ACTIONS)
VALID_CHECK_KINDS = frozenset({"target_visible", "field_equals", "url_contains", "state_changed"})

_MESSAGING_TARGET_RE = re.compile(  # T0018: post, caption
    r"\b(message|msg|reply|chat|mail|compose|comment|dm|body|post|caption)\b", re.IGNORECASE
)
_SEND_TARGET_RE = re.compile(
    r"\b(send|submit|reply|post|publish|confirm|deliver)\b", re.IGNORECASE
)
_SENT_VERIFY_RE = re.compile(
    r"\b(sent|outgoing|delivered|message|thread)\b", re.IGNORECASE
)
_PERSON_OR_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class PlanTarget(BaseModel):
    role: str
    label: str | None = None
    testid: str | None = None
    selector: str | None = None
    field: str | None = None


class PlanVerify(BaseModel):
    kind: str
    target: PlanTarget | None = None
    value: str | None = None


class PlanParam(BaseModel):
    name: str
    source: str


class PlanStep(BaseModel):
    step: int
    app: str
    action: str
    target: PlanTarget
    fallback: list[FallbackLane]
    verify: PlanVerify | None = None
    irreversible: bool = False


class RoutinePlan(BaseModel):
    name: str
    description: str
    params: list[PlanParam] = []
    steps: list[PlanStep]


# ---- helpers ---------------------------------------------------------------------------------


def _llm_enabled() -> bool:
    if os.getenv("BRAIN_LLM", "").lower() in ("off", "0", "false", "no"):
        return False
    key = "OPENAI_API_KEY" if llm.PROVIDER == "openai" else "ANTHROPIC_API_KEY"
    return bool(os.getenv(key))


def _load_prompt(name: str, **values: str) -> str:
    text = (PROMPTS / f"{name}.md").read_text()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def _default_fallback(
    app: str, action: str, target: PlanTarget, via: str | None = None
) -> list[FallbackLane]:
    if via == "vision":
        return ["vision"]
    if app == "spreadsheet" or action in ("read_field", "write_field") or target.field:
        return ["api", "selector", "vision"]
    return ["selector", "vision"]


def _target_text(t: PlanTarget | None) -> str:
    if not t:
        return ""
    return " ".join(p for p in (t.role, t.label, t.testid, t.selector, t.field) if p)


def _verify_checks_sent_message(verify: PlanVerify | None) -> bool:
    if not verify:
        return False
    haystack = " ".join(
        p for p in (verify.value, _target_text(verify.target)) if p
    )
    return bool(_SENT_VERIFY_RE.search(haystack))


def mark_irreversible(steps: list[PlanStep]) -> list[PlanStep]:
    """Mark send/submit steps after messaging input or verifying a sent message as irreversible."""
    seen_messaging_input = False
    out: list[PlanStep] = []
    for step in steps:
        t_text = _target_text(step.target)
        # T0018: a pasted record value or a click into a post/message field is content input
        writes = step.action in ("input", "paste", "write_field") or (
            step.action == "click" and step.target and step.target.role == "textfield"
        )
        if writes and (
            _MESSAGING_TARGET_RE.search(t_text) or step.app in ("mail", "chat")
        ):
            seen_messaging_input = True

        is_send = step.action == "submit" or (
            step.action == "click"
            and step.target.role != "textfield"  # T0018: clicking into "Post text" is not a send
            and bool(_SEND_TARGET_RE.search(t_text))
        )
        irrev = step.irreversible or (
            is_send and (seen_messaging_input or _verify_checks_sent_message(step.verify))
        )
        out.append(step.model_copy(update={"irreversible": irrev}))
    return out


# ---- Sop <-> RoutinePlan round-trip (rule 7) -------------------------------------------------


def _sop_target_to_plan(target: Target | None, field: str | None = None) -> PlanTarget:
    if not target:
        return PlanTarget(role="other", field=field)
    hints = target.hints or {}
    return PlanTarget(
        role=target.role,
        label=target.label,
        testid=hints.get("testid"),
        selector=hints.get("selector"),
        field=field or hints.get("field"),
    )


def _plan_target_to_sop(
    pt: PlanTarget, app: str, fallback: list[FallbackLane]
) -> Target:
    hints: dict[str, str] = {}
    if pt.testid:
        hints["testid"] = pt.testid
    if pt.selector:
        hints["selector"] = pt.selector
    via: Literal["dom", "app", "ax", "vision"]
    if pt.testid or pt.selector:
        via = "dom"
    elif app == "spreadsheet" or pt.field or (fallback and fallback[0] == "api"):
        via = "app"
    elif fallback and fallback[0] == "vision":
        via = "vision"
    else:
        via = "dom" if app == "browser" else "ax"
    return Target(
        role=pt.role,
        label=pt.label,
        hints=hints or None,
        via=via,
    )


def sop_to_plan(sop: Sop) -> RoutinePlan:
    """Convert a typed Sop into a RoutinePlan (lossless for shared fields)."""
    steps: list[PlanStep] = []
    for sg in sop.subgoals:
        for node in sg.nodes:
            app = node.app_class or "other"
            action = node.verb or "click"
            target = _sop_target_to_plan(node.target, node.field)
            via = node.target.via if node.target else None
            verify: PlanVerify | None = None
            if node.expect:
                chk = node.expect[0]
                verify = PlanVerify(
                    kind=chk.kind,
                    target=_sop_target_to_plan(chk.target) if chk.target else None,
                    value=chk.value if chk.value is not None else chk.field,
                )
            steps.append(
                PlanStep(
                    step=len(steps) + 1,
                    app=app,
                    action=action,
                    target=target,
                    fallback=_default_fallback(app, action, target, via),
                    verify=verify,
                    irreversible=(node.risk == "irreversible"),
                )
            )
    params = [
        PlanParam(name=str(p.get("name", "")), source=str(p.get("source", "")))
        for p in sop.params
    ]
    return RoutinePlan(
        name=sop.name,
        description=sop.when_to_use,
        params=params,
        steps=steps,
    )


def plan_to_sop(plan: RoutinePlan, base_sop_id: str, version: int) -> Sop:
    """Convert a RoutinePlan back into a Sop (lossless for shared fields)."""
    subgoals: list[Subgoal] = []
    trigger_apps: list[str] = []
    required_columns: list[str] = [p.name for p in plan.params if p.name]

    for step in plan.steps:
        if step.app not in trigger_apps:
            trigger_apps.append(step.app)
        if step.target.field and step.target.field not in required_columns:
            required_columns.append(step.target.field)

        expect: list[Check] = []
        if step.verify:
            kind = step.verify.kind if step.verify.kind in VALID_CHECK_KINDS else "state_changed"
            chk_target = (
                _plan_target_to_sop(step.verify.target, step.app, step.fallback)
                if step.verify.target
                else None
            )
            expect.append(
                Check(
                    kind=kind,  # type: ignore[arg-type]
                    target=chk_target,
                    value=step.verify.value,
                )
            )

        verb = step.action if step.action in KNOWN_ACTION_SET else "click"
        slot: ValueRef | None = None
        if step.target.field and step.action in ("read_field", "paste", "input"):
            matching = next((p for p in plan.params if p.name == step.target.field), None)
            src = matching.source if matching else f"Sheet!header={step.target.field}"
            slot = ValueRef(kind="binding", source=src)

        label_desc = step.target.label or step.target.field or step.target.role
        node = SopNode(
            id=f"n{step.step}",
            goal=f"{verb.replace('_', ' ').capitalize()} {label_desc}".strip(),
            type="EXECUTE",
            app_class=step.app,
            verb=verb,  # type: ignore[arg-type]
            target=_plan_target_to_sop(step.target, step.app, step.fallback),
            field=step.target.field,
            slot=slot,
            expect=expect,
            risk="irreversible" if step.irreversible else None,
        )
        if not subgoals or subgoals[-1].nodes[-1].app_class != step.app:
            subgoals.append(Subgoal(name=f"Step {len(subgoals) + 1} in {step.app}", nodes=[]))
        subgoals[-1].nodes.append(node)

    return Sop(
        id=base_sop_id,
        version=version,
        name=plan.name,
        when_to_use=plan.description,
        not_for="",
        trigger_apps=trigger_apps,
        trigger_prefix=[],
        required_columns=required_columns,
        params=[{"name": p.name, "source": p.source} for p in plan.params],
        subgoals=subgoals,
        message_template="",
    )


# ---- Deterministic plan builder + LLM naming (rule 4) ----------------------------------------


def _action_for_token(app: str, kind: str, role_label: str, field: str | None) -> str:
    if kind == "copy":
        return "read_field"
    if kind == "paste":
        return "paste"
    if kind == "click":
        return "click"
    if kind == "text_commit":
        return "write_field" if (app == "spreadsheet" or field) else "input"
    if kind == "submit":
        return "submit"
    if kind == "key_command":
        return "submit" if ("enter" in role_label or "return" in role_label) else "click"
    if kind == "navigate":
        return "navigate"
    if kind == "focus":
        return "focus_app"
    if kind == "outcome":
        return "wait"
    return "click"


def _param_at_position(params: list[Param], pos_idx: int) -> Param | None:
    for p in params:
        if pos_idx in p.positions or p.position == pos_idx:
            return p
    return None


def _constant_or_masked_label(
    obs_list: list, param: Param | None, token_label: str
) -> str | None:
    if param:
        return "{" + param.name + "}"
    labels = [
        o.target.label.strip()
        for o in obs_list
        if o.target and o.target.label and not is_password_observation(o)
    ]
    if len(labels) == len(obs_list) and len(set(labels)) == 1:
        lbl = labels[0]
        if not _PERSON_OR_EMAIL_RE.search(lbl) and lbl != "[REDACTED]":
            return lbl
    return token_label or None


def build_plan(candidate: RoutineCandidate, sessions: list[Session]) -> RoutinePlan:
    """Build a deterministic RoutinePlan directly from a mined RoutineCandidate."""
    steps: list[PlanStep] = []
    for pos_idx, tok in enumerate(candidate.tokens):
        _app, kind, rest = tok.split("|", 2)
        app = token_app(tok)  # T0025: browser@crm -> browser
        role, tok_label = rest.split(":", 1)
        obs_list = [
            sessions[sid].observations[candidate.pattern.positions[sid][pos_idx]]
            for sid in candidate.session_indices
            if 0 <= sid < len(sessions)
        ]
        param = _param_at_position(candidate.params, pos_idx)
        field = param.field if param else None
        if not field and obs_list:
            ref_fields = [
                str(o.record_ref["field"])
                for o in obs_list
                if o.record_ref and o.record_ref.get("field")
            ]
            if ref_fields and len(set(ref_fields)) == 1:
                field = ref_fields[0]

        testids = [_extract_testid(o) for o in obs_list]
        testid = testids[0] if (testids and testids[0] and len(set(testids)) == 1) else None

        selectors = [
            str((o.target.hints or {}).get("selector", "")).strip()
            for o in obs_list
            if o.target and o.target.hints and o.target.hints.get("selector")
        ]
        selector = (
            selectors[0]
            if (len(selectors) == len(obs_list) and len(set(selectors)) == 1)
            else None
        )

        label = _constant_or_masked_label(obs_list, param, tok_label)
        action = _action_for_token(app, kind, tok_label, field)
        target = PlanTarget(
            role=role or "other",
            label=label,
            testid=testid,
            selector=selector,
            field=field,
        )
        verify: PlanVerify | None = None
        if kind == "outcome" and obs_list:
            outcome = obs_list[0].outcome or {}
            ev = str(outcome.get("evidence") or outcome.get("state") or "verified")
            verify = PlanVerify(kind="state_changed", value=ev)
            if steps and steps[-1].action in ("submit", "click"):
                steps[-1] = steps[-1].model_copy(update={"verify": verify})

        via = obs_list[0].target.via if (obs_list and obs_list[0].target) else None
        steps.append(
            PlanStep(
                step=pos_idx + 1,
                app=app,
                action=action,
                target=target,
                fallback=_default_fallback(app, action, target, via),
                verify=verify,
                irreversible=False,
            )
        )

    steps = mark_irreversible(steps)
    app_str = " -> ".join(candidate.apps) if candidate.apps else "workflow"
    param_names = [p.name for p in candidate.params]
    if param_names:
        desc = f"Repeat {app_str} routine for each {', '.join(param_names)} ({len(steps)} steps)."
    else:
        desc = f"Repeat {app_str} routine ({len(steps)} steps)."
    sheet_params = [p.field for p in candidate.params if p.field]
    each = sheet_params[0] if sheet_params else None
    if each and any(s.irreversible for s in steps):
        name = f"Message each {each} from the sheet"
    elif each:
        name = f"Repeat for each {each} in the sheet"
    else:
        name = f"{candidate.apps[-1].capitalize()} routine" if candidate.apps else "Desktop routine"

    return RoutinePlan(
        name=name,
        description=desc,
        params=[PlanParam(name=p.name, source=p.source or "observed") for p in candidate.params],
        steps=steps,
    )


def _validate_llm_plan(out: RoutinePlan, ref: RoutinePlan) -> bool:
    if not out.name.strip() or not out.description.strip():
        return False
    if len(out.steps) != len(ref.steps):
        return False
    for got, exp in zip(out.steps, ref.steps, strict=True):
        if got.step != exp.step or got.app != exp.app or got.action != exp.action:
            return False
        if got.action not in KNOWN_ACTION_SET:
            return False
    return True


@llm.observe(name="name-routine")
def name_routine(candidate: RoutineCandidate, sessions: list[Session]) -> RoutinePlan:
    """Name and describe a mined candidate using masked tokens and params only (rule 4)."""
    ref = build_plan(candidate, sessions)
    if not _llm_enabled():
        return ref
    masked_params = json.dumps([p.model_dump() for p in ref.params])
    try:
        out = llm.ask_json(
            _load_prompt(
                "name_routine",
                tokens=guard.wrap_untrusted(list(candidate.tokens)),  # labels, titles: data
                params=masked_params,
                draft_plan=ref.model_dump_json(indent=1),
            ),
            RoutinePlan,
            system=guard.UNTRUSTED_RULE,
        )
    except Exception:
        return ref
    if not _validate_llm_plan(out, ref):
        return ref
    # Never let the LLM drop irreversible flags or tamper with fallback lanes.
    merged_steps = [
        got.model_copy(
            update={
                "fallback": exp.fallback,
                "irreversible": got.irreversible or exp.irreversible,
            }
        )
        for got, exp in zip(out.steps, ref.steps, strict=True)
    ]
    return out.model_copy(update={"steps": mark_irreversible(merged_steps)})
