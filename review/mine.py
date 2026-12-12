"""WP-2: Mine repeated completed routines across a watch session (reuses brain/mining + plan)."""

from __future__ import annotations

from dataclasses import dataclass

import ai.llm as llm
from brain.gate import VERIFIED, session_record
from brain.mining import (
    Pattern,
    RoutineCandidate,
    Session,
    extract_params,
    prefixspan,
    rank,
)
from brain.plan import RoutinePlan, name_routine
from review._llm import luna_model
from review.schema import Breadcrumb, Routine

SIMILARITY_THRESHOLD = 0.80
MAX_NAME_LEN = 60


@dataclass
class MinedRoutine:
    """Bundle tying a Routine view model to its underlying mining candidate and plan."""

    routine: Routine
    candidate: RoutineCandidate
    plan: RoutinePlan
    sessions: list[Session]


def _is_completed(session: Session, breadcrumb: Breadcrumb | None) -> bool:
    if breadcrumb is not None:
        return breadcrumb.status == "completed"
    return any(
        o.kind == "outcome" and (o.outcome or {}).get("state") == "verified"
        for o in session.observations
    )


def _record_id(session: Session, breadcrumb: Breadcrumb | None) -> str | None:
    if breadcrumb is not None and breadcrumb.record_id:
        return breadcrumb.record_id
    return session_record(session)


def _live_status(
    key: str, live_offers: list[dict] | None
) -> tuple[bool, str | None]:
    if not live_offers:
        return False, None
    offered = False
    choice: str | None = None
    for ev in live_offers:
        ev_key = ev.get("key") or ev.get("routine_key")
        if ev_key == key:
            offered = True
            if ev.get("choice") is not None:
                choice = str(ev["choice"])
    return offered, choice


def _filter_aligned_candidate(
    rc: RoutineCandidate,
    sessions: list[Session],
    breadcrumbs: list[Breadcrumb | None],
    claimed: set[int],
    min_similarity: float,
) -> RoutineCandidate | None:
    """Keep supporting sessions matching >= min_similarity (v3 §15.4) and >= 2 distinct records."""
    if not any(t.endswith(VERIFIED) for t in rc.tokens):
        return None

    pat_len = len(rc.tokens)
    aligned_sids: list[int] = []
    for sid in rc.session_indices:
        if sid in claimed or not (0 <= sid < len(sessions)):
            continue
        seq = sessions[sid].tokens
        if not seq:
            continue
        similarity = 1.0 if seq == rc.tokens else pat_len / max(pat_len, len(seq))
        if similarity >= min_similarity:
            aligned_sids.append(sid)

    if len(aligned_sids) < 2:
        return None

    distinct_records = {
        rid
        for sid in aligned_sids
        if (rid := _record_id(sessions[sid], breadcrumbs[sid]))
    }
    if len(distinct_records) < 2:
        return None

    if aligned_sids == rc.session_indices:
        return rc

    pat = Pattern(
        tokens=list(rc.tokens),
        support=len(aligned_sids),
        session_indices=aligned_sids,
        positions={sid: list(rc.pattern.positions[sid]) for sid in aligned_sids},
    )
    durs = [sessions[i].duration_s for i in aligned_sids]
    mean_dur = (sum(durs) / len(durs)) if durs else 0.0
    return RoutineCandidate(
        id=rc.id,
        pattern=pat,
        tokens=list(rc.tokens),
        support=len(aligned_sids),
        mean_duration_s=mean_dur,
        score=len(aligned_sids) * mean_dur,
        params=extract_params(pat, sessions),
        session_indices=aligned_sids,
        apps=list(rc.apps),
        key=rc.key,
    )


@llm.observe(name="mine-routines")
def mine_routine_candidates(
    sessions: list[Session],
    breadcrumbs: list[Breadcrumb] | None = None,
    live_offers: list[dict] | None = None,
    *,
    min_similarity: float = SIMILARITY_THRESHOLD,
) -> list[MinedRoutine]:
    """Mine repeated completed routines (>= 2 distinct records, >= 80% aligned) and name them."""
    bc_by_id = {b.instance_id: b for b in (breadcrumbs or [])}

    completed_sessions: list[Session] = []
    completed_bcs: list[Breadcrumb | None] = []
    for s in sessions:
        bc = bc_by_id.get(s.id)
        if _is_completed(s, bc) and s.tokens:
            completed_sessions.append(s)
            completed_bcs.append(bc)

    if len(completed_sessions) < 2:
        return []

    patterns = prefixspan([s.tokens for s in completed_sessions], min_support=2, min_len=3)
    if not patterns:
        return []

    ranked = rank(patterns, completed_sessions)
    results: list[MinedRoutine] = []
    claimed: set[int] = set()

    for rc in ranked:
        filtered = _filter_aligned_candidate(
            rc, completed_sessions, completed_bcs, claimed, min_similarity
        )
        if filtered is None:
            continue
        claimed.update(filtered.session_indices)

        with luna_model():
            plan = name_routine(filtered, completed_sessions)

        name = plan.name.strip()[:MAX_NAME_LEN] or "Desktop routine"
        summary = plan.description.strip()
        instance_ids = [completed_sessions[i].id for i in filtered.session_indices]
        total_s = sum(
            completed_bcs[i].duration_s
            if completed_bcs[i] is not None
            else max(0, round(completed_sessions[i].duration_s))
            for i in filtered.session_indices
        )
        offered_live, user_choice = _live_status(filtered.key, live_offers)

        routine = Routine(
            id=filtered.id,
            name=name,
            summary=summary,
            step_keys=list(filtered.tokens),
            instance_ids=instance_ids,
            total_s=total_s,
            offered_live=offered_live,
            user_choice=user_choice,
        )
        results.append(
            MinedRoutine(
                routine=routine,
                candidate=filtered,
                plan=plan,
                sessions=completed_sessions,
            )
        )

    return results


def mine_routines(
    sessions: list[Session],
    breadcrumbs: list[Breadcrumb] | None = None,
    live_offers: list[dict] | None = None,
    *,
    min_similarity: float = SIMILARITY_THRESHOLD,
) -> list[Routine]:
    """Return Routine summaries for all mined completed routines."""
    return [
        m.routine
        for m in mine_routine_candidates(
            sessions,
            breadcrumbs=breadcrumbs,
            live_offers=live_offers,
            min_similarity=min_similarity,
        )
    ]
