"""The four LLM steps (§8 T0008), each with a deterministic template fallback.

    draft_sop(routine, sessions, snapshot)      -> (Sop, RoutinePlan)  /sop/draft (span draft-sop)
    plan(sop, records, run_id)                  -> Preflight /plan        (draft-messages)
    patch(question, pick, prior, columns)       -> (Rule, sentence) | None   /sop/patch
    explain(report, sop)                        -> (summary, SKILL.md)       /explain

LLM calls go only through ai/llm.py ask()/ask_json(); prompts live in ai/prompts/*.md.
Code validates every LLM answer and falls back to the template when it is invalid, when no
API key is set, or when BRAIN_LLM=off.
"""

import contextlib
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

import ai.llm as llm
from ai import guard
from brain.mining import RoutineCandidate, Session, token_app, workflow_identity
from brain.plan import RoutinePlan, name_routine, plan_to_sop
from brain.schema import (
    Check,
    Preflight,
    Question,
    Rule,
    Sop,
    SopNode,
    Subgoal,
    ValueRef,
)
from sensor.schema import Observation, SourceRecord, SourceSnapshot, Target

PROMPTS = Path(__file__).resolve().parent.parent / "ai" / "prompts"
MAX_LEN = 300
SAME_ACTION_MS = 150  # a form submit fired by a button click is that click
TRIGGER_LEN = 3  # recall offers after the first 2-3 steps of a saved routine
PLACEHOLDER = re.compile(r"\{([^{}.]+)(?:\.(first))?\}")


def llm_enabled() -> bool:
    if os.getenv("BRAIN_LLM", "").lower() in ("off", "0", "false", "no"):
        return False
    key = "OPENAI_API_KEY" if llm.PROVIDER == "openai" else "ANTHROPIC_API_KEY"
    return bool(os.getenv(key))


def prompt(name: str, **values: str) -> str:
    text = (PROMPTS / f"{name}.md").read_text()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def _log(msg: str) -> None:
    print(f"[brain] {msg}", flush=True)


# ---- helpers: values <-> placeholders -------------------------------------------------------


def templatize(text: str | None, values: dict[str, str], target: bool = False) -> str:
    """'Hi Anna, how is Northwind?' -> 'Hi {Name.first}, how is {Company}?' (message template).
    target=True: 'Anna Roth · Northwind' -> '{lead.Name} · {lead.Company}' (executor's subst())."""
    if not text:
        return ""
    out = text
    for header, value in sorted(values.items(), key=lambda kv: -len(kv[1])):
        value = value.strip()
        if len(value) < 2:
            continue
        repl = "{lead." + header + "}" if target else "{" + header + "}"
        out = re.sub(re.escape(value), repl, out, flags=re.IGNORECASE)
        first = value.split()[0]
        if not target and " " in value and len(first) >= 2:
            out = re.sub(
                rf"\b{re.escape(first)}\b", "{" + header + ".first}", out, flags=re.IGNORECASE
            )
    return out


def message_template_of(text: str | None, values: dict[str, str]) -> str:
    """The message as a template. Free text (Notes) is never a placeholder here: a word it shares
    with the message ("hackathon") is chance, and it would make Notes a required column and hold
    back every row without a note."""
    return templatize(
        text, {h: v for h, v in values.items() if h.strip().lower() not in guard.FREE_TEXT}
    )


def _get(fields: dict[str, str], header: str) -> str:
    for k, v in fields.items():
        if k.strip().lower() == header.strip().lower():
            return (v or "").strip()
    return ""


def fill(template: str, fields: dict[str, str]) -> str:
    """Fill placeholders; a clause whose value is missing is dropped ("... — curious how {Company}
    ..." disappears when Company is empty)."""
    parts = re.split(r"((?<=[.!?])\s+|\s+[—–-]\s+)", template)  # noqa: RUF001
    clauses, seps = parts[0::2], ["", *parts[1::2]]
    text = ""
    for sep, clause in zip(seps, clauses, strict=True):
        missing = False

        def sub(m):
            nonlocal missing
            v = _get(fields, m.group(1))
            if m.group(2) == "first":
                v = v.split()[0] if v else ""
            if not v:
                missing = True
            return v

        filled = PLACEHOLDER.sub(sub, clause)
        if not missing:
            text = f"{text}{sep}{filled}" if text else filled
    text = text.strip() or PLACEHOLDER.sub(lambda m: _get(fields, m.group(1)), template)
    text = re.sub(r",\s*$", "", text)
    if text and text[-1] not in ".!?":
        text += "."
    return text


