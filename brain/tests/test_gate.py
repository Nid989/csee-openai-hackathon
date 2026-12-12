import pytest

import ai.llm as llm
from brain import writer
from brain.gate import Watcher
from brain.plan import RoutinePlan, build_plan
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


def draft(d, snap):
    """The SOP the brain builds for a discovery decision (LLM off: deterministic plan)."""
    return writer.draft_sop(d.routine, d.sessions, snap)


def test_two_leads_offers_discovery_with_zero_llm_calls(llm_calls):
    w, obs, _snap = watch("two-leads")
    last = max(o.ts for o in obs)
    # no waiting for a pause: the routine is offered as soon as it is detected
    d = w.tick(last + 1)
    assert d.action == "offer" and d.reason == "discovery"
    assert d.candidate.repetitions == 2 and d.candidate.confidence >= 0.75
    # the candidate is a PrefixSpan pattern over the two sessions, ending in the sheet write
    assert d.routine.support == 2 and d.routine.session_indices == [0, 1]
    assert d.candidate.signature == d.routine.tokens
    assert d.routine.tokens[-2:] == [
        "browser@network|outcome|outcome:verified",  # T0025: site in the token
        "spreadsheet|text_commit|cell:<Status>",
    ]
    assert d.key == d.candidate.workflow_key == "sheet|network|submit|button:send-button"
    assert d.candidate.workflow_name == "Leads → network"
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
    # no cooldown: while the offer is open it stays quiet, after that it may speak again
    w.busy = True
    assert w.tick(last + 10_000).reason == "busy"
    w.busy = False
    assert w.tick(last + 10_000).action == "offer"


def test_two_leads_template_sop_is_valid_with_decide(llm_calls):
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop, plan = draft(d, snap)
    assert llm_calls == []
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    decide = next(n for n in nodes if n.type == "DECIDE")
    assert decide.candidates_from["name_header"] == "Name"
    assert decide.candidates_from["item_selector"] == '[data-testid^="result-"]'
    assert any(n.type == "GENERATE" for n in nodes)
    send = next(n for n in nodes if n.risk == "irreversible")
    assert (send.target.hints or {}).get("testid") == "send-button"
    assert any(n.verb == "write_field" and n.field == "Status" for n in nodes)
    allowed = {o.id for o in obs}
    assert all(n.evidence_event_ids and set(n.evidence_event_ids) <= allowed for n in nodes)
    # rule 7: every node comes from one plan step, with the step JSON fields
    assert isinstance(plan, RoutinePlan) and len(plan.steps) == len(d.routine.tokens)
    assert {n.id for n in nodes} <= {f"n{s.step}" for s in plan.steps}
    assert any(s.irreversible for s in plan.steps)
    assert sop.name == plan.name and sop.when_to_use == plan.description
    assert sop.trigger_prefix == d.routine.tokens[:3]
    assert (
        sop.message_template
        == "Hi {Name.first}, great to connect — curious how {Company} handles outreach."
    )
    assert set(sop.required_columns) == {"Name", "Company", "Status"}
    assert not any(n in sop.model_dump_json() for n in names(snap))


def test_llm_names_the_plan_and_bad_plans_fall_back(monkeypatch):
    """Rule 4: the LLM only names the found candidate (typed RoutinePlan); a plan that changes
    the steps falls back to the deterministic one, and the SOP structure never comes from it."""
    import brain.plan as bplan

    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    ref = build_plan(d.routine, d.sessions)
    monkeypatch.setattr(bplan, "_llm_enabled", lambda: True)
    schemas = []

    def answer(plan):
        def fake(prompt, schema, *a, **k):
            schemas.append(schema)
            assert not any(n in prompt for n in names(snap))  # masked tokens only
            return plan

        return fake

    bad = ref.model_copy(update={"name": "LLM name", "steps": ref.steps[:-1]})
    monkeypatch.setattr(llm, "ask_json", answer(bad))
    sop, plan = draft(d, snap)
    assert plan.name == ref.name and sop.name == ref.name  # fell back
    good = ref.model_copy(update={"name": "Lead outreach", "description": "Message each lead."})
    monkeypatch.setattr(llm, "ask_json", answer(good))
    sop2, _plan2 = draft(d, snap)
    assert (sop2.name, sop2.when_to_use) == ("Lead outreach", "Message each lead.")
    assert [n.id for sg in sop2.subgoals for n in sg.nodes] == [
        n.id for sg in sop.subgoals for n in sg.nodes
    ]
    assert schemas == [RoutinePlan, RoutinePlan]
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("401")))
    assert draft(d, snap)[1].name == ref.name  # provider down: template plan, demo stays green


