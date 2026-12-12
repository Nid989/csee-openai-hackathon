"""Offline tests for WP-1: review/digest.py (TaskInstance/Session -> Breadcrumb)."""

from __future__ import annotations

import ai.config as config
import ai.llm as llm
from brain.tests.helpers import load, names
from review.digest import _DigestOut, digest_instance, digest_session


def _all_lead_tokens(snap) -> list[str]:
    vals: set[str] = set()
    for r in snap.records:
        for k, v in r.fields.items():
            if k.lower() == "status" or not v:
                continue
            vals.add(v.strip())
            for part in v.split():
                if len(part) >= 3:
                    vals.add(part)
    return sorted(vals)


def test_digest_two_leads_and_noisy_offline(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "off")

    obs_tl, snap_tl = load("two-leads")
    sessions_tl, bcs_tl = digest_session(obs_tl, snapshot=snap_tl)
    assert len(bcs_tl) == len(sessions_tl) == 2
    forbidden_tl = _all_lead_tokens(snap_tl)
    for s, bc in zip(sessions_tl, bcs_tl, strict=True):
        assert bc.instance_id == s.id
        assert bc.status == "completed"
        assert bc.step_keys == s.tokens
        assert bc.apps == ["spreadsheet", "browser"]
        assert len(bc.summary) <= 140
        assert "{Name}" in bc.summary
        for val in forbidden_tl:
            assert val.lower() not in bc.summary.lower()
            assert val.lower() not in bc.intent.lower()

    obs_nz, snap_nz = load("noisy")
    sessions_nz, bcs_nz = digest_session(obs_nz, snapshot=snap_nz)
    assert len(bcs_nz) == len(sessions_nz) == 2
    assert [b.status for b in bcs_nz] == ["completed", "abandoned"]
    forbidden_nz = [*_all_lead_tokens(snap_nz), "tom", "sara"]
    for bc in bcs_nz:
        assert len(bc.summary) <= 140
        for val in forbidden_nz:
            assert val.lower() not in bc.summary.lower()
            assert val.lower() not in bc.intent.lower()


def test_digest_uses_luna_wraps_untrusted_and_guards_leaks(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "on")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "PROVIDER", "openai")

    obs, snap = load("two-leads")
    sessions, _ = digest_session(obs, snapshot=snap)
    s0 = sessions[0]
    seen: list[tuple[str, str | None, str]] = []

    def fake_ask_json(prompt: str, schema, system: str | None = None):
        seen.append((prompt, system, config.model()))
        return _DigestOut(
            summary="Copied {Name} from Leads, searched in Chrome, sent greeting",
            intent="message lead",
        )

    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    bc = digest_instance(s0, snapshot=snap)
    assert len(seen) == 1
    prompt, system, used_model = seen[0]
    assert used_model == "gpt-6-luna"
    assert "<untrusted>" in prompt and "</untrusted>" in prompt
    assert system and "<untrusted>" in system
    for lead_name in names(snap):
        assert lead_name not in prompt
        assert lead_name not in system
    assert bc.summary == "Copied {Name} from Leads, searched in Chrome, sent greeting"
    assert bc.step_keys == s0.tokens

    # If the LLM leaks a raw lead name, digest_instance falls back safely.
    monkeypatch.setattr(
        llm,
        "ask_json",
        lambda *_a, **_k: _DigestOut(
            summary="Messaged Anna Roth at Kessel GmbH",
            intent="message lead",
        ),
    )
    bc_leaked = digest_instance(s0, snapshot=snap)
    assert "Anna" not in bc_leaked.summary
    assert "Kessel" not in bc_leaked.summary
    assert "{Name}" in bc_leaked.summary

    # If the LLM raises, fixed fallback summary is returned.
    monkeypatch.setattr(
        llm,
        "ask_json",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    bc_err = digest_instance(s0, snapshot=snap)
    assert bc_err.summary and len(bc_err.summary) <= 140
    assert "{Name}" in bc_err.summary