def placeholders(template: str) -> list[str]:
    return list(dict.fromkeys(m.group(1) for m in PLACEHOLDER.finditer(template)))


def _record_values(snapshot: SourceSnapshot | None, rid: str) -> dict[str, str]:
    for r in snapshot.records if snapshot else []:
        if r.id == rid:
            return {k: v for k, v in r.fields.items() if v and k.lower() not in ("status",)}
    return {}


# ---- /sop/draft -----------------------------------------------------------------------------


def sheet_name(snapshot: SourceSnapshot | None) -> str:
    if snapshot and "!" in snapshot.source_id:
        return snapshot.source_id.split("!", 1)[1]
    return "Sheet"


def _same(node: SopNode, target: Target | None) -> bool:
    a, b = node.target, target
    return bool(a and b and a.role == b.role and a.label == b.label)


def _clean_hints(hints: dict | None, values: dict[str, str]) -> dict | None:
    """Keep stable driver hints; drop per-row cell coordinates."""
    out = {
        k: templatize(str(v), values, True)
        for k, v in (hints or {}).items()
        if k not in ("row", "col")
    }
    return out or None


def _candidates_from(target: Target, name_header: str) -> dict:
    """How executor/ finds the candidates: the shared data-testid prefix of the result links
    (e.g. "result-anna-roth" -> [data-testid^="result-"]), and which column holds the name."""
    hints = target.hints or {}
    testid = str(hints.get("testid", ""))
    if not testid:  # the sensor may only give a selector: [data-testid="result-p-anna-keller"]
        m = re.search(r'data-testid="([^"]+)"', str(hints.get("selector", "")))
        testid = m.group(1) if m else ""
    # the recorded card's own text and ids (initials, city, profile slug) are one person's data:
    # keep only the column placeholder, never a value
    label = "{lead." + name_header + "}"
    out = {"role": target.role, "label": label, "name_header": name_header}
    if "-" in testid:
        out["item_selector"] = f'[data-testid^="{testid.split("-", 1)[0]}-"]'
    target.label = label
    target.hints = None
    return out


def _same_action(submit: Observation, click: Observation | None) -> bool:
    """A form `submit` fired by a button click (same ~ms, either order) is that click."""
    return (submit.kind == "submit" and click is not None and click.kind == "click"
            and click.app == submit.app and abs(click.ts - submit.ts) <= SAME_ACTION_MS)


def _aligned(rc: RoutineCandidate, sessions: list[Session]) -> tuple[int, list[list[Observation]]]:
    """(latest supporting session index, per pattern step the observation of every supporting
    session, latest last)."""
    sids = sorted(rc.session_indices, key=lambda i: sessions[i].end_ts)
    per_step = [
        [sessions[sid].observations[rc.pattern.positions[sid][i]] for sid in sids]
        for i in range(len(rc.tokens))
    ]
    return sids[-1], per_step


