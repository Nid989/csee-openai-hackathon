# ruff: noqa: E501
import pytest

from brain.schema import Rule, SopNode, ValueRef
from executor.rules import (
    Cand,
    MissingInput,
    apply_transform,
    decide,
    evidence,
    header_value,
    question_options,
    resolve_slot,
    rule_result,
    source_header,
)
from sensor.schema import SourceRecord

JAN = SourceRecord(id="L003", row=4, fields={"LeadID": "L003", "Name": "Jan Weber", "Company": "Brightwave GmbH",
                                              "Role": "Head of Partnerships"})
KESTREL = Cand("p-kestrel", {"name": "Jan Weber", "company": "Kestrel Analytics", "headline": "Data Engineer"})
BRIGHT = Cand("p-bright", {"name": "Jan Weber", "company": "Brightwave GmbH", "headline": "Head of Partnerships"})
JANA = Cand("p-jana", {"name": "Jana Weber", "company": "Orbit Labs"})
COMPANY_RULE = Rule(id="r1", field="company", op="equals", value_from="lead.company", added_by="user")


def node(**kw) -> SopNode:
    return SopNode(id="d", goal="pick", type="DECIDE", **kw)


def test_header_lookup_is_by_name_not_position():
    rec = SourceRecord(id="x", row=2, fields={"status": "", "COMPANY": "Acme", "name": "A B"})
    assert header_value(rec, "Company") == "Acme"
    assert header_value(rec, "Name") == "A B"
    assert header_value(rec, "Missing") == ""


def test_slot_binding_and_transforms():
    assert source_header("Leads!header=Name") == "Name"
    slot = ValueRef(kind="binding", source="Leads!header=Name", transform="first_name")
    assert resolve_slot(slot, JAN, {}) == "Jan"
    assert apply_transform("Jan Weber", "lower") == "jan weber"
    assert resolve_slot(ValueRef(kind="generated"), JAN, {"L003": "Hi Jan"}) == "Hi Jan"
    assert resolve_slot(ValueRef(kind="constant", source="Sent"), JAN, {}) == "Sent"


def test_missing_values_raise():
    rec = SourceRecord(id="L008", row=9, fields={"Name": "Daniel", "Company": ""})
    with pytest.raises(MissingInput):
        resolve_slot(ValueRef(kind="binding", source="Leads!header=Company"), rec, {})
    with pytest.raises(MissingInput):
        resolve_slot(ValueRef(kind="generated"), rec, {})


def test_rule_equals_and_contains():
    assert rule_result(COMPANY_RULE, BRIGHT, JAN) is True
    assert rule_result(COMPANY_RULE, KESTREL, JAN) is False
    contains = Rule(id="r2", field="company", op="contains", value_from="lead.company", added_by="sop_writer")
    assert rule_result(contains, Cand("x", {"company": "Brightwave GmbH & Co"}), JAN) is True


def test_rule_not_evaluable_without_sheet_value():
    rec = SourceRecord(id="L008", row=9, fields={"Name": "Jan Weber", "Company": ""})
    assert rule_result(COMPANY_RULE, BRIGHT, rec) is None


def test_single_name_match_goes_on_without_a_rule():
    d = decide([KESTREL, JANA], node(), JAN)  # Jana is not Jan
    assert d.chosen is KESTREL and d.reason is None and not d.by_learned


def test_two_namesakes_without_rule_are_ambiguous():
    d = decide([KESTREL, BRIGHT, JANA], node(), JAN)
    assert d.chosen is None and d.reason == "several_matches"
    assert [c.id for c in d.remaining] == ["p-kestrel", "p-bright"]


def test_learned_rule_decides_and_is_flagged():
    d = decide([KESTREL, BRIGHT], node(learned_rules=[COMPANY_RULE]), JAN)
    assert d.chosen is BRIGHT and d.by_learned and d.used_rules == [COMPANY_RULE]


def test_sop_writer_rule_decides_but_is_not_learned():
    r = Rule(id="r", field="company", op="equals", value_from="lead.company", added_by="sop_writer")
    d = decide([KESTREL, BRIGHT], node(rules=[r]), JAN)
    assert d.chosen is BRIGHT and not d.by_learned


def test_no_match_when_nobody_has_the_name():
    d = decide([JANA], node(), JAN)
    assert d.chosen is None and d.reason == "no_match" and d.pool == []


def test_rule_that_cannot_be_evaluated_does_not_pick():
    rec = SourceRecord(id="L008", row=9, fields={"Name": "Jan Weber", "Company": ""})
    d = decide([KESTREL, BRIGHT], node(learned_rules=[COMPANY_RULE]), rec)
    assert d.chosen is None and d.reason == "several_matches"


def test_evidence_ticks_for_the_question_card():
    assert evidence(BRIGHT, JAN) == (["company matches", "headline matches"], [])
    matched, missed = evidence(KESTREL, JAN)
    assert matched == [] and missed == ["company differs", "headline differs"]
    no_company = SourceRecord(id="L008", row=9, fields={"Name": "Jan Weber", "Company": ""})
    assert "no company in the sheet" in evidence(KESTREL, no_company)[1]


def test_question_options_suggest_only_a_clear_winner():
    d = decide([KESTREL, BRIGHT], node(), JAN)
    options, suggested = question_options(d, JAN)
    assert [o["id"] for o in options] == ["p-kestrel", "p-bright"]
    assert suggested == "p-bright"
    assert options[1]["matched"] == ["company matches", "headline matches"]