def test_noisy_stays_quiet(llm_calls):
    w, obs, _ = watch("noisy")
    last = max(o.ts for o in obs)
    for t in (last + 2_500, last + 60_000):
        assert w.tick(t).action == "quiet"
    assert llm_calls == []


def test_plan_flags_missing_company_and_drafts_without_it():
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop, _plan = draft(d, snap)
    records = [r for r in snap.records if r.id in d.candidate.remaining_entities]
    pf = writer.plan(sop, records, "run-1")
    assert pf.drafts["L09"] == "Hi Ben, great to connect."
    assert pf.drafts["L04"] == "Hi Jan, great to connect — curious how Kontor AG handles outreach."
    assert [i["record_id"] for i in pf.issues] == ["L09"]


def test_save_then_recall_on_reordered_sheet(tmp_path, llm_calls):
    store = SkillStore(tmp_path)
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop, plan = draft(d, snap)
    values = [v for r in snap.records for k, v in r.fields.items() if k != "Status" and v]
    saved = store.save(sop, writer.skill_md(sop), values, plan=plan)
    stored = RoutinePlan.model_validate_json((tmp_path / saved.id / "plan.json").read_text())
    assert [s.step for s in stored.steps] == [s.step for s in plan.steps]
    for f in ("sop.json", "plan.json", "SKILL.md", "history.jsonl"):
        text = (tmp_path / saved.id / f).read_text()
        assert not any(n in text for n in names(snap)), f
        assert "example.com" not in text

    # fresh process, fresh sheet with reordered columns, one lead up to the Message click
    w2, obs2, _snap2 = watch("fresh-sheet-reordered", store=SkillStore(tmp_path))
    d2 = w2.tick(max(o.ts for o in obs2) + 2_500)
    assert d2.action == "offer" and d2.reason == "recall"
    assert d2.candidate.matched_skill_id == saved.id
    assert d2.recall_steps <= 3  # offered after the first 2-3 steps of the saved routine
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
    w.busy = False
    w.mute(d.key, last + 2_500, minutes=2)
    assert w.tick(last + 5_000).reason == "muted"
    assert w.tick(last + 2_500 + 2 * 60_000 - 1).reason == "muted"
    assert w.tick(last + 2_500 + 2 * 60_000).action == "offer"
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


def test_recall_fires_after_the_first_three_steps(tmp_path, llm_calls):
    store = SkillStore(tmp_path)
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop, plan = draft(d, snap)
    store.save(sop, writer.skill_md(sop), [], plan=plan)

    obs2, snap2 = load("fresh-sheet-reordered")
    w2 = Watcher(skills=store.load_all, suppressed=store.is_suppressed)
    w2.snapshot = snap2
    steps = 0
    for o in obs2:
        w2.ingest(o)
        if o.kind not in ("focus", "idle", "selection", "navigate"):
            steps += 1
        if steps == 3:
            break
    d2 = w2.tick(o.ts + 2_500)
    assert d2.action == "offer" and d2.reason == "recall" and d2.recall_steps <= 3
    assert "F01" not in d2.candidate.remaining_entities  # the record the human is on
    assert llm_calls == []


