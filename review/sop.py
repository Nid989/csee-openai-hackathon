"""WP-3: Build a filtered, recall-ready Skill (Sop) candidate from a mined Routine."""

from __future__ import annotations

import ai.llm as llm
from brain import writer
from brain.mining import Session, is_password_observation
from brain.schema import Sop
from brain.skills import SkillStore, scrub, scrub_text
from review._guard import filter_skill
from review.mine import MinedRoutine
from review.schema import SopCandidate
from sensor.schema import Observation, SourceSnapshot


def session_values(
    sessions: list[Session], snapshot: SourceSnapshot | None = None
) -> list[str]:
    """Collect every row/session value that must never leak into a saved skill."""
    out: set[str] = set()
    if snapshot:
        for r in snapshot.records:
            for k, v in r.fields.items():
                if k.lower() == "status" or not v:
                    continue
                out.add(v.strip())
                if "name" in k.lower():
                    out.update(p for p in v.split() if len(p) >= 3)
    for s in sessions:
        for obs in s.observations:
            if is_password_observation(obs):
                continue
            ref_field = str((obs.record_ref or {}).get("field") or "").strip()
            if ref_field.lower() == "status":
                continue
            if obs.text and obs.text.strip() != "[REDACTED]":
                out.add(obs.text.strip())
            if ref_field and obs.target and obs.target.label:
                lbl = obs.target.label.strip()
                out.add(lbl)
                if "name" in ref_field.lower():
                    out.update(p for p in lbl.split() if len(p) >= 3)
    return sorted(v for v in out if len(v) >= 2)


def _evidence_observations(sessions: list[Session]) -> list[Observation]:
    return [obs for s in sessions for obs in s.observations]


def _apply_filter(
    sop: Sop, evidence: list[Observation], values: list[str]
) -> tuple[Sop | None, list[str], bool, str | None]:
    had_send = any(
        n.risk == "irreversible" or n.verb == "submit"
        for sg in sop.subgoals
        for n in sg.nodes
    )
    had_gen = any(n.type == "GENERATE" for sg in sop.subgoals for n in sg.nodes)

    try:
        clean_sop, removed = filter_skill(sop, evidence)
    except Exception as err:
        return None, [str(err)], True, str(err)

    removed_list = [str(r) for r in (removed or [])]
    if clean_sop is None:
        reason = "; ".join(removed_list) if removed_list else "SOP refused by security filter"
        return None, removed_list, True, reason

    if had_send and not any(
        n.risk == "irreversible" or n.verb == "submit"
        for sg in clean_sop.subgoals
        for n in sg.nodes
    ):
        reason = "required send step removed by security filter"
        if reason not in removed_list:
            removed_list.append(reason)
        return None, removed_list, True, reason

    if had_gen and not any(
        n.type == "GENERATE" for sg in clean_sop.subgoals for n in sg.nodes
    ):
        reason = "required message step removed by security filter"
        if reason not in removed_list:
            removed_list.append(reason)
        return None, removed_list, True, reason

    return scrub(clean_sop, values), removed_list, False, None


@llm.observe(name="draft-sop")
def draft_review_sop(
    mined: MinedRoutine,
    snapshot: SourceSnapshot | None = None,
    *,
    sop: Sop | None = None,
    extra_evidence: list[Observation] | None = None,
) -> SopCandidate:
    """Turn a MinedRoutine into a filtered SopCandidate (T0008 Sop + code-rendered SKILL.md)."""
    plan = mined.plan
    if sop is None:
        if plan is not None:
            raw_sop = writer.template_sop(mined.candidate, mined.sessions, snapshot, plan)
        else:
            raw_sop, plan = writer.draft_sop(mined.candidate, mined.sessions, snapshot)
    else:
        raw_sop = sop

    values = session_values(mined.sessions, snapshot)
    scrubbed_sop = scrub(raw_sop, values)
    evidence = _evidence_observations(mined.sessions) + list(extra_evidence or [])

    clean_sop, removed, refused, reason = _apply_filter(scrubbed_sop, evidence, values)
    md = scrub_text(writer.skill_md(clean_sop), values) if clean_sop is not None else ""

    return SopCandidate(
        routine_id=mined.routine.id,
        sop=clean_sop,
        plan=plan,
        skill_md=md,
        removed=removed,
        refused=refused,
        refusal_reason=reason,
        trace_id=llm.current_trace_id(),
    )


def save_review_candidate(
    store: SkillStore,
    candidate: SopCandidate,
    sessions: list[Session],
    snapshot: SourceSnapshot | None = None,
    *,
    name: str | None = None,
    when_to_use: str | None = None,
    message_template: str | None = None,
) -> tuple[Sop | None, SopCandidate]:
    """Apply optional user edits, re-filter with guard, and persist via T0008 SkillStore."""
    if candidate.refused or candidate.sop is None:
        return None, candidate

    sop = candidate.sop
    plan = candidate.plan
    values = session_values(sessions, snapshot)
    updates: dict[str, str] = {}
    if name is not None and name.strip():
        updates["name"] = name.strip()[:60]
    if when_to_use is not None and when_to_use.strip():
        updates["when_to_use"] = when_to_use.strip()
    if message_template is not None:
        updates["message_template"] = message_template.strip()

    if updates:
        sop = sop.model_copy(update=updates)
        if plan is not None and ("name" in updates or "when_to_use" in updates):
            plan = plan.model_copy(
                update={
                    k: v
                    for k, v in (
                        ("name", updates.get("name")),
                        ("description", updates.get("when_to_use")),
                    )
                    if v is not None
                }
            )
        clean_sop, removed, refused, reason = _apply_filter(
            scrub(sop, values), _evidence_observations(sessions), values
        )
        if refused or clean_sop is None:
            updated = candidate.model_copy(
                update={
                    "sop": None,
                    "skill_md": "",
                    "removed": candidate.removed + removed,
                    "refused": True,
                    "refusal_reason": reason,
                }
            )
            return None, updated
        sop = clean_sop
        md = scrub_text(writer.skill_md(sop), values)
        candidate = candidate.model_copy(
            update={
                "sop": sop,
                "plan": plan,
                "skill_md": md,
                "removed": candidate.removed + removed,
            }
        )

    saved = store.save(sop, candidate.skill_md, values, plan=plan)
    return saved, candidate
