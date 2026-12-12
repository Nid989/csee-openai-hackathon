"""T0016 WP-2: refine a reviewed SOP with key frames from Learning Mode (PLAN_Reconciled_V2 §6.4).

    candidate, changes = refine_candidate(candidate, mined, frames, snapshot)

Runs after "Stop learning", once per routine, never while watching. Up to 16 key frames go to the
model (one per step, in step order). The model may only rewrite step `goal` texts and name steps
the events missed; code drops any edit with a link, e-mail, instruction or unknown step, and the
result goes through the same guard filter as every SOP (T0014). Any failure keeps the
events-only SOP. Frames are never stored in a skill.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable

from pydantic import BaseModel

import ai.llm as llm
from ai import guard
from brain import writer
from brain.schema import Sop
from brain.skills import scrub_text
from review.mine import MinedRoutine
from review.schema import SopCandidate
from review.sop import _apply_filter, _evidence_observations, session_values
from sensor.frames import FrameBuffer
from sensor.schema import SourceSnapshot

MAX_FRAMES = 16
MAX_GOAL = 80
MAX_MISSED = 3


class NodeEdit(BaseModel):
    node_id: str
    goal: str


class RefineOut(BaseModel):
    edits: list[NodeEdit]
    missed_steps: list[str]


Frames = list[tuple[str, bytes]]  # (node_id, png) in step order


def key_frames(
    sop: Sop, mined: MinedRoutine, buffer: FrameBuffer, limit: int = MAX_FRAMES
) -> Frames:
    """One frame per step: the first evidence event of the step that still has a frame."""
    frame_of = {o.id: o.frame_id for s in mined.sessions for o in s.observations if o.frame_id}
    out: Frames = []
    for sg in sop.subgoals:
        for n in sg.nodes:
            for ev_id in n.evidence_event_ids:
                png = buffer.get(frame_of.get(ev_id))
                if png:
                    out.append((n.id, png))
                    break
            if len(out) >= limit:
                return out
    return out


def _ask_with_images(prompt: str, system: str, images: list[bytes]) -> RefineOut:
    # ai/llm.ask_json takes images once T0006 adds them (need in T0016); until then: no refine.
    if not writer.llm_enabled() or "images" not in inspect.signature(llm.ask_json).parameters:
        raise RuntimeError("refine-sop: no LLM with images")
    return llm.ask_json(prompt, RefineOut, system=system, images=images)


def _steps_json(sop: Sop) -> list[dict]:
    return [
        {
            "node_id": n.id,
            "goal": n.goal,
            "type": n.type,
            "verb": n.verb,
            "target": n.target.label if n.target else None,
            "field": n.field,
        }
        for sg in sop.subgoals
        for n in sg.nodes
    ]


def _clean(text: str, evidence: guard.Evidence) -> str | None:
    text = " ".join((text or "").split())
    if not text or len(text) > MAX_GOAL:
        return None
    clean, dropped = guard.clean_text(text, evidence)
    return None if dropped or clean != text else text


@llm.observe(name="refine-sop")
def refine_sop(
    sop: Sop,
    frames: Frames,
    evidence: guard.Evidence,
    ask: Callable[[str, str, list[bytes]], RefineOut] = _ask_with_images,
) -> tuple[Sop, list[str]]:
    """(refined sop, human-readable changes). Unchanged sop and [] on any failure."""
    if not frames:
        return sop, []
    order = ", ".join(f"image {i + 1} = step {nid}" for i, (nid, _) in enumerate(frames))
    text = writer.prompt("sop_refine", steps=guard.wrap_untrusted(_steps_json(sop)), frames=order)
    try:
        out = ask(text, guard.UNTRUSTED_RULE, [png for _, png in frames])
    except Exception:
        return sop, []

    goals = {n.id: n.goal for sg in sop.subgoals for n in sg.nodes}
    new_goals: dict[str, str] = {}
    changes: list[str] = []
    for e in out.edits:
        goal = _clean(e.goal, evidence)
        if e.node_id in goals and goal and goal != goals[e.node_id]:
            new_goals[e.node_id] = goal
            changes.append(f"{goals[e.node_id]} -> {goal}")
    for m in out.missed_steps[:MAX_MISSED]:
        note = _clean(m, evidence)
        if note:
            changes.append(f"missed: {note}")

    subgoals = [
        sg.model_copy(
            update={
                "nodes": [
                    n.model_copy(update={"goal": new_goals[n.id]}) if n.id in new_goals else n
                    for n in sg.nodes
                ]
            }
        )
        for sg in sop.subgoals
    ]
    return sop.model_copy(update={"subgoals": subgoals}), changes


def refine_candidate(
    candidate: SopCandidate,
    mined: MinedRoutine,
    buffer: FrameBuffer,
    snapshot: SourceSnapshot | None = None,
    ask: Callable[[str, str, list[bytes]], RefineOut] = _ask_with_images,
) -> tuple[SopCandidate, list[str]]:
    """The candidate with refined step texts, re-filtered by the guard; the original if anything
    fails, the filter refuses, or there are no frames."""
    if candidate.refused or candidate.sop is None:
        return candidate, []
    frames = key_frames(candidate.sop, mined, buffer)
    observations = _evidence_observations(mined.sessions)
    evidence = guard.evidence_from(observations, columns=candidate.sop.required_columns)
    refined, changes = refine_sop(candidate.sop, frames, evidence, ask=ask)
    if not changes or refined == candidate.sop:
        return candidate, []

    values = session_values(mined.sessions, snapshot)
    clean, removed, refused, _ = _apply_filter(refined, observations, values)
    if refused or clean is None or removed:
        return candidate, []
    md = scrub_text(writer.skill_md(clean), values)
    return candidate.model_copy(update={"sop": clean, "skill_md": md}), changes
