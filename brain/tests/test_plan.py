"""Tests for routine plans, SOP round-trip, LLM naming fallback, and irreversible marking."""

import ai.llm as llm
from brain import plan as plan_mod
from brain.mining import prefixspan, rank, sessionize
from brain.plan import (
    PlanParam,
    PlanStep,
    PlanTarget,
    PlanVerify,
    build_plan,
    mark_irreversible,
    name_routine,
    plan_to_sop,
    sop_to_plan,
)
from brain.schema import Check, Sop, SopNode, Subgoal, ValueRef
from brain.tests.helpers import load, names
from sensor.schema import Target


def test_sop_plan_round_trip_lossless_for_shared_fields():
    sop = Sop(
        id="sop-outreach",
        version=3,
        name="Lead Outreach",
        when_to_use="Copy lead name from sheet and send an intro message.",
        not_for="Already sent rows.",
        trigger_apps=["spreadsheet", "browser"],
        trigger_prefix=["spreadsheet|copy|cell:<Name>", "browser|paste|textfield:search-input"],
        required_columns=["Name", "Status"],
        params=[{"name": "Name", "source": "Leads!header=Name"}],
        subgoals=[
            Subgoal(
                name="Step 1 in spreadsheet",
                nodes=[
                    SopNode(
                        id="n1",
                        goal="Read Name",
                        type="EXECUTE",
                        app_class="spreadsheet",
                        verb="read_field",
                        field="Name",
                        target=Target(role="cell", label="{lead.Name}", via="app"),
                        slot=ValueRef(kind="binding", source="Leads!header=Name"),
                    )
                ],
            ),
            Subgoal(
                name="Step 2 in browser",
                nodes=[
                    SopNode(
                        id="n2",
                        goal="Write message",
                        type="GENERATE",
                        app_class="browser",
                        verb="input",
                        target=Target(
                            role="textfield",
                            label="Write a message",
                            hints={"testid": "msg-box", "selector": '[data-testid="msg-box"]'},
                            via="dom",
                        ),
                    ),
                    SopNode(
                        id="n3",
                        goal="Send message",
                        type="EXECUTE",
                        app_class="browser",
                        verb="submit",
                        target=Target(
                            role="button",
                            label="Send",
                            hints={"testid": "send-button"},
                            via="dom",
                        ),
                        expect=[
                            Check(
                                kind="target_visible",
                                target=Target(
                                    role="other",
                                    label="Sent",
                                    hints={"testid": "sent-toast"},
                                    via="dom",
                                ),
                                value="outgoing message in thread",
                            )
                        ],
                        risk="irreversible",
                    ),
                ],
            ),
        ],
        message_template="Hi {Name.first}!",
    )

    rp = sop_to_plan(sop)
    assert rp.name == "Lead Outreach"
    assert rp.description == "Copy lead name from sheet and send an intro message."
    assert rp.params == [PlanParam(name="Name", source="Leads!header=Name")]
    assert len(rp.steps) == 3

    assert rp.steps[0].app == "spreadsheet"
    assert rp.steps[0].action == "read_field"
    assert rp.steps[0].target.field == "Name"
    assert rp.steps[0].fallback == ["api", "selector", "vision"]

    assert rp.steps[1].target.testid == "msg-box"
    assert rp.steps[1].target.selector == '[data-testid="msg-box"]'
    assert rp.steps[1].fallback == ["selector", "vision"]

    assert rp.steps[2].irreversible is True
    assert rp.steps[2].verify is not None
    assert rp.steps[2].verify.kind == "target_visible"
    assert rp.steps[2].verify.target is not None
    assert rp.steps[2].verify.target.testid == "sent-toast"
    assert rp.steps[2].verify.value == "outgoing message in thread"

    sop2 = plan_to_sop(rp, base_sop_id=sop.id, version=sop.version)
    assert sop2.id == sop.id
    assert sop2.version == sop.version
    assert sop2.name == sop.name
    assert sop2.when_to_use == sop.when_to_use
    assert sop2.params == sop.params

    rp2 = sop_to_plan(sop2)
    assert rp2 == rp


