"""The four LLM steps (§8 T0008), each with a deterministic template fallback.

    draft_sop(candidate, instances, snapshot)   -> Sop       /sop/draft   (trace span draft-sop)
    plan(sop, records, run_id)                  -> Preflight /plan        (draft-messages)
    patch(question, pick, prior, columns)       -> (Rule, sentence) | None   /sop/patch
    explain(report, sop)                        -> (summary, SKILL.md)       /explain

LLM calls go only through ai/llm.py ask()/ask_json(); prompts live in ai/prompts/*.md.
Code validates every LLM answer and falls back to the template when it is invalid, when no
API key is set, or when BRAIN_LLM=off.
"""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

import ai.llm as llm
from brain.pipeline import TaskInstance, prefix_tokens, routine_key, sheet_name
from brain.schema import (
    Candidate,
    Check,
    Preflight,
    Question,
    Rule,
    Sop,
    SopNode,
    Subgoal,
    ValueRef,
)
from sensor.schema import SourceRecord, SourceSnapshot, Target

PROMPTS = Path(__file__).resolve().parent.parent / "ai" / "prompts"
MAX_LEN = 300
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


def template_sop(
    cand: Candidate, instances: list[TaskInstance], snapshot: SourceSnapshot | None
) -> Sop:
    """Build the typed SOP from the latest round, citing the matching events of both rounds."""
    by_id = {i.id: i for i in instances}
    rounds = [by_id[i] for i in cand.evidence_instance_ids if i in by_id]
    inst = rounds[-1]
    values = _record_values(snapshot, inst.record_id)
    sheet = sheet_name(snapshot)
    first_param = next((s.bound_field for s in inst.steps if s.bound_field), "Name")

    def evidence(token: str, own_id: str) -> list[str]:
        ids = [own_id]
        for other in rounds[:-1]:
            hit = next((s.obs.id for s in other.steps if s.token == token), None)
            if hit:
                ids.append(hit)
        return ids

    nodes: list[SopNode] = []
    seen_paste = has_decide = False
    message_template = ""
    for s in inst.steps:
        o = s.obs
        app = o.app.app_class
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
        base = {
            "id": f"n{len(nodes) + 1}",
            "evidence_event_ids": evidence(s.token, o.id),
            "app_class": app,
            "domain": domain,
            "target": target,
        }
        label = (target.label if target else None) or (target.role if target else "")
        if o.kind == "copy":
            nodes.append(
                SopNode(
                    **base,
                    type="EXECUTE",
                    verb="read_field",
                    field=s.bound_field,
                    goal=f"Read {s.bound_field} from the row",
                    slot=ValueRef(kind="binding", source=f"{sheet}!header={s.bound_field}"),
                )
            )
        elif o.kind == "paste":
            seen_paste = True
            nodes.append(
                SopNode(
                    **base,
                    type="EXECUTE",
                    verb="paste",
                    goal=f"Paste {s.bound_field} into {label}",
                    slot=ValueRef(kind="binding", source=f"{sheet}!header={s.bound_field}"),
                )
            )
        elif (
            o.kind == "click"
            and seen_paste
            and not has_decide
            and target
            and target.role in ("link", "listitem")
            and "{" in (target.label or "")
        ):
            has_decide = True
            field = first_param.lower()
            nodes.append(
                SopNode(
                    **base,
                    type="DECIDE",
                    verb="click",
                    goal=f"Pick the matching {first_param}",
                    candidates_from=_candidates_from(target, first_param),
                    rules=[
                        Rule(
                            id=f"r-{field}",
                            field=field,
                            op="equals",
                            value_from=f"lead.{field}",
                            added_by="sop_writer",
                        )
                    ],
                    question=f"Which {{{first_param}}}?",
                )
            )
        elif o.kind == "click" and app == "spreadsheet":
            continue  # selecting a cell is how the human reads it; the record already has the value
        elif o.kind == "click":
            nodes.append(SopNode(**base, type="EXECUTE", verb="click", goal=f"Click {label}"))
        elif o.kind == "text_commit" and (o.record_ref or {}).get("field"):
            fld = o.record_ref["field"]
            nodes.append(
                SopNode(
                    **base,
                    type="EXECUTE",
                    verb="write_field",
                    field=fld,
                    goal=f"Write {o.text or ''} to {fld}".strip(),
                    slot=ValueRef(kind="constant", source=o.text or ""),
                )
            )
        elif (
            o.kind == "text_commit"
            and nodes
            and nodes[-1].verb == "paste"
            and _same(nodes[-1], target)
        ):
            nodes[-1].evidence_event_ids.append(o.id)  # the field's commit after the paste
        elif o.kind == "text_commit" and re.fullmatch(r"\{[^{}.]+\}", templatize(o.text, values)):
            fld = templatize(o.text, values)[1:-1]
            nodes.append(
                SopNode(
                    **base,
                    type="EXECUTE",
                    verb="input",
                    goal=f"Type {fld} into {label}",
                    slot=ValueRef(kind="binding", source=f"{sheet}!header={fld}"),
                )
            )
        elif o.kind == "text_commit":
            message_template = templatize(o.text, values) or message_template
            nodes.append(
                SopNode(
                    **base,
                    type="GENERATE",
                    verb="input",
                    goal=f"Write the message in {label}",
                    slot=ValueRef(kind="generated"),
                    hint="message_template",
                    max_len=MAX_LEN,
                )
            )
        elif o.kind in ("submit", "key_command"):
            if o.kind == "key_command" and (o.key or "").lower() not in ("enter", "return"):
                continue
            after_text = any(n.type == "GENERATE" for n in nodes)
            if nodes and nodes[-1].verb == "click" and _same(nodes[-1], target):
                nodes[-1].evidence_event_ids.append(o.id)  # click on Send + form submit = one step
                if after_text:
                    nodes[-1].risk = "irreversible"
                continue
            nodes.append(
                SopNode(
                    **base,
                    type="EXECUTE",
                    verb="submit",
                    goal=f"Submit {label}".strip(),
                    risk="irreversible" if after_text else None,
                )
            )
        elif o.kind == "outcome" and nodes:
            # the step that caused a verified outcome after a written message is the send
            m = re.search(r'data-testid="([^"]+)"', str((o.outcome or {}).get("evidence", "")))
            if m:
                proof = Target(role="other", hints={"testid": m.group(1)}, via="dom")
                nodes[-1].expect.append(Check(kind="target_visible", target=proof))
            else:
                nodes[-1].expect.append(Check(kind="state_changed", target=target))
            if any(n.type == "GENERATE" for n in nodes):
                nodes[-1].risk = "irreversible"
            nodes[-1].evidence_event_ids.append(o.id)

    subgoals: list[Subgoal] = []
    for n in nodes:
        if not subgoals or subgoals[-1].nodes[-1].app_class != n.app_class:
            subgoals.append(Subgoal(name=f"Step {len(subgoals) + 1} in {n.app_class}", nodes=[]))
        subgoals[-1].nodes.append(n)

    if not message_template and any(n.type == "GENERATE" for n in nodes):
        message_template = "Hi {" + first_param + ".first}, great to connect!"
    columns = [p["name"] for p in cand.params]
    for col in placeholders(message_template):
        if col not in columns:
            columns.append(col)
    for n in nodes:
        if n.verb == "write_field" and n.field and n.field not in columns:
            columns.append(n.field)
    return Sop(
        id=f"sop-{routine_key(inst.tokens)}",
        version=1,
        name=f"{sheet} routine",
        when_to_use=f"For each open row in {sheet}: "
        + ", then ".join(
            n.goal.lower()
            for n in nodes
            if n.type != "EXECUTE" or n.verb in ("paste", "submit", "write_field")
        ),
        not_for="Rows that are already done, and browsing without a copied value.",
        trigger_apps=inst.apps(),
        trigger_prefix=prefix_tokens(inst.tokens),
        required_columns=columns,
        params=[{"name": p["name"], "source": p["source"]} for p in cand.params],
        subgoals=subgoals,
        message_template=message_template,
    )


