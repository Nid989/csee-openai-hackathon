import pytest

import ai.llm as llm
from brain import writer
from brain.gate import Watcher
from brain.pipeline import segment
from brain.schema import Question
from brain.skills import SkillStore
from brain.tests.helpers import load, names


@pytest.fixture
def llm_calls(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append(args)
        raise AssertionError("no LLM call expected")

    monkeypatch.setattr(llm, "ask", fake)
    monkeypatch.setattr(llm, "ask_json", fake)
    return calls


def watch(name, store=None):
    obs, snap = load(name)
    w = Watcher(
        skills=store.load_all if store else list,
        suppressed=store.is_suppressed if store else lambda k: False,
    )
    w.snapshot = snap
    for o in obs:
        w.ingest(o)
    return w, obs, snap


def test_two_leads_offers_discovery_with_zero_llm_calls(llm_calls):
    w, obs, snap = watch("two-leads")
    last = max(o.ts for o in obs)
    assert w.tick(last + 500).reason == "not idle"
    d = w.tick(last + 2_500)
    assert d.action == "offer" and d.reason == "discovery"
    assert d.candidate.repetitions == 2 and d.candidate.confidence >= 0.75
    assert d.candidate.remaining_entities == [
        "L03",
        "L04",
        "L05",
        "L06",
        "L07",
        "L08",
        "L09",
        "L10",
    ]
    assert llm_calls == []
    # cooldown: no second bubble within 5 minutes
    w.busy = False
    assert w.tick(last + 10_000).reason == "cooldown"


def test_two_leads_template_sop_is_valid_with_decide(llm_calls):
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    instances = segment(w.observations, snap)
    sop = writer.draft_sop(d.candidate, instances, snap)
    assert llm_calls == []
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    assert any(n.type == "DECIDE" for n in nodes)
    assert any(n.type == "GENERATE" for n in nodes)
    allowed = {o.id for o in obs}
    assert writer.validate_sop(sop, sop, allowed, snap.columns) == []
    assert (
        sop.message_template
        == "Hi {Name.first}, great to connect — curious how {Company} handles outreach."
    )
    assert set(sop.required_columns) == {"Name", "Company", "Status"}
    assert not any(n in sop.model_dump_json() for n in names(snap))


def test_llm_sop_with_invented_evidence_is_rejected(monkeypatch):
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    instances = segment(w.observations, snap)
    ref = writer.template_sop(d.candidate, instances, snap)
    bad = ref.model_copy(deep=True)
    bad.subgoals[0].nodes[0].evidence_event_ids = ["made-up-1"]
    bad.name = "LLM name"
    monkeypatch.setattr(writer, "llm_enabled", lambda: True)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: bad)
    assert writer.draft_sop(d.candidate, instances, snap).name == ref.name  # fell back
    good = ref.model_copy(update={"name": "Lead outreach"})
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: good)
    assert writer.draft_sop(d.candidate, instances, snap).name == "Lead outreach"


def test_noisy_stays_quiet(llm_calls):
    w, obs, _ = watch("noisy")
    last = max(o.ts for o in obs)
    for t in (last + 2_500, last + 60_000):
        assert w.tick(t).action == "quiet"
    assert llm_calls == []


def test_plan_flags_missing_company_and_drafts_without_it():
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop = writer.template_sop(d.candidate, segment(w.observations, snap), snap)
    records = [r for r in snap.records if r.id in d.candidate.remaining_entities]
    pf = writer.plan(sop, records, "run-1")
    assert pf.drafts["L09"] == "Hi Ben, great to connect."
    assert pf.drafts["L04"] == "Hi Jan, great to connect — curious how Kontor AG handles outreach."
    assert [i["record_id"] for i in pf.issues] == ["L09"]


def test_save_then_recall_on_reordered_sheet(tmp_path, llm_calls):
    store = SkillStore(tmp_path)
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop = writer.draft_sop(d.candidate, segment(w.observations, snap), snap)
    values = [v for r in snap.records for k, v in r.fields.items() if k != "Status" and v]
    saved = store.save(sop, writer.skill_md(sop), values)
    for f in ("sop.json", "SKILL.md", "history.jsonl"):
        text = (tmp_path / saved.id / f).read_text()
        assert not any(n in text for n in names(snap)), f
        assert "example.com" not in text

    # fresh process, fresh sheet with reordered columns, one lead up to the Message click
    w2, obs2, snap2 = watch("fresh-sheet-reordered", store=SkillStore(tmp_path))
    d2 = w2.tick(max(o.ts for o in obs2) + 2_500)
    assert d2.action == "offer" and d2.reason == "recall"
    assert d2.candidate.matched_skill_id == saved.id
    assert d2.candidate.remaining_entities == ["F02", "F03", "F04", "F05"]
    assert llm_calls == []


def test_without_saved_skill_one_round_is_quiet():
    w, obs, _ = watch("fresh-sheet-reordered")
    assert w.tick(max(o.ts for o in obs) + 2_500).action == "quiet"


def test_not_now_mutes_and_never_suppresses(tmp_path):
    store = SkillStore(tmp_path)
    w, obs, _ = watch("two-leads", store)
    last = max(o.ts for o in obs)
    d = w.tick(last + 2_500)
    w.busy, w.last_offer_ms = False, None
    w.mute(d.key, last + 2_500)
    assert w.tick(last + 5_000).reason == "muted"
    store.suppress(d.key)
    assert w.tick(last + 11 * 60_000).reason == "never"


def _question(rid, pick_company):
    return Question(
        id=f"q-{rid}",
        run_id="r",
        record_id=rid,
        node_id="n6",
        reason="several_matches",
        text="Which one?",
        options=[
            {
                "id": "a",
                "title": "A",
                "matched": ["name matches", "company matches"]
                if pick_company
                else ["name matches"],
            },
            {
                "id": "b",
                "title": "B",
                "matched": ["name matches"]
                if pick_company
                else ["name matches", "company matches"],
            },
        ],
    )


def test_patch_proposes_company_rule_and_replays():
    cols = ["LeadID", "Name", "Company", "Status"]
    rule, sentence = writer.patch(_question("L04", True), "a", [], cols)
    assert (rule.field, rule.op, rule.value_from) == ("company", "equals", "lead.company")
    assert "company" in sentence
    # an earlier answer that picked the option WITHOUT the company match contradicts the rule
    assert writer.patch(_question("L06", True), "a", [(_question("L04", True), "b")], cols) is None