def _untyped_objects(schema: dict) -> list[str]:
    """Paths of JSON-schema objects without declared properties (OpenAI strict mode rejects
    them: e.g. a `dict` field)."""
    bad = []
    defs = schema.get("$defs", {})

    def walk(node, path):
        if isinstance(node, dict):
            if node.get("type") == "object" and not node.get("properties"):
                bad.append(path)
            if node.get("additionalProperties") not in (None, False):
                bad.append(path + ".additionalProperties")
            for k, v in node.items():
                walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk({k: v for k, v in schema.items() if k != "$defs"}, "$")
    for name, d in defs.items():
        walk(d, f"$defs.{name}")
    return bad


def test_every_ask_json_schema_is_strict_safe():
    from brain.plan import RoutinePlan as RP
    from executor.vision_lane import VisionPick, VisionPoint

    for schema in (RP, writer.DraftList, writer.PatchOut, VisionPick, VisionPoint):
        assert _untyped_objects(schema.model_json_schema()) == [], schema.__name__


def test_selecting_the_next_row_does_not_remove_it_from_the_offer():
    w, obs, _snap = watch("two-leads")
    last = max(o.ts for o in obs)
    nxt = obs[-1].model_copy(update={"id": "sel-next", "ts": last + 100, "kind": "selection",
                                     "record_ref": {"record_id": "L03", "field": "Status"}})
    w.ingest(nxt)
    d = w.tick(last + 2_600)
    assert d.action == "offer" and "L03" in d.candidate.remaining_entities


def _two_skills_with_the_same_start(tmp_path):
    store = SkillStore(tmp_path)
    w, obs, snap = watch("two-leads")
    d = w.tick(max(o.ts for o in obs) + 2_500)
    sop, plan = draft(d, snap)
    store.save(sop, writer.skill_md(sop), [], plan=plan)
    twin = sop.model_copy(update={"id": sop.id + "-b", "name": "Other outreach"})
    store.save(twin, writer.skill_md(twin), [], plan=plan)
    return store, sop, twin


def _live_recall_watcher(store, tiebreak):
    obs2, snap2 = load("fresh-sheet-reordered")
    w2 = Watcher(skills=store.load_all, suppressed=store.is_suppressed, tiebreak=tiebreak)
    w2.snapshot = snap2
    steps = 0
    for o in obs2:
        w2.ingest(o)
        if o.kind not in ("focus", "idle", "selection", "navigate"):
            steps += 1
        if steps == 3:
            break
    return w2, o.ts + 2_500


def test_tie_between_two_skills_is_quiet_without_tiebreak_and_asks_decide_once(tmp_path):
    from ai.decisions import Answer
    from brain.skills import pick_skill

    store, sop, twin = _two_skills_with_the_same_start(tmp_path)
    w2, now = _live_recall_watcher(store, None)
    assert w2.tick(now).action == "quiet"  # unchanged: a tie stays quiet

    calls = []

    def decide(text, questions, images):
        calls.append(questions[0].choices)
        return {"skill": Answer(type="choice", name="skill", choice=twin.id, confidence=0.9)}

    w3, now = _live_recall_watcher(store, lambda live, tied: pick_skill(live, tied, decide))
    d = w3.tick(now)
    assert d.action == "offer" and d.candidate.matched_skill_id == twin.id
    w3.tick(now + 250)
    assert len(calls) == 1  # cached per (skills, live prefix): a tick runs 4x a second
    assert calls[0][-1] == "none" and set(calls[0][:-1]) == {sop.id, twin.id}


def test_pick_skill_none_doubt_refusal_and_failure_stay_quiet(tmp_path):
    from ai.decisions import Answer
    from brain.skills import pick_skill

    _store, sop, twin = _two_skills_with_the_same_start(tmp_path)

    def ans(**kw):
        kind = kw.pop("type", "choice")
        return lambda text, qs, imgs: {"skill": Answer(type=kind, name="skill", **kw)}

    def boom(*_a):
        raise RuntimeError("down")

    live = list(sop.trigger_prefix[:2])
    assert pick_skill(live, [sop, twin], ans(choice=sop.id, confidence=0.8)) is sop
    for bad in (ans(choice="none", confidence=0.9), ans(choice=sop.id, confidence=0.3),
                ans(type="refusal"), boom, None):
        assert pick_skill(live, [sop, twin], bad) is None
    assert pick_skill(live, [sop], ans(choice=sop.id, confidence=0.9)) is None  # not a tie