def validate_sop(sop: Sop, ref: Sop, allowed_ids: set[str], columns: list[str]) -> list[str]:
    errors = []
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    ref_nodes = [n for sg in ref.subgoals for n in sg.nodes]
    if [n.id for n in nodes] != [n.id for n in ref_nodes]:
        errors.append("nodes added, removed or reordered")
    for n in nodes:
        if not n.evidence_event_ids:
            errors.append(f"{n.id}: no evidence")
        bad = [e for e in n.evidence_event_ids if e not in allowed_ids]
        if bad:
            errors.append(f"{n.id}: unknown evidence {bad}")
    if any(n.type == "DECIDE" for n in ref_nodes) and not any(n.type == "DECIDE" for n in nodes):
        errors.append("DECIDE node missing")
    ref_by_id = {n.id: n for n in ref_nodes}
    for n in nodes:
        r = ref_by_id.get(n.id)
        if r and (n.verb != r.verb or n.domain != r.domain or (n.risk and not r.risk)):
            errors.append(f"{n.id}: verb, domain or risk changed")
    cols = {c.lower() for c in columns} | {c.lower() for c in ref.required_columns}
    for col in placeholders(sop.message_template):
        if col.lower() not in cols:
            errors.append(f"template uses unknown column {col}")
    return errors