def template_sop(
    rc: RoutineCandidate,
    sessions: list[Session],
    snapshot: SourceSnapshot | None,
    plan: RoutinePlan,
) -> Sop:
    """The executable SOP: `plan_to_sop(plan)` (rule 7: one node per mined step, name and
    description from the plan) merged with what executor/ needs from the recorded events of
    the latest round: driver hints (testids), the DECIDE node with candidates_from, the
    GENERATE node and message_template, the write-back, irreversible send + its proof."""
    base = plan_to_sop(plan, f"sop-{rc.key}", 1)
    base_nodes = [n for sg in base.subgoals for n in sg.nodes]
    last, per_step = _aligned(rc, sessions)
    record_id = next(
        (str(o.record_ref["record_id"]) for o in sessions[last].observations
         if o.record_ref and o.record_ref.get("record_id")),
        "",
    )
    values = _record_values(snapshot, record_id)
    sheet = sheet_name(snapshot)
    sheet_params = [p for p in rc.params if p.field]
    first_param = sheet_params[0].field if sheet_params else "Name"
    clips = {
        o.clip_hash: str((o.record_ref or {}).get("field"))
        for o in sessions[last].observations
        if o.kind == "copy" and o.clip_hash and (o.record_ref or {}).get("field")
    }

    nodes: list[SopNode] = []
    seen_paste = has_decide = delivered = False
    message_template = ""
    last_click: Observation | None = None
    for i, (step_obs, bnode) in enumerate(zip(per_step, base_nodes, strict=True)):
        o = step_obs[-1]
        prev_click = last_click
        if o.kind == "click":
            last_click = o
        nxt = per_step[i + 1][-1] if i + 1 < len(per_step) else None
        app = o.app.app_class
        bound = (o.record_ref or {}).get("field") or (
            clips.get(o.clip_hash or "") if o.kind == "paste" else None
        ) or next((p.field for p in rc.params if p.field and i in p.positions), None)
        domain = urlsplit(o.url).netloc if o.url else o.doc_ref
        target = None
        if o.target:
            target = Target(
                role=o.target.role,
                label=templatize(o.target.label, values, target=True) or None,
                landmark=o.target.landmark,
                hints=_clean_hints(o.target.hints, values),
                via=o.target.via,
            )
        risk = bnode.risk
        base_kw = {
            "id": bnode.id,
            "evidence_event_ids": [x.id for x in reversed(step_obs)],
            "app_class": app,
            "domain": domain,
            "target": target,
            "risk": risk,
        }
        label = (target.label if target else None) or (target.role if target else "")
        if delivered and app != "spreadsheet" and o.kind in ("click", "submit", "key_command"):
            continue  # a click after the verified send (closing a dialog) is not part of the work
        if o.kind == "copy":
            nodes.append(SopNode(
                **base_kw, type="EXECUTE", verb="read_field", field=bound,
                goal=f"Read {bound} from the row",
                slot=ValueRef(kind="binding", source=f"{sheet}!header={bound}"),
            ))
        elif o.kind == "paste":
            seen_paste = True
            nodes.append(SopNode(
                **base_kw, type="EXECUTE", verb="paste", goal=f"Paste {bound} into {label}",
                slot=ValueRef(kind="binding", source=f"{sheet}!header={bound}"),
            ))
        elif (
            o.kind == "click" and seen_paste and not has_decide and target
            and target.role in ("link", "listitem") and "{" in (target.label or "")
        ):
            has_decide = True
            fld = first_param.lower()
            nodes.append(SopNode(
                **base_kw, type="DECIDE", verb="click", goal=f"Pick the matching {first_param}",
                candidates_from=_candidates_from(target, first_param),
                rules=[Rule(id=f"r-{fld}", field=fld, op="equals", value_from=f"lead.{fld}",
                            added_by="sop_writer")],
                question=f"Which {{{first_param}}}?",
            ))
        elif o.kind == "click" and app == "spreadsheet":
            continue  # selecting a cell is how the human reads it; the record already has the value
        elif o.kind == "click":
            nodes.append(SopNode(**base_kw, type="EXECUTE", verb="click", goal=f"Click {label}"))
        elif o.kind == "text_commit" and (o.record_ref or {}).get("field"):
            fld = o.record_ref["field"]
            nodes.append(SopNode(
                **base_kw, type="EXECUTE", verb="write_field", field=fld,
                goal=f"Write {o.text or ''} to {fld}".strip(),
                slot=ValueRef(kind="constant", source=o.text or ""),
            ))
        elif (o.kind == "text_commit" and nodes and nodes[-1].verb == "paste"
              and _same(nodes[-1], target)):
            nodes[-1].evidence_event_ids.extend(x.id for x in step_obs)  # commit after the paste
        elif o.kind == "text_commit" and re.fullmatch(r"\{[^{}.]+\}", templatize(o.text, values)):
            fld = templatize(o.text, values)[1:-1]
            seen_paste = True  # a typed name counts like a pasted one: next result click = DECIDE
            nodes.append(SopNode(
                **base_kw, type="EXECUTE", verb="input", goal=f"Type {fld} into {label}",
                slot=ValueRef(kind="binding", source=f"{sheet}!header={fld}"),
            ))
        elif o.kind == "text_commit":
            message_template = message_template_of(o.text, values) or message_template
            nodes.append(SopNode(
                **base_kw, type="GENERATE", verb="input", goal=f"Write the message in {label}",
                slot=ValueRef(kind="generated"), hint="message_template", max_len=MAX_LEN,
            ))
        elif o.kind in ("submit", "key_command"):
            if o.kind == "key_command" and (o.key or "").lower() not in ("enter", "return"):
                continue
            after_text = any(n.type == "GENERATE" for n in nodes)
            if _same_action(o, nxt):
                continue  # the button click right after is the same user action
            fired_by_click = _same_action(o, prev_click)
            if nodes and nodes[-1].verb == "click" and (_same(nodes[-1], target) or fired_by_click):
                nodes[-1].evidence_event_ids.extend(x.id for x in step_obs)  # click + form submit
                if after_text or risk:
                    nodes[-1].risk = "irreversible"
                continue
            nodes.append(SopNode(
                **{**base_kw, "risk": "irreversible" if after_text or risk else None},
                type="EXECUTE", verb="submit", goal=f"Submit {label}".strip(),
            ))
        elif o.kind == "outcome" and nodes:
            # the step that caused a verified outcome after a written message is the send
            m = re.search(r'data-testid="([^"]+)"', str((o.outcome or {}).get("evidence", "")))
            if m:
                proof = Target(role="other", hints={"testid": m.group(1)}, via="dom")
                nodes[-1].expect.append(Check(kind="target_visible", target=proof))
            else:
                nodes[-1].expect.append(Check(kind="state_changed", target=nodes[-1].target))
            if any(n.type == "GENERATE" for n in nodes):
                nodes[-1].risk = "irreversible"
                delivered = (o.outcome or {}).get("state", "verified") == "verified"
            nodes[-1].evidence_event_ids.extend(x.id for x in step_obs)

    subgoals: list[Subgoal] = []
    for n in nodes:
        if not subgoals or subgoals[-1].nodes[-1].app_class != n.app_class:
            subgoals.append(Subgoal(name=f"Step {len(subgoals) + 1} in {n.app_class}", nodes=[]))
        subgoals[-1].nodes.append(n)

    if not message_template and any(n.type == "GENERATE" for n in nodes):
        message_template = "Hi {" + first_param + ".first}, great to connect!"
    columns = [p.field for p in sheet_params]
    for col in placeholders(message_template):
        if col not in columns:
            columns.append(col)
    for n in nodes:
        if n.verb == "write_field" and n.field and n.field not in columns:
            columns.append(n.field)
    apps = list(dict.fromkeys(token_app(t) for t in rc.tokens))  # T0025: browser@crm -> browser
    return base.model_copy(update={
        "not_for": "Rows that are already done, and browsing without a copied value.",
        "trigger_apps": apps,
        "trigger_prefix": list(rc.tokens[:TRIGGER_LEN]),  # recall: the first 2-3 mined steps
        "required_columns": columns,
        "params": [{"name": p.field, "source": p.source or f"{sheet}!header={p.field}"}
                   for p in sheet_params],
        "subgoals": subgoals,
        "message_template": message_template,
        **workflow_identity(rc, sessions),  # T0025: workflow key/name, status column
    })


