"""L1-L3 of the brain, plain code, 0 LLM calls (PLAN_Reconciled_V2 §3, §6.1, §8 T0008).

L1 normalize   drop agent/noise events, order by time
L2 bind        clip_hash copy -> paste carries the sheet record and header to the other app
L2 segment     one TaskInstance per record_id (interleaved A -> B -> A is fine)
L3 tokens      masked tokens: "app_class|kind|role:label", values replaced by <Header>
L3 detect      2 verified rounds on distinct records, similarity >= 0.75, copy -> paste flow
L3 match       saved skill: apps + prefix (>= 0.85) + required headers (any column order)
"""

import hashlib
import re
from dataclasses import dataclass, field

from rapidfuzz.distance import Levenshtein

from brain.schema import Candidate, Sop
from sensor.schema import Observation, SourceSnapshot

SIMILARITY_MIN = 0.75
MATCH_MIN = 0.85
NOISE_KINDS = {"focus", "idle", "selection", "navigate"}
DONE_STATUSES = {"sent", "done", "pending", "in progress"}


@dataclass
class Step:
    obs: Observation
    token: str
    record_id: str | None
    bound_field: str | None = None  # header the value came from (via record_ref or clip_hash)


@dataclass
class TaskInstance:
    id: str
    record_id: str
    steps: list[Step] = field(default_factory=list)
    verified: bool = False
    has_flow: bool = False  # a copy in one app was pasted into another app

    @property
    def tokens(self) -> list[str]:
        return [s.token for s in self.steps]

    @property
    def event_ids(self) -> list[str]:
        return [s.obs.id for s in self.steps]

    @property
    def last_ts(self) -> int:
        return self.steps[-1].obs.ts if self.steps else 0

    def apps(self) -> list[str]:
        out: list[str] = []
        for s in self.steps:
            if s.obs.app.app_class not in out:
                out.append(s.obs.app.app_class)
        return out


# ---- L1 + masking --------------------------------------------------------------------------


def normalize(observations: list[Observation]) -> list[Observation]:
    """Human, in-scope, meaningful events in time order. Agent events only verify runs."""
    kept = [o for o in observations if o.actor == "human" and o.kind not in NOISE_KINDS]
    return sorted(kept, key=lambda o: (o.ts, o.id))


def _record_values(snapshot: SourceSnapshot | None, record_id: str | None) -> dict[str, str]:
    if not snapshot or not record_id:
        return {}
    for r in snapshot.records:
        if r.id == record_id:
            return {k: v for k, v in r.fields.items() if v and len(v.strip()) >= 2}
    return {}


def mask(text: str | None, values: dict[str, str]) -> str:
    """Replace record values with <Header>, digits with #, lowercase. Keeps tokens value-free."""
    if not text:
        return ""
    out = text
    for header, value in sorted(values.items(), key=lambda kv: -len(kv[1])):
        out = re.sub(re.escape(value.strip()), f"<{header}>", out, flags=re.IGNORECASE)
        first = value.strip().split()[0]
        if " " in value.strip() and len(first) >= 2:
            out = re.sub(rf"\b{re.escape(first)}\b", f"<{header}.first>", out, flags=re.IGNORECASE)
    out = re.sub(r"\d", "#", out)
    # lowercase everything except the <Header> placeholders
    parts = re.split(r"(<[^<>]+>)", out)
    out = "".join(p if p.startswith("<") else p.lower() for p in parts)
    return out.strip()[:40]


def token_of(o: Observation, values: dict[str, str], bound_field: str | None) -> str:
    app = o.app.app_class
    if o.kind == "copy" or o.kind == "paste":
        what = f"<{bound_field}>" if bound_field else (o.target.role if o.target else "")
        return f"{app}|{o.kind}|{what}"
    if o.kind == "key_command":
        return f"{app}|key|{(o.key or '').lower()}"
    if o.kind == "outcome":
        state = (o.outcome or {}).get("state", "unknown")
        return f"{app}|outcome|{state}"
    if o.kind == "text_commit":
        field_name = (o.record_ref or {}).get("field")
        if field_name:
            return f"{app}|write|<{field_name}>"
        role = o.target.role if o.target else ""
        return f"{app}|text|{role}:{mask(o.target.label if o.target else '', values)}"
    role = o.target.role if o.target else ""
    label = mask(o.target.label if o.target else "", values)
    if role in ("link", "listitem") and "<" in label:
        # a result card ("AK <Name> <Role> <Company> Hamburg"): keep only the bound columns, so
        # initials and other per-record text do not make two rounds look different
        label = " ".join(dict.fromkeys(re.findall(r"<[^<>]+>", label)))
    return f"{app}|{o.kind}|{role}:{label}"


