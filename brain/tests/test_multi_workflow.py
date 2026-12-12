"""T0025: detection tells workflows apart (docs/multi-workflow.md §4, M1-M4). No LLM calls.

Fixtures: tests/fixtures/multi/ (rebuild: uv run python tests/fixtures/make_multi.py).
"""

from pathlib import Path

import pytest

from ai import llm
from brain import writer
from brain.gate import Watcher, is_routine
from brain.mining import (
    canon_tokens,
    event_token,
    prefixspan,
    rank,
    sessionize,
    site_of,
    to_candidate,
    token_app,
)
from brain.skills import SkillStore
from sensor.schema import Observation, SourceSnapshot

MULTI = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "multi"
NOISE = ("focus", "idle", "selection", "navigate")


@pytest.fixture
def llm_calls(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append(args)
        raise AssertionError("no LLM call expected")

    monkeypatch.setattr(llm, "ask", fake)
    monkeypatch.setattr(llm, "ask_json", fake)
    return calls


def load(name):
    obs = [Observation.model_validate_json(x)
           for x in (MULTI / f"{name}.jsonl").read_text().splitlines() if x]
    snap = SourceSnapshot.model_validate_json((MULTI / f"{name}.snapshot.json").read_text())
    return obs, snap


def routines(obs, snap):
    sessions = sessionize(obs)
    ranked = rank(prefixspan([s.tokens for s in sessions], min_support=2, min_len=3), sessions)
    return sessions, [to_candidate(rc, snap, sessions) for rc in ranked
                      if is_routine(rc, sessions)]


def watch(obs, snap, **kw):
    w = Watcher(**kw)
    w.snapshot = snap
    for o in obs:
        w.ingest(o)
    return w


# ---- tokens ------------------------------------------------------------------------------------


def test_site_of_names_the_mock_apps_and_falls_back_to_host_port():
    assert site_of("http://127.0.0.1:8790/in/anna") == "network"
    assert site_of("http://localhost:8791/contacts/new") == "crm"
    assert site_of("http://127.0.0.1:8792/invoices") == "erp"
    assert site_of("http://127.0.0.1:9000/x") == "127.0.0.1:9000"
    assert site_of("https://example.com/a") == "example.com"
    assert site_of(None) is None and site_of("") is None


def test_browser_tokens_carry_the_site_and_old_tokens_still_load():
    obs, _ = load("crm")
    toks = sessionize(obs)[0].tokens
    assert "browser@crm|click|button:btn-save" not in toks  # the submit's click is the submit
    assert "browser@crm|submit|button:btn-save" in toks
    assert "browser@crm|outcome|outcome:verified" in toks
    assert all(token_app(t) in ("browser", "spreadsheet") for t in toks)
    # a browser event without a url keeps the site of the page before it
    click = next(o for o in obs if o.kind == "click" and o.app.app_class == "browser")
    assert event_token(click.model_copy(update={"url": None}), "crm").startswith("browser@crm|")
    # skills saved before T0025 still canonicalize (they just no longer match live tokens)
    assert canon_tokens(["browser|paste|textfield:search-input"]) == [
        "browser|text_commit|textfield:search-input"]


# ---- M1: one routine per workflow, named, with its status column -------------------------------


@pytest.mark.parametrize("name, key, title, status", [
    ("outreach", "sheet|network|submit|button:send-button", "Leads → network", ("Status", "Sent")),
    ("crm", "sheet|crm|submit|button:btn-save", "Leads → CRM", ("CRM", "Added")),
    ("invoices", "pdf|erp|submit|button:erp-book", "Invoices → ERP", (None, None)),
])
def test_m1_each_workflow_is_one_named_routine(name, key, title, status, llm_calls):
    obs, snap = load(name)
    _sessions, found = routines(obs, snap)
    assert len(found) == 1
    c = found[0]
    assert (c.workflow_key, c.workflow_name) == (key, title)
    assert (c.status_field, c.status_value) == status
    d = watch(obs, snap).tick(obs[-1].ts + 2_500)
    assert d.action == "offer" and d.key == key and d.candidate.workflow_name == title
    assert llm_calls == []


# ---- M2: A x2 then B x2 on one sheet: two routines, the offer names B ---------------------------


def test_m2_outreach_then_crm_stay_apart_and_the_latest_is_offered(llm_calls):
    obs, snap = load("outreach-then-crm")
    sessions, found = routines(obs, snap)
    assert len(sessions) == 4
    assert {c.workflow_name for c in found} == {"Leads → network", "Leads → CRM"}
    assert len({c.workflow_key for c in found}) == 2
    d = watch(obs, snap).tick(obs[-1].ts + 2_500)
    assert d.action == "offer" and d.candidate.workflow_name == "Leads → CRM"
    assert d.key == "sheet|crm|submit|button:btn-save"


def test_mute_and_never_go_by_the_workflow_key():
    obs, snap = load("outreach-then-crm")
    w = watch(obs, snap, suppressed=lambda k: k == "sheet|crm|submit|button:btn-save")
    assert w.tick(obs[-1].ts + 2_500).reason == "never"
    w2 = watch(obs, snap)
    now = obs[-1].ts + 2_500
    w2.mute("sheet|crm|submit|button:btn-save", now)
    assert w2.tick(now + 1).reason == "muted"


# ---- M3: Sent by outreach is still open for the CRM --------------------------------------------


def test_m3_a_lead_sent_by_outreach_is_still_eligible_for_crm():
    obs, snap = load("crm")
    by_id = {r.id: r for r in snap.records}
    assert by_id["L003"].fields["Status"] == "Sent" and by_id["L003"].fields["CRM"] == ""
    _s, (crm,) = routines(obs, snap)
    assert crm.remaining_entities == [f"L{i:03d}" for i in range(3, 11)]
    # the outreach routine on the same snapshot still skips the Sent leads
    obs_a, _ = load("outreach")
    _s, (outreach,) = routines(obs_a, snap)
    assert outreach.remaining_entities == [f"L{i:03d}" for i in range(5, 11)]


# ---- M4: recall picks the right saved routine from its first steps -----------------------------


def _save(store, name):
    obs, snap = load(name)
    d = watch(obs, snap).tick(obs[-1].ts + 2_500)
    sop, plan = writer.draft_sop(d.routine, d.sessions, snap)
    assert sop.workflow_key == d.key and sop.workflow_name == d.candidate.workflow_name
    store.save(sop, writer.skill_md(sop), [], plan=plan)
    return sop


def _first_steps(name, steps):
    obs, _ = load(name)
    out, n = [], 0
    for o in obs:
        out.append(o)
        n += o.kind not in NOISE
        if n == steps:
            return out
    raise AssertionError("fixture too short")


def _no_tiebreak(live, tied):
    raise AssertionError(f"tie-break called for {[s.id for s in tied]}")


@pytest.mark.parametrize("name, want", [("crm", "Leads → CRM"), ("outreach", "Leads → network")])
def test_m4_recall_picks_the_saved_workflow_without_a_tiebreak(tmp_path, name, want, llm_calls):
    store = SkillStore(tmp_path)
    saved = {s.workflow_name: s for s in (_save(store, "outreach"), _save(store, "crm"))}
    _o, snap = load("crm")  # has every column both routines need
    w = Watcher(skills=store.load_all, suppressed=store.is_suppressed, tiebreak=_no_tiebreak)
    w.snapshot = snap
    # outreach starts with the sheet copy, Leads → CRM with "Kontakt erstellen" in the CRM:
    # the first two live steps already tell them apart
    live = _first_steps(name, 2)
    for o in live:
        w.ingest(o)
    d = w.tick(live[-1].ts + 500)
    assert d.action == "offer" and d.reason == "recall"
    assert d.candidate.matched_skill_id == saved[want].id
    assert d.candidate.workflow_name == want and d.key == saved[want].workflow_key
    assert llm_calls == []


# ---- what the pet gets (T0027) -----------------------------------------------------------------


def test_saved_routines_carry_the_workflow_for_the_routines_tab(tmp_path):
    from brain.home import routines as saved_routines

    store = SkillStore(tmp_path)
    _save(store, "crm")
    (r,) = saved_routines(store)
    assert r["workflowKey"] == "sheet|crm|submit|button:btn-save"
    assert r["workflowName"] == "Leads → CRM"
    assert sorted(r["apps"]) == ["browser", "spreadsheet"]  # no "browser@crm" in the app list


def test_skills_sharing_the_first_steps_wait_for_the_next_step_not_the_tiebreak(tmp_path):
    """Two saved skills that start with the same 2 steps and differ at step 3: quiet after 2 live
    steps (no tie-break call), the right one after 3."""
    store = SkillStore(tmp_path)
    a = _save(store, "outreach")
    twin = a.model_copy(update={
        "id": a.id + "-twin", "workflow_key": "sheet|crm|other", "workflow_name": "Leads → CRM",
        "trigger_prefix": [*a.trigger_prefix[:2], "browser@crm|click|button:btn-new-contact"]})
    store.save(twin, writer.skill_md(twin), [])
    _o, snap = load("outreach")
    for steps, action in ((2, "quiet"), (3, "offer")):
        w = Watcher(skills=store.load_all, suppressed=store.is_suppressed, tiebreak=_no_tiebreak)
        w.snapshot = snap
        live = _first_steps("outreach", steps)
        for o in live:
            w.ingest(o)
        d = w.tick(live[-1].ts + 500)
        assert d.action == action
    assert d.candidate.matched_skill_id == a.id