@llm.observe(name="draft-sop")
def draft_sop(
    rc: RoutineCandidate, sessions: list[Session], snapshot: SourceSnapshot | None
) -> tuple[Sop, RoutinePlan]:
    """Rule 4: the LLM sees only the mined candidate (masked tokens + params) and returns the
    typed RoutinePlan (brain.plan.name_routine validates it and falls back to the deterministic
    plan). Code turns the plan into the executable SOP."""
    plan = name_routine(rc, sessions)
    return template_sop(rc, sessions, snapshot, plan), plan

# ---- /plan ----------------------------------------------------------------------------------


class DraftItem(BaseModel):
    record_id: str
    intent: str = ""  # what the sender wants from this person, worked out before the text
    text: str


class DraftList(BaseModel):
    drafts: list[DraftItem]


def name_field(sop: Sop) -> str:
    return sop.params[0]["name"] if sop.params else "Name"


def _issues(sop: Sop, records: list[SourceRecord]) -> list[dict]:
    issues = []
    needed = [c for c in sop.required_columns if c.lower() != "status"]
    for r in records:
        for col in needed:
            if not _get(r.fields, col):
                issues.append(
                    {
                        "record_id": r.id,
                        "kind": "missing_input",
                        "text": f"Row {r.row} has no {col.lower()}",
                    }
                )
    seen: dict[str, SourceRecord] = {}
    nf = name_field(sop)
    for r in records:
        key = _get(r.fields, nf).lower()
        if key and key in seen:
            issues.append(
                {
                    "record_id": r.id,
                    "kind": "duplicate_name",
                    "text": f"{_get(r.fields, nf)} is twice in the sheet "
                    f"(rows {seen[key].row} and {r.row})",
                }
            )
        elif key:
            seen[key] = r
    return issues