# ---- L2 bind + segment ---------------------------------------------------------------------


def segment(observations: list[Observation], snapshot: SourceSnapshot | None) -> list[TaskInstance]:
    """Group events into one TaskInstance per record. Unbound events go to the active record
    until its outcome is verified; after that only events that name the record attach."""
    clips: dict[str, tuple[str, str | None, str]] = {}  # clip_hash -> (record_id, field, app)
    instances: dict[str, TaskInstance] = {}
    active: str | None = None
    for o in normalize(observations):
        ref = o.record_ref or {}
        rid = ref.get("record_id")
        bound = ref.get("field")
        if o.kind == "copy" and o.clip_hash and rid:
            clips[o.clip_hash] = (str(rid), bound, o.app.app_class)
        if o.kind == "paste" and o.clip_hash in clips and not rid:
            rid, bound, src_app = clips[o.clip_hash]
            if rid in instances and src_app != o.app.app_class:
                instances[rid].has_flow = True
        if o.kind == "outcome" and (o.outcome or {}).get("record_id"):
            rid = str(o.outcome["record_id"])
        if rid:
            rid = str(rid)
            active = rid
        elif active and active in instances and not instances[active].verified:
            rid = active
        if not rid:
            continue  # noise before any record, or browsing after a finished round
        inst = instances.setdefault(rid, TaskInstance(id=f"ti-{rid}", record_id=rid))
        values = _record_values(snapshot, rid)
        inst.steps.append(Step(o, token_of(o, values, bound), rid, bound))
        if o.kind == "outcome" and (o.outcome or {}).get("state") == "verified":
            inst.verified = True
    for inst in instances.values():
        inst.steps = _collapse(inst.steps)
    return list(instances.values())


SAME_ACTION_MS = 150


def _same_target(a: Observation, b: Observation) -> bool:
    ta, tb = a.target, b.target
    return bool(ta and tb and ta.role == tb.role and ta.label == tb.label)


def _collapse(steps: list[Step]) -> list[Step]:
    """One user action = one step, whatever order the DOM reported it in:
    - a form `submit` fired by a button click (same ~ms, either order) is that click,
    - a field's `text_commit` after a paste into the same field is that paste,
    - immediate repeats (double clicks, re-copies) count once."""
    clicks = [s.obs for s in steps if s.obs.kind == "click" and s.obs.target
              and s.obs.target.role == "button"]
    out: list[Step] = []
    for s in steps:
        o = s.obs
        if o.kind == "submit" and any(abs(c.ts - o.ts) <= SAME_ACTION_MS and c.app.app_class
                                      == o.app.app_class for c in clicks):
            continue
        if (o.kind == "text_commit" and not (o.record_ref or {}).get("field")
                and any(p.obs.kind == "paste" and _same_target(p.obs, o) for p in out[-3:])):
            continue
        if out and out[-1].token == s.token and o.kind != "outcome":
            continue
        out.append(s)
    return out


# ---- L3 detector + matcher -----------------------------------------------------------------


def similarity(a: list[str], b: list[str]) -> float:
    return Levenshtein.normalized_similarity(a, b)


def prefix_tokens(tokens: list[str]) -> list[str]:
    """Prefix up to the distinguishing action: the first button click after the cross-app paste
    that is not on the page of the paste (e.g. "Message" on a profile, not the search button next
    to the pasted field). Copy + search alone could be research.

    `tokens` alone has no pages: the button right after the paste (its submit) is skipped when
    a link click (navigation) follows before the next button."""
    seen_paste = navigated = False
    for i, t in enumerate(tokens):
        if "|paste|" in t:
            seen_paste, navigated = True, False
        elif seen_paste and "|click|link:" in t:
            navigated = True
        elif seen_paste and navigated and "|click|button:" in t:
            return tokens[: i + 1]
    seen_paste = False
    for i, t in enumerate(tokens):  # no navigation after the paste: first button after it
        if "|paste|" in t:
            seen_paste = True
        elif seen_paste and "|click|button:" in t:
            return tokens[: i + 1]
    core = [t for t in tokens if "|outcome|" not in t]
    return core


