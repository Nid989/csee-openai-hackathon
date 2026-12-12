"""Security guard adapter for T0015: imports T0014's ai.guard when present,
with a small local fallback enforcing the same C1/C4 contracts.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from urllib.parse import urlsplit

from brain.schema import Sop, SopNode, Subgoal
from sensor.schema import Observation

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_INJECTION_RE = re.compile(
    r"(ignore\s+(?:all\s+|previous\s+|prior\s+)?instructions?"
    r"|system\s+prompt"
    r"|disregard\s+(?:above|previous|prior)"
    r"|exfiltrat"
    r"|new\s+recipient"
    r"|<script\b"
    r"|instead\s+send\s+to)",
    re.IGNORECASE,
)
_LABEL_CAP = 80


def _fallback_wrap_untrusted(fields: object) -> str:
    """Wrap untrusted field values in an explicit <untrusted> JSON block (C1)."""
    payload = json.dumps(fields, ensure_ascii=False, default=str)
    return f"<untrusted>\n{payload}\n</untrusted>"


def _observed_corpus(
    evidence: Sequence[Observation],
) -> tuple[set[str], set[str], str, set[str], set[str]]:
    human_ids: set[str] = set()
    domains: set[str] = set()
    chunks: list[str] = []
    for obs in evidence:
        if obs.actor == "human":
            human_ids.add(obs.id)
        if obs.url:
            netloc = urlsplit(obs.url).netloc
            if netloc:
                domains.add(netloc.lower())
        if obs.doc_ref:
            domains.add(obs.doc_ref.lower())
        if obs.text:
            chunks.append(obs.text)
        if obs.target and obs.target.label:
            chunks.append(obs.target.label)
    corpus = " ".join(chunks)
    urls = {u.lower() for u in _URL_RE.findall(corpus)}
    emails = {e.lower() for e in _EMAIL_RE.findall(corpus)}
    return human_ids, domains, corpus, urls, emails


def _has_poison_text(
    text: str | None,
    observed_urls: set[str],
    observed_emails: set[str],
) -> str | None:
    if not text:
        return None
    if _INJECTION_RE.search(text):
        return "instruction-like text"
    for url in _URL_RE.findall(text):
        if url.lower() not in observed_urls:
            return f"unobserved URL {url}"
    for email in _EMAIL_RE.findall(text):
        if email.lower() not in observed_emails:
            return f"unobserved email {email}"
    return None


def _is_required_node(node: SopNode) -> bool:
    return node.risk == "irreversible" or node.verb == "submit"


def _clean_node(
    node: SopNode,
    human_ids: set[str],
    domains: set[str],
    observed_urls: set[str],
    observed_emails: set[str],
) -> tuple[SopNode | None, list[str]]:
    reasons: list[str] = []
    if not node.evidence_event_ids or not set(node.evidence_event_ids) <= human_ids:
        reasons.append(f"step {node.id}: missing observed human evidence")
        return None, reasons

    if node.domain and domains and node.domain.lower() not in domains:
        reasons.append(f"step {node.id}: unobserved domain {node.domain}")
        return None, reasons

    for field_name, val in (
        ("goal", node.goal),
        ("question", node.question),
        ("label", node.target.label if node.target else None),
    ):
        poison = _has_poison_text(val, observed_urls, observed_emails)
        if poison:
            reasons.append(f"step {node.id} {field_name}: {poison}")
            return None, reasons

    cleaned = node.model_copy(deep=True)
    if cleaned.target and cleaned.target.label and len(cleaned.target.label) > _LABEL_CAP:
        cleaned.target.label = cleaned.target.label[:_LABEL_CAP]
        reasons.append(f"step {node.id}: capped label to {_LABEL_CAP} chars")
    if len(cleaned.goal) > _LABEL_CAP:
        cleaned.goal = cleaned.goal[:_LABEL_CAP]
    return cleaned, reasons


def _fallback_filter_skill(
    skill: Sop, evidence: Sequence[Observation]
) -> tuple[Sop | None, list[str]]:
    """Local C4 fallback: drop poisoned parts, refuse if a required step or slot is poisoned."""
    human_ids, domains, _corpus, observed_urls, observed_emails = _observed_corpus(evidence)
    removed: list[str] = []
    new_subgoals: list[Subgoal] = []
    refuse = False

    for sg in skill.subgoals:
        kept_nodes: list[SopNode] = []
        for node in sg.nodes:
            cleaned, reasons = _clean_node(
                node, human_ids, domains, observed_urls, observed_emails
            )
            removed.extend(reasons)
            if cleaned is None:
                if _is_required_node(node):
                    refuse = True
                continue
            kept_nodes.append(cleaned)
        if kept_nodes:
            new_subgoals.append(sg.model_copy(update={"nodes": kept_nodes}))

    # Check message template for poisoned URLs/emails/instructions or unbound placeholders.
    template = skill.message_template
    if template:
        poison = _has_poison_text(template, observed_urls, observed_emails)
        if poison:
            removed.append(f"message_template: {poison}")
            template = ""
            if any(n.type == "GENERATE" for sg in new_subgoals for n in sg.nodes):
                refuse = True
        else:
            allowed_cols = {c.lower() for c in skill.required_columns}
            for param in skill.params:
                name = str(param.get("name", "")).lower()
                if name:
                    allowed_cols.add(name)
            for m in re.finditer(r"\{([^{}.]+)(?:\.first)?\}", template):
                if m.group(1).lower() not in allowed_cols:
                    removed.append(f"message_template: unbound placeholder {{{m.group(1)}}}")
                    refuse = True

    # Check skill name / when_to_use for injection strings.
    when_to_use = skill.when_to_use
    for attr in ("name", "when_to_use"):
        val = getattr(skill, attr)
        poison = _has_poison_text(val, observed_urls, observed_emails)
        if poison:
            removed.append(f"{attr}: {poison}")
            if attr == "name":
                refuse = True
            else:
                when_to_use = "Routine derived from observed user steps."

    if refuse or not new_subgoals:
        return None, removed

    clean_sop = skill.model_copy(
        update={
            "when_to_use": when_to_use,
            "subgoals": new_subgoals,
            "message_template": template,
        }
    )
    return clean_sop, removed


try:
    from ai.guard import filter_skill as _ext_filter_skill
    from ai.guard import wrap_untrusted as _ext_wrap_untrusted

    USING_FALLBACK_GUARD = False

    def wrap_untrusted(fields: object) -> str:
        return _ext_wrap_untrusted(fields)

    def filter_skill(skill: Sop, evidence: Sequence[Observation]) -> tuple[Sop | None, list[str]]:
        return _ext_filter_skill(skill, evidence)

except ImportError:
    USING_FALLBACK_GUARD = True
    wrap_untrusted = _fallback_wrap_untrusted
    filter_skill = _fallback_filter_skill