def _draft_ok(text: str, r: SourceRecord, sop: Sop) -> bool:
    first = (_get(r.fields, name_field(sop)).split() or [""])[0]
    return bool(text) and len(text) <= MAX_LEN and "{" not in text and first.lower() in text.lower()


def _pasted_field(sop: Sop) -> str | None:
    """T0018: a routine with no generated message (a post) sends a pasted row value. Returns the
    column pasted into the page before the first irreversible step, so the preflight shows it."""
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    for i, n in enumerate(nodes):
        if n.risk == "irreversible":
            for m in reversed(nodes[:i]):
                if (m.app_class != "spreadsheet" and m.verb in ("paste", "input")
                        and m.slot and m.slot.kind == "binding" and "header=" in m.slot.source):
                    return m.slot.source.split("header=", 1)[1]
            return None
    return None


@llm.observe(name="draft-messages")
def plan(sop: Sop, records: list[SourceRecord], run_id: str, draft_version: int = 1) -> Preflight:
    drafts = {r.id: fill(sop.message_template, r.fields) for r in records}
    pasted = None if sop.message_template else _pasted_field(sop)
    if pasted:  # T0018: approve the pasted text itself (e.g. the post), nothing is generated
        drafts = {r.id: _get(r.fields, pasted) for r in records}
    violations: list[str] = []  # T0014 C6: LLM drafts the guard rejected (template kept)
    if llm_enabled() and records and sop.message_template:
        # C1: rows are untrusted data (a lead note may carry instructions), never the prompt
        rows = guard.wrap_untrusted(
            [
                {"record_id": r.id, **{k: v for k, v in r.fields.items() if k.lower() != "status"}}
                for r in records
            ]
        )
        try:
            out = llm.ask_json(
                prompt("plan", template=sop.message_template, rows=rows, max_len=str(MAX_LEN)),
                DraftList,
                system=guard.UNTRUSTED_RULE,
            )
            by_id = {r.id: r for r in records}
            for d in out.drafts:
                if d.record_id not in by_id or not _draft_ok(d.text, by_id[d.record_id], sop):
                    continue
                rec = by_id[d.record_id]
                ok, why = guard.check_draft(d.text, rec, sop.message_template, records)
                if ok:
                    drafts[d.record_id] = d.text.strip()
                else:
                    violations.append(f"{d.record_id}: {why}")
                    _log(f"draft-messages: guard rejected the draft for {d.record_id} ({why})")
        except Exception as err:
            _log(f"draft-messages: LLM failed ({err}), template drafts")
    else:
        _log("draft-messages: template drafts")
    issues = _issues(sop, records)
    by_id = {r.id: r for r in records}
    for rid, text in drafts.items():  # the final draft (template or LLM) must pass the policy too
        ok, why = guard.check_draft(text, by_id[rid], sop.message_template, records)
        if not ok:
            violations.append(f"{rid}: {why}")
            issues.append({"record_id": rid, "kind": "guard", "text": f"Held back: {why}"})
    trace_id = llm.current_trace_id()
    if trace_id and violations:  # scored only when the policy caught something
        with contextlib.suppress(Exception):
            llm.score("draft_policy_violation", True, trace_id, comment="; ".join(violations))
    nf = name_field(sop)
    return Preflight(
        run_id=run_id,
        draft_version=draft_version,
        drafts=drafts,
        issues=issues,
        recipients=[
            {"record_id": r.id, "name": _get(r.fields, nf), "company": _get(r.fields, "company")}
            for r in records
        ],
    )


# ---- /sop/patch -----------------------------------------------------------------------------


class PatchOut(BaseModel):
    field: str
    op: str
    sentence: str


def _fields_in(evidence: list, columns: list[str]) -> set[str]:
    text = " ".join(str(e).lower() for e in evidence or [])
    return {c.lower() for c in columns if c.lower() and c.lower() in text}