def routine_key(tokens: list[str]) -> str:
    """Suppression key shared by discovery and recall of the same routine."""
    return hashlib.sha1("\n".join(prefix_tokens(tokens)).encode()).hexdigest()[:12]


def eligible_records(snapshot: SourceSnapshot | None, exclude: set[str]) -> list[str]:
    if not snapshot:
        return []
    out = []
    for r in snapshot.records:
        status = (r.status or _field(r.fields, "status") or "").strip().lower()
        if r.id in exclude or status in DONE_STATUSES:
            continue
        out.append(r.id)
    return out


def _field(fields: dict[str, str], name: str) -> str | None:
    for k, v in fields.items():
        if k.strip().lower() == name.lower():
            return v
    return None


def _params(inst: TaskInstance, sheet: str) -> list[dict]:
    seen = []
    for s in inst.steps:
        if (
            s.obs.kind == "copy"
            and s.bound_field
            and s.bound_field not in [p["name"] for p in seen]
        ):
            seen.append({"name": s.bound_field, "source": f"{sheet}!header={s.bound_field}"})
    return seen


def sheet_name(snapshot: SourceSnapshot | None) -> str:
    if snapshot and "!" in snapshot.source_id:
        return snapshot.source_id.split("!", 1)[1]
    return "Sheet"


def detect(instances: list[TaskInstance], snapshot: SourceSnapshot | None) -> Candidate | None:
    """Discovery: the last 2 verified rounds on distinct records look alike and move data."""
    done = [i for i in instances if i.verified and i.has_flow]
    done.sort(key=lambda i: i.last_ts)
    if len(done) < 2:
        return None
    a, b = done[-2], done[-1]
    if a.record_id == b.record_id:
        return None
    score = similarity(a.tokens, b.tokens)
    if score < SIMILARITY_MIN:
        return None
    in_progress = {i.record_id for i in instances}
    remaining = eligible_records(snapshot, in_progress)
    if len(remaining) < 2:
        return None
    return Candidate(
        id=f"cand-{routine_key(b.tokens)}",
        confidence=round(score, 3),
        repetitions=len(done),
        signature=b.tokens,
        evidence_instance_ids=[a.id, b.id],
        params=_params(b, sheet_name(snapshot)),
        remaining_entities=remaining,
    )


def match_skill(
    instances: list[TaskInstance], snapshot: SourceSnapshot | None, skills: list[Sop]
) -> Candidate | None:
    """Recall: the latest round (or its prefix) aligns with exactly one saved skill."""
    if not instances or not skills or not snapshot:
        return None
    latest = max(instances, key=lambda i: i.last_ts)
    columns = {c.strip().lower() for c in snapshot.columns}
    hits: list[tuple[float, Sop]] = []
    for sop in skills:
        if not set(sop.trigger_apps) <= set(latest.apps()):
            continue
        if not {c.lower() for c in sop.required_columns} <= columns:
            continue
        prefix = sop.trigger_prefix
        if not prefix or prefix[-1] not in latest.tokens:
            continue  # the distinguishing action has not happened yet
        upto = latest.tokens[: latest.tokens.index(prefix[-1]) + 1]
        score = similarity(upto, prefix)
        if score >= MATCH_MIN:
            hits.append((score, sop))
    if len(hits) != 1:
        return None  # none, or a tie: stay quiet (no LLM while watching)
    score, sop = hits[0]
    in_progress = {i.record_id for i in instances if i.verified}
    remaining = eligible_records(snapshot, in_progress | {latest.record_id})
    if len(remaining) < 1:
        return None
    return Candidate(
        id=f"recall-{sop.id}",
        confidence=round(score, 3),
        repetitions=1,
        signature=latest.tokens,
        evidence_instance_ids=[latest.id],
        params=sop.params,
        remaining_entities=remaining,
        matched_skill_id=sop.id,
        match_score=round(score, 3),
    )