def test_background_tiebreak_never_blocks_tick(tmp_path):
    import threading

    from ai.decisions import Answer
    from brain.skills import pick_skill

    store, _sop, twin = _two_skills_with_the_same_start(tmp_path)
    release = threading.Event()

    def slow_decide(text, questions, images):
        release.wait(5)
        return {"skill": Answer(type="choice", name="skill", choice=twin.id, confidence=0.9)}

    obs2, snap2 = load("fresh-sheet-reordered")
    w = Watcher(skills=store.load_all, suppressed=store.is_suppressed,
                tiebreak=lambda live, tied: pick_skill(live, tied, slow_decide),
                background_tiebreak=True)
    w.snapshot = snap2
    steps = 0
    for o in obs2:
        w.ingest(o)
        steps += o.kind not in ("focus", "idle", "selection", "navigate")
        if steps == 3:
            break
    now = o.ts + 2_500
    assert w.tick(now).action == "quiet"  # returns at once while decide() is still thinking
    release.set()
    for _ in range(100):
        d = w.tick(now)
        if d.action == "offer":
            break
        import time
        time.sleep(0.02)
    assert d.action == "offer" and d.candidate.matched_skill_id == twin.id


def test_mute_minutes_and_default_from_env(monkeypatch):
    import importlib

    import brain.gate as gate

    monkeypatch.setenv("PET_MUTE_S", "30")
    g = importlib.reload(gate)
    assert g.MUTE_MS == 30_000
    w = g.Watcher()
    assert w.mute("k", 1_000) == 31_000  # no pick: PET_MUTE_S
    assert w.mute("k", 1_000, minutes=1) == 61_000
    assert w.mute("k", 1_000, minutes=5) == 301_000
    w.clear_mutes()
    assert w.muted_until == {}
    monkeypatch.delenv("PET_MUTE_S")
    importlib.reload(gate)


def test_typed_name_still_gets_a_pick_profile_step(llm_calls):
    """The human typed the name into the search box instead of pasting it: the result click must
    still become a DECIDE (pick the matching profile), never a click on the recorded lead's
    result."""
    obs, snap = load("two-leads")
    typed = []
    for o in obs:
        if o.kind == "paste":  # same box, the name arrives as typed text instead of a paste
            name = next(x.target.label for x in reversed(typed) if x.kind == "copy")
            o = o.model_copy(update={"kind": "text_commit", "text": name, "clip_hash": None})
        if o.kind == "copy":
            typed.append(o)
            o = o.model_copy(update={"kind": "selection"})  # read in the sheet, never copied
        typed.append(o)
    w = Watcher()
    w.snapshot = snap
    for o in typed:
        w.ingest(o)
    d = w.tick(max(o.ts for o in typed) + 1)
    assert d.action == "offer"
    sop, _plan = draft(d, snap)
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    assert any(n.type == "DECIDE" for n in nodes)
    assert not any(n.type == "EXECUTE" and n.verb == "click" and n.target and n.target.label
                   and "Roth" in n.target.label for n in nodes)


def _rounds(obs):
    out, cur = [], []
    for o in obs:
        if o.kind == "copy" and cur and any(x.kind == "outcome" for x in cur):
            out.append(cur[:-1])  # the click on the next lead's cell starts the next round
            cur = cur[-1:]
        cur.append(o)
    return [*out, cur]


def _typed(r):
    res, name = [], None
    for o in r:
        if o.kind == "copy":
            name, o = o.target.label, o.model_copy(update={"kind": "selection"})
        elif o.kind == "paste":
            o = o.model_copy(update={"kind": "text_commit", "text": name, "clip_hash": None})
        res.append(o)
    return res


