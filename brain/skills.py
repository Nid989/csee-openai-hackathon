"""Skill store: skills/<id>/sop.json + plan.json (RoutinePlan step JSON) + SKILL.md +
history.jsonl, plus skills/suppressed.json.

Stores templates, headers and rules only. Before writing, every record value seen in the
session (names, emails, companies, row text) is scrubbed out of the SOP (§7).
"""

import json
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ai.guard import UNTRUSTED_RULE, wrap_untrusted
from brain.schema import Rule, Sop

ROOT = Path(__file__).resolve().parent.parent / "skills"


class SkillStore:
    def __init__(self, root: Path | None = None) -> None:
        # PET_SKILLS_DIR: a separate store (the e2e harness uses a temp dir)
        self.root = Path(root or os.getenv("PET_SKILLS_DIR") or ROOT)

    # ---- read -------------------------------------------------------------------------------

    def load_all(self) -> list[Sop]:
        out = []
        for path in sorted(self.root.glob("*/sop.json")):
            try:
                out.append(Sop.model_validate_json(path.read_text()))
            except ValueError as err:
                print(f"[brain] skipping broken skill {path}: {err}")
        return out

    def get(self, skill_id: str) -> Sop | None:
        path = self.root / skill_id / "sop.json"
        return Sop.model_validate_json(path.read_text()) if path.exists() else None

    # ---- write ------------------------------------------------------------------------------

    def save(self, sop: Sop, skill_md: str, values: list[str], plan=None) -> Sop:
        """plan: the brain.plan.RoutinePlan the SOP came from, stored as plan.json."""
        sop = scrub(sop, values)
        skill_md = scrub_text(skill_md, values)
        folder = self.root / sop.id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "sop.json").write_text(sop.model_dump_json(by_alias=True, indent=2))
        if plan is not None:
            data = scrub_data(json.loads(plan.model_dump_json()), values)
            (folder / "plan.json").write_text(json.dumps(data, indent=2))
        (folder / "SKILL.md").write_text(skill_md)
        self._history(sop.id, {"event": "saved", "version": sop.version})
        for node in _nodes(sop):
            for rule in node.learned_rules:
                self._history(
                    sop.id, {"event": "rule", "node_id": node.id, "rule": rule.model_dump()}
                )
        return sop

    def add_rule(self, skill_id: str, node_id: str, rule: Rule) -> Sop | None:
        """Approved rule on a saved skill: append to the DECIDE node and bump the version."""
        sop = self.get(skill_id)
        if not sop:
            return None
        sop = add_rule_to_sop(sop, node_id, rule)
        (self.root / skill_id / "sop.json").write_text(sop.model_dump_json(by_alias=True, indent=2))
        self._history(
            skill_id,
            {
                "event": "rule",
                "node_id": node_id,
                "rule": rule.model_dump(),
                "version": sop.version,
            },
        )
        return sop

    def _history(self, skill_id: str, entry: dict) -> None:
        entry = {"ts": int(time.time() * 1000), **entry}
        with (self.root / skill_id / "history.jsonl").open("a") as fh:
            fh.write(json.dumps(entry) + "\n")

    # ---- Never ------------------------------------------------------------------------------

    def _suppressed_path(self) -> Path:
        return self.root / "suppressed.json"

    def suppressed_keys(self) -> set[str]:
        path = self._suppressed_path()
        return set(json.loads(path.read_text())) if path.exists() else set()

    def is_suppressed(self, key: str) -> bool:
        return key in self.suppressed_keys()

    def suppress(self, *keys: str | None) -> None:
        current = self.suppressed_keys() | {k for k in keys if k}
        self.root.mkdir(parents=True, exist_ok=True)
        self._suppressed_path().write_text(json.dumps(sorted(current)))


def _nodes(sop: Sop):
    for sg in sop.subgoals:
        yield from sg.nodes


def add_rule_to_sop(sop: Sop, node_id: str, rule: Rule) -> Sop:
    sop = sop.model_copy(deep=True)
    for node in _nodes(sop):
        if node.id == node_id and all(r.id != rule.id for r in node.learned_rules):
            node.learned_rules.append(rule)
            sop.version += 1
    return sop


