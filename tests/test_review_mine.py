"""Offline tests for WP-2: review/mine.py (breadcrumbs + sessions -> Routines)."""

from __future__ import annotations

import ai.config as config
import ai.llm as llm
from brain.plan import RoutinePlan
from brain.tests.helpers import load
from review.digest import digest_session
from review.mine import mine_routines
from sensor.schema import Observation


def _re_record(
    obs: list[Observation], old_rid: str, new_rid: str, ts_offset: int
) -> list[Observation]:
    out: list[Observation] = []
    for i, o in enumerate(obs):
        ref = dict(o.record_ref) if o.record_ref else None
        if ref and ref.get("record_id") == old_rid:
            ref["record_id"] = new_rid
        out.append(
            o.model_copy(
                update={
                    "id": f"{o.id}-dup-{i}",
                    "ts": o.ts + ts_offset,
                    "record_ref": ref,
                }
            )
        )
    return out


def test_mine_two_leads_and_noisy_offline(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "off")

    obs_tl, snap_tl = load("two-leads")
    sessions_tl, bcs_tl = digest_session(obs_tl, snapshot=snap_tl)
    routines_tl = mine_routines(sessions_tl, breadcrumbs=bcs_tl)
    assert len(routines_tl) == 1
    r = routines_tl[0]
    assert len(r.instance_ids) == 2
    assert r.total_s > 0
    assert len(r.name) <= 60
    assert r.offered_live is False
    assert r.user_choice is None
    assert r.step_keys == sessions_tl[0].tokens

    obs_nz, snap_nz = load("noisy")
    sessions_nz, bcs_nz = digest_session(obs_nz, snapshot=snap_nz)
    assert mine_routines(sessions_nz, breadcrumbs=bcs_nz) == []


def test_mine_requires_two_distinct_records_and_80pct_alignment(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "off")
    obs_tl, snap_tl = load("two-leads")
    first_round = [o for o in obs_tl if o.ts <= 1765500023000]
    dup_round = _re_record(first_round, "L01", "L01", ts_offset=60_000)

    sessions_dup, bcs_dup = digest_session(first_round + dup_round, snapshot=snap_tl)
    assert len(sessions_dup) == 2
    assert mine_routines(sessions_dup, breadcrumbs=bcs_dup) == []

    # One extra click in round 2 -> 11 / 12 = 91.7% >= 80% -> grouped!
    l02_round = [o for o in obs_tl if o.ts >= 1765500029000]
    extra_click = l02_round[3].model_copy(
        update={"id": "extra-1", "ts": l02_round[3].ts + 100}
    )
    sessions_near, bcs_near = digest_session(
        [*first_round, *l02_round, extra_click], snapshot=snap_tl
    )
    assert len(mine_routines(sessions_near, breadcrumbs=bcs_near)) == 1

    # Many extra clicks in round 2 -> 11 / 18 = 61% < 80% -> rejected!
    noise_clicks = [
        l02_round[3].model_copy(
            update={
                "id": f"noise-{k}",
                "ts": l02_round[3].ts + 50 + k,
                "target": l02_round[3].target.model_copy(
                    update={"label": f"Extra {k}", "hints": None}
                ),
            }
        )
        for k in range(7)
    ]
    sessions_far, bcs_far = digest_session(
        [*first_round, *l02_round, *noise_clicks], snapshot=snap_tl
    )
    assert mine_routines(sessions_far, breadcrumbs=bcs_far) == []


def test_mine_records_live_choice_and_uses_luna_for_naming(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "on")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "PROVIDER", "openai")

    obs_tl, snap_tl = load("two-leads")
    sessions_tl, bcs_tl = digest_session(obs_tl, snapshot=snap_tl)

    # First check what key is generated, then pass it in live_offers.
    seen_models: list[str] = []

    def fake_ask_json(_prompt: str, schema, system: str | None = None):
        seen_models.append(config.model())
        assert issubclass(schema, RoutinePlan)
        raise RuntimeError("trigger fallback first")

    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    routines_fb = mine_routines(sessions_tl, breadcrumbs=bcs_tl)
    assert len(routines_fb) == 1
    assert seen_models == ["gpt-6-luna"]
    key = routines_fb[0].id.removeprefix("cand-")

    # Now mock a valid RoutinePlan response with an overlong name to test 60-char cap.
    from brain.mining import prefixspan, rank
    from brain.plan import build_plan

    rc = rank(prefixspan([s.tokens for s in sessions_tl], min_support=2, min_len=3), sessions_tl)[0]
    ref_plan = build_plan(rc, sessions_tl)
    long_name = "Send Personalized Lead Outreach Greeting From Excel Sheet To Contacts"
    monkeypatch.setattr(
        llm,
        "ask_json",
        lambda *_a, **_k: ref_plan.model_copy(
            update={
                "name": long_name,
                "description": "Copies {Name} from Leads and sends greeting.",
            }
        ),
    )
    routines = mine_routines(
        sessions_tl,
        breadcrumbs=bcs_tl,
        live_offers=[{"key": key, "choice": "not_now"}],
    )
    assert len(routines) == 1
    assert len(routines[0].name) <= 60
    assert routines[0].offered_live is True
    assert routines[0].user_choice == "not_now"
    assert routines[0].summary == "Copies {Name} from Leads and sends greeting."