def _status_first(r):
    st = [o for o in r if o.kind == "text_commit" and (o.record_ref or {}).get("field") == "Status"]
    rest = [o for o in r if o not in st]
    i = next(k for k, o in enumerate(rest) if o.app.app_class == "browser")
    return rest[:i] + st + rest[i:]


def _clicked_search(r):
    """Clicked the Search button instead of pressing Enter."""
    from sensor.schema import Target as STarget

    out = []
    for o in r:
        if o.kind == "key_command" and (o.key or "").lower() == "enter":
            o = o.model_copy(update={"kind": "click", "key": None, "target": STarget(
                role="button", label="Search", hints={"testid": "search-submit"}, via="dom")})
        out.append(o)
    return out


def _closed_dialog_after_send(r):
    """Clicked a Close button after the message went out."""
    from sensor.schema import Target as STarget

    i = next(k for k, o in enumerate(r) if o.kind == "outcome")
    close = r[i].model_copy(update={"kind": "click", "outcome": None, "id": r[i].id + "-close",
                                    "target": STarget(role="button", label="Close", via="dom")})
    return [*r[: i + 1], close, *r[i + 1:]]


def _retime(rounds):
    out, t = [], 1_000_000
    for r in rounds:
        for o in r:
            t += 700
            out.append(o.model_copy(update={"ts": t}))
        t += 3_000
    return out


@pytest.mark.parametrize("variant", ["pasted+typed", "typed+pasted", "typed+typed",
                                     "status-first", "typed+status-first", "enter+click",
                                     "click+enter", "close-after-send"])
def test_mixed_ways_of_doing_a_lead_still_give_a_complete_plan(variant, llm_calls):
    """People paste one lead and type the next, or set Status before sending: the routine is still
    found, and its plan still enters the name, picks the profile, writes and sends the message."""
    obs, snap = load("two-leads")
    a, b = _rounds(obs)
    rounds = {"pasted+typed": [a, _typed(b)], "typed+pasted": [_typed(a), b],
              "typed+typed": [_typed(a), _typed(b)], "status-first": [_status_first(a), b],
              "typed+status-first": [_status_first(_typed(a)), b],
              "enter+click": [a, _clicked_search(b)], "click+enter": [_clicked_search(a), b],
              "close-after-send": [_closed_dialog_after_send(a),
                                   _closed_dialog_after_send(b)]}[variant]
    seq = _retime(rounds)
    w = Watcher()
    w.snapshot = snap
    for o in seq:
        w.ingest(o)
    d = w.tick(max(o.ts for o in seq) + 1)
    assert d.action == "offer"
    sop, _plan = draft(d, snap)
    nodes = [n for sg in sop.subgoals for n in sg.nodes]
    verbs = [(n.type, n.verb) for n in nodes]
    assert ("EXECUTE", "input") in verbs or ("EXECUTE", "paste") in verbs  # the name goes in
    assert any(n.type == "DECIDE" for n in nodes) and any(n.type == "GENERATE" for n in nodes)
    assert any(n.risk == "irreversible" for n in nodes)  # the send
    assert any(n.verb == "submit"
               or (n.target and (n.target.hints or {}).get("testid") == "search-submit")
               for n in nodes)  # the search is triggered, by Enter or by the button
    send = next(i for i, n in enumerate(nodes) if n.risk == "irreversible")
    assert all(n.app_class == "spreadsheet" for n in nodes[send + 1:])  # only bookkeeping after


def test_a_word_shared_with_the_notes_is_not_a_placeholder():
    """ "our hackathon" + the note "Hackathon sponsor, …" once made Notes required: rows without a
    note were held back."""
    from brain.writer import message_template_of

    values = {"Name": "Marco Rossi", "Company": "Helio Energy", "Notes": "Hackathon sponsor, later"}
    text = message_template_of("Hi Marco, thank you for sponsoring our hackathon!", values)
    assert text == "Hi {Name.first}, thank you for sponsoring our hackathon!"