STRUCTURAL_KEYS = {"valueFrom", "source", "id", "field", "kind", "type", "verb", "op",
                   "appClass", "addedBy", "transform", "triggerApps", "triggerPrefix",
                   "requiredColumns", "evidenceEventIds"}


def scrub_text(text: str, values: list[str]) -> str:
    """Replace record values with {value}: whole words only, never inside a {placeholder}."""
    vals = sorted({v.strip() for v in values if v and len(v.strip()) >= 3}, key=len, reverse=True)
    if not vals:
        return text
    pattern = re.compile(
        r"(?<![\w])(?:" + "|".join(re.escape(v) for v in vals) + r")(?![\w])", re.IGNORECASE
    )
    parts = re.split(r"(\{[^{}]*\})", text)
    return "".join(p if p.startswith("{") else pattern.sub("{value}", p) for p in parts)


def scrub_data(data, values: list[str]):
    """Scrub every string in a JSON-like structure, except structural keys."""

    def walk(x, key: str = ""):
        if key in STRUCTURAL_KEYS:
            return x  # ids, column names, verbs and rule sources are not row values
        if isinstance(x, str):
            return scrub_text(x, values)
        if isinstance(x, list):
            return [walk(i) for i in x]
        if isinstance(x, dict):
            return {k: walk(v, k) for k, v in x.items() if k != "examples"}
        return x

    return walk(data)


def scrub(sop: Sop, values: list[str]) -> Sop:
    """Remove every record value from the SOP, keeping placeholders like {Name.first}."""
    return Sop.model_validate(scrub_data(json.loads(sop.model_dump_json(by_alias=True)), values))


# ---- recall tie-break (Decisions API) ----------------------------------------------------------

MIN_CONFIDENCE = 0.6
NONE = "none"
UNSET: Any = object()


def tied_skills(
    live: list[str], skills: list[Sop], k_min: int = 2, k_max: int = 3
) -> tuple[list[Sop], int]:
    """The saved skills that all start like the last k live steps (k as in match_prefix: the
    longest k with any hit). Two or more means match_prefix stayed quiet on a tie."""
    for k in range(min(k_max, len(live)), k_min - 1, -1):
        hits = [
            s for s in skills if len(s.trigger_prefix) >= k and s.trigger_prefix[:k] == live[-k:]
        ]
        if hits:
            return (hits, k) if len(hits) > 1 else ([], k)
    return [], 0


def _decide_fn() -> Callable | None:
    off = os.getenv("BRAIN_LLM", "").lower() in ("off", "0", "false", "no")
    if off or not os.getenv("OPENAI_API_KEY"):
        return None
    try:
        from ai import llm
    except Exception:
        return None
    return llm.decide


def pick_skill(live: list[str], tied: list[Sop], decide: Any = UNSET) -> Sop | None:
    """Tie-break between 2+ saved skills that match the live prefix: one Choice with "none".
    The skill when the model is confident (>= 0.6) and not refusing, else None (stay quiet,
    as before). Never raises."""
    fn = _decide_fn() if decide is UNSET else decide
    if fn is None or len(tied) < 2:
        return None
    try:
        from ai.llm import Choice

        skills = [
            {
                "id": s.id,
                "name": s.name,
                "when_to_use": s.when_to_use,
                "not_for": s.not_for,
                "first_steps": s.trigger_prefix,
            }
            for s in tied
        ]
        data = wrap_untrusted({"live_steps": live, "skills": skills})
        text = (
            f"{UNTRUSTED_RULE}\n\nThe user just did the live steps below. Several saved skills "
            "start with the same steps. Which one is the user most likely repeating? "
            f"Answer none if you cannot tell.\n{data}"
        )
        choices = [*(s.id for s in tied), NONE]
        q = Choice("skill", "Which saved skill does the user want to repeat?", choices)
        answer = fn(text, [q], [])["skill"]
        if answer.refused or (answer.confidence or 0) < MIN_CONFIDENCE:
            return None
        return next((s for s in tied if s.id == answer.choice), None)
    except Exception:
        return None