def test_name_routine_fallback_with_brain_llm_off(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "off")
    called = []
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: called.append(a))

    obs, snap = load("two-leads")
    sessions = sessionize(obs)
    ranked = rank(prefixspan([s.tokens for s in sessions], min_support=2, min_len=3), sessions)
    rc = ranked[0]

    rp = name_routine(rc, sessions)
    assert called == []
    assert len(rp.steps) == len(rc.tokens)
    assert any(p.name == "Name" for p in rp.params)
    # Deterministic plan still respects rule 8 irreversible marking.
    submit_steps = [
        s for s in rp.steps if s.action == "submit" and s.target.testid == "send-button"
    ]
    assert submit_steps and submit_steps[0].irreversible is True
    # No raw lead names leak into the plan.
    dump = rp.model_dump_json()
    assert not any(n in dump for n in names(snap))


def test_name_routine_validates_llm_output_and_masks_prompt(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "on")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    obs, snap = load("two-leads")
    sessions = sessionize(obs)
    rc = rank(prefixspan([s.tokens for s in sessions], min_support=2, min_len=3), sessions)[0]
    ref = build_plan(rc, sessions)

    prompts_seen = []

    # 1. Invalid LLM output (wrong step count) -> falls back to deterministic plan.
    bad_count = ref.model_copy(update={"name": "Bad", "steps": ref.steps[:-1]})
    monkeypatch.setattr(
        llm,
        "ask_json",
        lambda prompt, schema, system=None: (prompts_seen.append(prompt), bad_count)[1],
    )
    assert name_routine(rc, sessions) == ref
    assert len(prompts_seen) == 1
    assert not any(n in prompts_seen[0] for n in names(snap))
    assert "example.com" not in prompts_seen[0]

    # 2. Invalid LLM output (unknown action) -> falls back to deterministic plan.
    bad_action = ref.model_copy(
        update={
            "steps": [
                ref.steps[0].model_copy(update={"action": "teleport"}),
                *ref.steps[1:],
            ]
        }
    )
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: bad_action)
    assert name_routine(rc, sessions) == ref

    # 3. Valid LLM output -> accepted, and irreversible cannot be cleared.
    cleared_irrev = ref.model_copy(
        update={
            "name": "Send Lead Intro",
            "description": "Looks up each lead and sends a personalized intro.",
            "steps": [s.model_copy(update={"irreversible": False}) for s in ref.steps],
        }
    )
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: cleared_irrev)
    accepted = name_routine(rc, sessions)
    assert accepted.name == "Send Lead Intro"
    assert len(accepted.steps) == len(ref.steps)
    send_step = next(s for s in accepted.steps if s.target.testid == "send-button")
    assert send_step.irreversible is True


def test_irreversible_marking_rules():
    # Case 1: send/submit after messaging text input -> irreversible=True
    steps_msg = mark_irreversible(
        [
            PlanStep(
                step=1,
                app="browser",
                action="input",
                target=PlanTarget(role="textfield", label="Write a message"),
                fallback=["selector", "vision"],
            ),
            PlanStep(
                step=2,
                app="browser",
                action="click",
                target=PlanTarget(role="button", label="Send"),
                fallback=["selector", "vision"],
            ),
        ]
    )
    assert steps_msg[0].irreversible is False
    assert steps_msg[1].irreversible is True

    # Case 2: search submit (not messaging, no sent-message verify) -> irreversible=False
    steps_search = mark_irreversible(
        [
            PlanStep(
                step=1,
                app="browser",
                action="input",
                target=PlanTarget(role="textfield", label="Search people"),
                fallback=["selector", "vision"],
            ),
            PlanStep(
                step=2,
                app="browser",
                action="submit",
                target=PlanTarget(role="textfield", label="Search people"),
                fallback=["selector", "vision"],
            ),
        ]
    )
    assert steps_search[1].irreversible is False

    # Case 3: submit whose verify checks a sent message -> irreversible=True
    steps_verify = mark_irreversible(
        [
            PlanStep(
                step=1,
                app="browser",
                action="submit",
                target=PlanTarget(role="button", label="Confirm"),
                fallback=["selector", "vision"],
                verify=PlanVerify(kind="state_changed", value="outgoing message in thread"),
            )
        ]
    )
    assert steps_verify[0].irreversible is True
    assert plan_mod._verify_checks_sent_message(steps_verify[0].verify)
