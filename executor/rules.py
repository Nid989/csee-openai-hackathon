# ruff: noqa: E501
"""Pure functions: slot values, DECIDE rule evaluation, evidence. No I/O, no LLM (PLAN §6.2/6.3)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from brain.schema import Rule, SopNode, ValueRef
from sensor.schema import SourceRecord

# candidate field -> sheet headers that describe the same thing (used for evidence ticks)
FIELD_ALIASES = {
    "company": ("company", "organisation", "organization", "employer"),
    "headline": ("role", "title", "headline", "position"),
    "location": ("location", "city"),
    "name": ("name", "full name"),
}


def norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def header_value(record: SourceRecord, header: str) -> str:
    """Field by header NAME, case-insensitive (so reordered columns and 'company' vs 'Company' work)."""
    want = norm(header)
    for k, v in record.fields.items():
        if norm(k) == want:
            return (v or "").strip()
    return ""


def lead_value(record: SourceRecord, value_from: str) -> str:
    """'lead.company' -> the record's Company cell. Also accepts a bare header name."""
    return header_value(record, value_from.split(".", 1)[1] if value_from.startswith("lead.") else value_from)


def first_name(s: str) -> str:
    return s.strip().split(" ")[0] if s.strip() else ""


def apply_transform(value: str, transform: str | None) -> str:
    if transform in (None, "", "identity"):
        return value
    if transform == "first_name":
        return first_name(value)
    if transform == "lower":
        return value.lower()
    raise ValueError(f"unknown transform: {transform}")


def source_header(source: str | None) -> str | None:
    """'Leads!header=Name' -> 'Name'."""
    if not source:
        return None
    m = re.search(r"header=(.+)$", source)
    return m.group(1).strip() if m else None


class MissingInput(Exception):
    def __init__(self, what: str) -> None:
        super().__init__(what)
        self.what = what


def resolve_slot(slot: ValueRef | None, record: SourceRecord, drafts: dict[str, str]) -> str:
    """The text a node types or pastes. Raises MissingInput when the record has no value for it."""
    if slot is None:
        raise MissingInput("no value defined for this step")
    if slot.kind == "constant":
        return slot.source or ""
    if slot.kind == "generated":
        text = drafts.get(record.id, "").strip()
        if not text:
            raise MissingInput("no approved draft for this record")
        return text
    if slot.kind == "binding":
        header = source_header(slot.source)
        value = header_value(record, header) if header else ""
        if not value:
            raise MissingInput(f"{header or slot.source} is empty")
        return apply_transform(value, slot.transform)
    raise MissingInput("unknown value source")


def render_template(template: str, record: SourceRecord) -> str:
    """Fallback when brain sent no draft: {first_name}, {name}, {company}, any header in braces."""
    values = {norm(k).replace(" ", "_"): v for k, v in record.fields.items()}
    values["first_name"] = first_name(header_value(record, "Name"))
    out = re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1).lower(), m.group(0)), template)
    if re.search(r"\{\w+\}", out):
        raise MissingInput("template has unresolved placeholders")
    return out


def subst(text: str | None, record: SourceRecord, selected: str | None = None) -> str | None:
    """Fill {lead.<header>} and {candidate} placeholders in hints and check values."""
    if text is None:
        return None
    out = re.sub(r"\{lead\.([^}]+)\}", lambda m: header_value(record, m.group(1)), text)
    if selected is not None:
        out = out.replace("{candidate}", selected).replace("{selected}", selected)
    return out


@dataclass
class Cand:
    id: str
    fields: dict[str, str]  # data-field name -> text, e.g. name, company, headline

    def get(self, name: str) -> str:
        return self.fields.get(name, "")


def rule_result(rule: Rule, cand: Cand, record: SourceRecord) -> bool | None:
    """True/False, or None when the rule cannot be evaluated (the sheet has no value to compare)."""
    want = norm(lead_value(record, rule.value_from))
    if not want:
        return None
    have = norm(cand.get(rule.field))
    if not have:
        return False
    return have == want if rule.op == "equals" else want in have


def name_matches(cands: list[Cand], record: SourceRecord, name_header: str = "Name") -> list[Cand]:
    want = norm(header_value(record, name_header))
    if not want:
        return list(cands)
    return [c for c in cands if not c.get("name") or norm(c.get("name")) == want]


def evidence(cand: Cand, record: SourceRecord) -> tuple[list[str], list[str]]:
    """Ticks for the question card: ('company matches', ...) and ('company differs', ...)."""
    matched, missed = [], []
    for fld, headers in FIELD_ALIASES.items():
        if fld == "name" or not cand.get(fld):
            continue
        want = next((norm(header_value(record, h)) for h in headers if header_value(record, h)), "")
        if not want:
            if fld == "company":
                missed.append("no company in the sheet")
            continue
        have = norm(cand.get(fld))
        (matched if have == want or want in have else missed).append(
            f"{fld} matches" if have == want or want in have else f"{fld} differs"
        )
    return matched, missed


@dataclass
class Decision:
    chosen: Cand | None = None
    remaining: list[Cand] = field(default_factory=list)  # candidates still in play
    pool: list[Cand] = field(default_factory=list)  # after the name filter
    used_rules: list[Rule] = field(default_factory=list)  # rules that narrowed the set
    by_learned: bool = False  # a learned rule made the final cut
    reason: str | None = None  # None | several_matches | no_match


def decide(cands: list[Cand], node: SopNode, record: SourceRecord) -> Decision:
    """Name filter, then rules, then learned rules. Exactly one left wins; otherwise ask."""
    name_header = (node.candidates_from or {}).get("name_header", "Name")
    pool = name_matches(cands, record, name_header)
    d = Decision(pool=pool, remaining=list(pool))
    if not pool:
        d.reason = "no_match"
        return d
    for rule in [*node.rules, *node.learned_rules]:
        if len(d.remaining) <= 1:
            break
        keep = []
        evaluable = False
        for c in d.remaining:
            r = rule_result(rule, c, record)
            evaluable = evaluable or r is not None
            if r is None or r:
                keep.append(c)
        if evaluable and len(keep) < len(d.remaining):
            d.remaining = keep
            d.used_rules.append(rule)
    if len(d.remaining) == 1:
        d.chosen = d.remaining[0]
        d.by_learned = any(r in node.learned_rules or r.added_by == "user" for r in d.used_rules)
    else:
        d.reason = "no_match" if not d.remaining else "several_matches"
    return d


def question_options(d: Decision, record: SourceRecord) -> tuple[list[dict], str | None]:
    options = []
    for c in d.remaining or d.pool:
        matched, missed = evidence(c, record)
        options.append({
            "id": c.id,
            "title": f"{c.get('name')} · {c.get('company')}".strip(" ·"),
            "detail": " · ".join(x for x in (c.get("headline"), c.get("location")) if x),
            "matched": matched,
            "missed": missed,
        })
    best = [o for o in options if o["matched"] and not o["missed"]]
    return options, (best[0]["id"] if len(best) == 1 else None)