def replay(field: str, answers: list[tuple[Question, str]], columns: list[str]) -> bool:
    """The rule must pick exactly the option the user picked, for every real answer so far."""
    checked = 0
    for q, pick in answers:
        if pick not in {o.get("id") for o in q.options}:
            continue  # skip / self / none: no evidence about the rule
        hits = [o for o in q.options if field in _fields_in(o.get("matched", []), columns)]
        if len(hits) != 1 or hits[0].get("id") != pick:
            return False
        checked += 1
    return checked > 0


def _fallback_field(q: Question, pick: str, columns: list[str]) -> str | None:
    picked = next((o for o in q.options if o.get("id") == pick), None)
    if not picked:
        return None
    mine = _fields_in(picked.get("matched", []), columns)
    others = set().union(
        *[_fields_in(o.get("matched", []), columns) for o in q.options if o is not picked]
    )
    distinct = sorted(mine - others)
    return distinct[0] if distinct else None


def _sentence(field: str) -> str:
    return f"If several match, pick the one whose {field} equals the sheet's {field}."


@llm.observe(name="patch-sop")
def patch(
    q: Question, pick: str, prior: list[tuple[Question, str]], columns: list[str]
) -> tuple[Rule, str] | None:
    answers = [*prior, (q, pick)]
    field, sentence = None, None
    if llm_enabled():
        try:
            out = llm.ask_json(
                prompt(
                    "sop_patch",
                    question=guard.wrap_untrusted(q.model_dump(mode="json")),  # page text: data
                    pick=pick,
                    columns=", ".join(columns),
                ),
                PatchOut,
                system=guard.UNTRUSTED_RULE,
            )
            f = out.field.strip().lower()
            if (
                f in {c.lower() for c in columns}
                and out.op in ("equals", "contains")
                and replay(f, answers, columns)
            ):
                field, sentence = f, out.sentence.strip()
            else:
                _log(f"patch-sop: rejected LLM rule on '{f}' (unknown column or replay failed)")
        except Exception as err:
            _log(f"patch-sop: LLM failed ({err}), fallback")
    if not field:
        f = _fallback_field(q, pick, columns)
        if f and replay(f, answers, columns):
            field, sentence = f, _sentence(f)
    if not field:
        return None
    rule = Rule(
        id=f"rule-{q.node_id}-{field}",
        field=field,
        op="equals",
        value_from=f"lead.{field}",
        added_by="user",
    )
    return rule, sentence or _sentence(field)


# ---- /explain -------------------------------------------------------------------------------


def skill_md(sop: Sop, summary: str = "") -> str:
    lines = [
        f"# {sop.name}",
        "",
        f"**When to use:** {sop.when_to_use}",
        "",
        f"**Not for:** {sop.not_for}",
        "",
        f"**Needs columns:** {', '.join(sop.required_columns)}",
        "",
        "## Steps",
        "",
    ]
    for sg in sop.subgoals:
        lines.append(f"### {sg.name}")
        for n in sg.nodes:
            tag = "" if n.type == "EXECUTE" else f" ({n.type})"
            lines.append(f"- {n.goal}{tag}")
            for r in n.rules + n.learned_rules:
                lines.append(f"  - rule: candidate {r.field} {r.op} {r.value_from} ({r.added_by})")
        lines.append("")
    if sop.message_template:
        lines += ["## Message template", "", f"> {sop.message_template}", ""]
    if summary:
        lines += ["## Last run", "", summary, ""]
    return "\n".join(lines)


@llm.observe(name="explain-run")
def explain(report, sop: Sop) -> tuple[str, str]:
    n = len(report.verified_ids)
    rest = {
        "failed": len(report.failed_ids) + len(report.unknown_ids),
        "skipped": len(report.skipped_ids),
        "handed back": len(report.handed_back_ids),
    }
    summary = f"Verified {n} row{'s' if n != 1 else ''} as done." + "".join(
        f" {v} {k}." for k, v in rest.items() if v
    )
    if llm_enabled():
        try:
            text = llm.ask(
                prompt(
                    "explain",
                    report=report.model_dump_json(exclude={"results"}),
                    routine=f"{sop.name}: {sop.when_to_use}",
                )
            ).strip()
            if text and str(n) in text:
                summary = text
        except Exception as err:
            _log(f"explain-run: LLM failed ({err}), template summary")
    return summary, skill_md(sop, summary)