def _events_text(instances: list[TaskInstance], ids: list[str]) -> str:
    lines = []
    for inst in instances:
        if inst.id not in ids:
            continue
        for s in inst.steps:
            o = s.obs
            lines.append(
                json.dumps(
                    {
                        "id": o.id,
                        "round": inst.id,
                        "app": o.app.app_class,
                        "kind": o.kind,
                        "target": o.target.label if o.target else None,
                        "field": s.bound_field,
                        "text": o.text,
                        "url": o.url,
                    }
                )
            )
    return "\n".join(lines)


@llm.observe(name="draft-sop")
def draft_sop(
    cand: Candidate, instances: list[TaskInstance], snapshot: SourceSnapshot | None
) -> Sop:
    ref = template_sop(cand, instances, snapshot)
    if not llm_enabled():
        _log("draft-sop: template fallback (no API key or BRAIN_LLM=off)")
        return ref
    allowed = {s.obs.id for i in instances if i.id in cand.evidence_instance_ids for s in i.steps}
    try:
        out = llm.ask_json(
            prompt(
                "sop_draft",
                draft=ref.model_dump_json(indent=1),
                events=_events_text(instances, cand.evidence_instance_ids),
            ),
            Sop,
        )
    except Exception as err:  # network, refusal, parse
        _log(f"draft-sop: LLM failed ({err}), template fallback")
        return ref
    # code owns identity and trigger fields
    out = out.model_copy(
        update={
            "id": ref.id,
            "version": 1,
            "trigger_apps": ref.trigger_apps,
            "trigger_prefix": ref.trigger_prefix,
            "required_columns": ref.required_columns,
            "params": ref.params,
        }
    )
    errors = validate_sop(out, ref, allowed, snapshot.columns if snapshot else [])
    if errors:
        _log(f"draft-sop: rejected LLM SOP ({'; '.join(errors[:3])}), template fallback")
        return ref
    return out


# ---- /plan ----------------------------------------------------------------------------------


class DraftItem(BaseModel):
    record_id: str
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


@llm.observe(name="draft-messages")
def plan(sop: Sop, records: list[SourceRecord], run_id: str, draft_version: int = 1) -> Preflight:
    drafts = {r.id: fill(sop.message_template, r.fields) for r in records}
    if llm_enabled() and records and sop.message_template:
        rows = "\n".join(
            json.dumps(
                {"record_id": r.id, **{k: v for k, v in r.fields.items() if k.lower() != "status"}}
            )
            for r in records
        )
        try:
            out = llm.ask_json(
                prompt("plan", template=sop.message_template, rows=rows, max_len=str(MAX_LEN)),
                DraftList,
            )
            by_id = {r.id: r for r in records}
            for d in out.drafts:
                if d.record_id in by_id and _draft_ok(d.text, by_id[d.record_id], sop):
                    drafts[d.record_id] = d.text.strip()
        except Exception as err:
            _log(f"draft-messages: LLM failed ({err}), template drafts")
    else:
        _log("draft-messages: template drafts")
    nf = name_field(sop)
    return Preflight(
        run_id=run_id,
        draft_version=draft_version,
        drafts=drafts,
        issues=_issues(sop, records),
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
                    "sop_patch", question=q.model_dump_json(), pick=pick, columns=", ".join(columns)
                ),
                PatchOut,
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
