"""Tests for deterministic routine mining (brain/mining.py)."""

import pytest

import ai.llm as llm
from brain.mining import (
    Pattern,
    Session,
    event_token,
    extract_params,
    match_prefix,
    prefixspan,
    rank,
    sessionize,
    to_candidate,
)
from brain.schema import Candidate, Sop, SopNode, Subgoal
from brain.tests.helpers import load, names
from sensor.schema import AppRef, Observation, Target

EXCEL = AppRef(bundle_id="com.microsoft.Excel", name="Microsoft Excel", app_class="spreadsheet")
BROWSER = AppRef(bundle_id="com.google.Chrome", name="Google Chrome", app_class="browser")
OTHER = AppRef(bundle_id="com.apple.finder", name="Finder", app_class="other")


def _obs(
    oid: str,
    ts: int,
    kind: str,
    app: AppRef = BROWSER,
    *,
    actor: str = "human",
    role: str = "button",
    label: str | None = None,
    hints: dict | None = None,
    text: str | None = None,
    clip_hash: str | None = None,
    record_ref: dict | None = None,
    key: str | None = None,
    outcome: dict | None = None,
) -> Observation:
    target = Target(role=role, label=label, hints=hints, via="dom") if role else None
    return Observation(
        id=oid,
        ts=ts,
        session_id="s-test",
        actor=actor,  # type: ignore[arg-type]
        kind=kind,  # type: ignore[arg-type]
        app=app,
        context_id="ctx-1",
        target=target,
        text=text,
        clip_hash=clip_hash,
        record_ref=record_ref,
        key=key,
        outcome=outcome,
    )


@pytest.fixture(autouse=True)
def no_llm_calls(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("mining must perform 0 LLM calls")

    monkeypatch.setattr(llm, "ask", fail)
    monkeypatch.setattr(llm, "ask_json", fail)


def test_prefixspan_textbook_sequences_and_supports():
    sequences = [
        ["a", "b", "c", "d"],
        ["a", "x", "b", "c", "d"],
        ["a", "b", "c", "y"],
        ["b", "c", "e"],
    ]
    patterns = prefixspan(sequences, min_support=2, min_len=3)
    by_tokens = {tuple(p.tokens): p for p in patterns}

    assert ("a", "b", "c") in by_tokens
    assert by_tokens[("a", "b", "c")].support == 3
    assert by_tokens[("a", "b", "c")].session_indices == [0, 1, 2]
    assert by_tokens[("a", "b", "c")].positions == {
        0: [0, 1, 2],
        1: [0, 2, 3],
        2: [0, 1, 2],
    }

    assert ("a", "b", "c", "d") in by_tokens
    assert by_tokens[("a", "b", "c", "d")].support == 2
    assert by_tokens[("a", "b", "c", "d")].session_indices == [0, 1]

    # Non-closed subsequences with identical support to [a, b, c, d] are pruned.
    assert ("a", "b", "d") not in by_tokens
    assert ("a", "c", "d") not in by_tokens


def test_prefixspan_respects_max_gap():
    sequences = [
        ["a", "b", "c"],
        ["a", "x", "x", "b", "c"],
    ]
    assert prefixspan(sequences, min_support=2, min_len=3, max_gap=0) == []
    patterns = prefixspan(sequences, min_support=2, min_len=3, max_gap=2)
    assert len(patterns) == 1
    assert patterns[0].tokens == ["a", "b", "c"]
    assert patterns[0].support == 2


def test_sessionize_cuts_at_idle_gaps_and_after_outcomes():
    obs = [
        # Round 1: spreadsheet -> browser -> outcome
        _obs(
            "o1",
            1_000,
            "click",
            EXCEL,
            role="cell",
            label="Anna Roth",
            record_ref={"record_id": "L1", "field": "Name"},
        ),
        _obs(
            "o2",
            2_000,
            "copy",
            EXCEL,
            role="cell",
            label="Anna Roth",
            clip_hash="c1",
            record_ref={"record_id": "L1", "field": "Name"},
        ),
        _obs("o3", 2_500, "focus", BROWSER, role=""),  # noise dropped
        _obs(
            "o4", 3_000, "click", BROWSER, actor="agent", role="button", label="Ignored"
        ),  # agent dropped
        _obs("o5", 4_000, "paste", BROWSER, role="textfield", label="Search", clip_hash="c1"),
        _obs("o6", 5_000, "outcome", BROWSER, role="", outcome={"state": "verified"}),
        # Switch back to start app (spreadsheet) after completed outcome -> CUT!
        _obs(
            "o7",
            6_000,
            "click",
            EXCEL,
            role="cell",
            label="David Brandt",
            record_ref={"record_id": "L2", "field": "Name"},
        ),
        _obs(
            "o8",
            7_000,
            "copy",
            EXCEL,
            role="cell",
            label="David Brandt",
            clip_hash="c2",
            record_ref={"record_id": "L2", "field": "Name"},
        ),
        # Switch to another app: no cut since the allowlist was removed (2026-12-12)
        _obs("o9", 8_000, "click", OTHER, role="button", label="Finder"),
        # Idle gap >= 30000ms -> CUT!
        _obs("o10", 40_000, "click", BROWSER, role="button", label="Later"),
    ]
    sessions = sessionize(obs, gap_ms=30_000)
    assert len(sessions) == 3

    assert [o.id for o in sessions[0].observations] == ["o1", "o2", "o5", "o6"]
    assert sessions[0].start_ts == 1_000
    assert sessions[0].end_ts == 5_000
    assert sessions[0].duration == 4_000
    assert len(sessions[0].tokens) == 4

    assert [o.id for o in sessions[1].observations] == ["o7", "o8", "o9"]
    assert [o.id for o in sessions[2].observations] == ["o10"]


def test_event_token_uses_testid_and_masks_values():
    o1 = _obs(
        "1",
        100,
        "click",
        BROWSER,
        role="link",
        label="Anna Roth · Kessel GmbH",
        hints={"testid": "result-link", "x": 120, "y": 340},
    )
    o2 = _obs(
        "2",
        200,
        "click",
        BROWSER,
        role="link",
        label="David Brandt · Solano",
        hints={"testid": "result-link", "x": 500, "y": 600},
    )
    t1, t2 = event_token(o1), event_token(o2)
    assert t1 == "browser|click|link:result-<item>"  # per-item testid suffix masked
    assert t1 == t2
    assert "120" not in t1 and "Anna" not in t1

    c1 = _obs(
        "3",
        300,
        "copy",
        EXCEL,
        role="cell",
        label="Anna Roth",
        record_ref={"record_id": "L1", "field": "Name", "row": 2},
    )
    assert event_token(c1) == "spreadsheet|copy|cell:<Name>"


def test_extract_params_varying_name_and_constant_button():
    s1 = [
        _obs(
            "1a",
            1000,
            "copy",
            EXCEL,
            role="cell",
            label="Anna Roth",
            clip_hash="c1",
            record_ref={"source_id": "excel:leads.xlsx!Leads", "record_id": "L1", "field": "Name"},
        ),
        _obs(
            "1b",
            2000,
            "paste",
            BROWSER,
            role="textfield",
            label="Search people",
            clip_hash="c1",
        ),
        _obs(
            "1c",
            3000,
            "click",
            BROWSER,
            role="button",
            label="Message",
            hints={"testid": "message-button"},
        ),
    ]
    s2 = [
        _obs(
            "2a",
            40_000,
            "copy",
            EXCEL,
            role="cell",
            label="David Brandt",
            clip_hash="c2",
            record_ref={"source_id": "excel:leads.xlsx!Leads", "record_id": "L2", "field": "Name"},
        ),
        _obs(
            "2b",
            41_000,
            "paste",
            BROWSER,
            role="textfield",
            label="Search people",
            clip_hash="c2",
        ),
        _obs(
            "2c",
            42_000,
            "click",
            BROWSER,
            role="button",
            label="Message",
            hints={"testid": "message-button"},
        ),
    ]
    sessions = sessionize(s1 + s2, gap_ms=30_000)
    patterns = prefixspan([s.tokens for s in sessions], min_support=2, min_len=3)
    assert len(patterns) == 1

    params = extract_params(patterns[0], sessions)
    assert [p.name for p in params] == ["Name"]
    assert params[0].field == "Name"
    assert params[0].source == "Leads!header=Name"
    assert params[0].values == ["Anna Roth", "David Brandt"]
    # Fixed button label "Message" stayed constant and did not become a parameter.
    assert all("Message" not in p.values for p in params)


def test_rank_orders_by_frequency_times_duration_and_drops_subsets():
    def make_session(idx: int, toks: list[str], dur_ms: int) -> Session:
        obs = [_obs(f"s{idx}-{j}", j * 100, "click", BROWSER, label=t) for j, t in enumerate(toks)]
        return Session(
            id=f"s-{idx}",
            observations=obs,
            tokens=toks,
            start_ts=0,
            end_ts=dur_ms,
            duration_ms=dur_ms,
        )

    sessions = [
        make_session(0, ["t1", "t2", "t3", "t4"], 30_000),  # 30s
        make_session(1, ["t1", "t2", "t3", "t4"], 30_000),  # 30s -> support 2 * 30s = 60
        make_session(2, ["x1", "x2", "x3"], 5_000),  # 5s
        make_session(3, ["x1", "x2", "x3"], 5_000),  # 5s
        make_session(4, ["x1", "x2", "x3"], 5_000),  # 5s -> support 3 * 5s = 15
    ]
    p_long = Pattern(
        tokens=["t1", "t2", "t3", "t4"],
        support=2,
        session_indices=[0, 1],
        positions={0: [0, 1, 2, 3], 1: [0, 1, 2, 3]},
    )
    p_sub = Pattern(
        tokens=["t1", "t2", "t3"],
        support=2,
        session_indices=[0, 1],
        positions={0: [0, 1, 2], 1: [0, 1, 2]},
    )
    p_short_fast = Pattern(
        tokens=["x1", "x2", "x3"],
        support=3,
        session_indices=[2, 3, 4],
        positions={2: [0, 1, 2], 3: [0, 1, 2], 4: [0, 1, 2]},
    )

    ranked = rank([p_sub, p_short_fast, p_long], sessions)
    assert [rc.tokens for rc in ranked] == [
        ["t1", "t2", "t3", "t4"],
        ["x1", "x2", "x3"],
    ]
    assert ranked[0].score == pytest.approx(60.0)
    assert ranked[1].score == pytest.approx(15.0)


def test_match_prefix_after_2_and_3_steps_and_none_on_tie():
    r1 = ["a", "b", "c", "d"]
    r2 = ["a", "b", "e", "f"]
    r3 = ["x", "y", "z", "w"]

    # Unique match after 2 steps
    m2 = match_prefix(["noise", "x", "y"], [r1, r3])
    assert m2 is not None
    assert m2.matched_len == 2
    assert m2.tokens == r3

    # Unique match after 3 steps
    m3 = match_prefix(["x", "y", "z"], [r1, r3])
    assert m3 is not None
    assert m3.matched_len == 3
    assert m3.tokens == r3

    # Tie after 2 steps -> None
    assert match_prefix(["a", "b"], [r1, r2]) is None

    # Disambiguated after 3rd step -> matches r1
    m_tie_broken = match_prefix(["a", "b", "c"], [r1, r2])
    assert m_tie_broken is not None
    assert m_tie_broken.matched_len == 3
    assert m_tie_broken.tokens == r1

    # Works with Sop objects too
    sop = Sop(
        id="sop-1",
        version=1,
        name="Test",
        when_to_use="test",
        not_for="",
        trigger_apps=["browser"],
        trigger_prefix=["p", "q", "r"],
        required_columns=[],
        params=[],
        subgoals=[Subgoal(name="S1", nodes=[SopNode(id="n1", goal="Click", type="EXECUTE")])],
        message_template="",
    )
    m_sop = match_prefix(["p", "q"], [sop])
    assert m_sop is not None and m_sop.id == "sop-1"


def test_password_observations_never_reach_tokens_or_params():
    obs = [
        _obs("p1", 1000, "click", BROWSER, role="textfield", label="Username", text="alice"),
        _obs(
            "p2",
            2000,
            "text_commit",
            BROWSER,
            role="textfield",
            label="Password",
            hints={"type": "password", "testid": "login-password"},
            text="s3cr3t!",
        ),
        _obs(
            "p3",
            3000,
            "text_commit",
            BROWSER,
            role="password",
            label="Account secret",
            text="[REDACTED]",
        ),
        _obs("p4", 4000, "click", BROWSER, role="button", label="Sign in"),
        # Second session with different password
        _obs("p5", 50_000, "click", BROWSER, role="textfield", label="Username", text="bob"),
        _obs(
            "p6",
            51_000,
            "text_commit",
            BROWSER,
            role="textfield",
            label="Password",
            hints={"type": "password", "testid": "login-password"},
            text="hunter2",
        ),
        _obs(
            "p7",
            52_000,
            "text_commit",
            BROWSER,
            role="textfield",
            label="Enter passcode",
            text="999999",
        ),
        _obs("p8", 53_000, "click", BROWSER, role="button", label="Sign in"),
    ]
    assert event_token(obs[1]) == ""
    assert event_token(obs[2]) == ""
    assert event_token(obs[6]) == ""

    sessions = sessionize(obs, gap_ms=30_000)
    assert len(sessions) == 2
    for s in sessions:
        assert all("password" not in t.lower() and "secret" not in t.lower() for t in s.tokens)
        assert all("s3cr3t" not in t and "hunter2" not in t and "999999" not in t for t in s.tokens)
        assert len(s.observations) == 2  # only username + sign in

    patterns = prefixspan([s.tokens for s in sessions], min_support=2, min_len=2)
    assert len(patterns) == 1
    params = extract_params(patterns[0], sessions)
    joined_vals = " ".join(v for p in params for v in p.values)
    assert "s3cr3t" not in joined_vals
    assert "hunter2" not in joined_vals
    assert "999999" not in joined_vals


def test_two_leads_fixture_mines_routine_and_converts_to_candidate():
    obs, snap = load("two-leads")
    sessions = sessionize(obs)
    patterns = prefixspan([s.tokens for s in sessions], min_support=2, min_len=3)
    ranked = rank(patterns, sessions)
    assert len(ranked) >= 1

    top = ranked[0]
    assert top.support == 2
    assert any(p.name == "Name" for p in top.params)
    cand = to_candidate(top, snap, sessions=sessions)
    assert isinstance(cand, Candidate)
    assert cand.repetitions == 2
    assert cand.remaining_entities == [f"L{i:02d}" for i in range(3, 11)]
    # No raw lead names leaked into tokens.
    tokens_blob = "\n".join(cand.signature)
    assert not any(n in tokens_blob for n in names(snap))


def test_result_testids_with_profile_ids_and_blur_commits_tokenize_alike():
    a = _obs("a", 100, "click", BROWSER, role="link", hints={"testid": "result-p-anna-keller"})
    b = _obs("b", 100, "click", BROWSER, role="link", hints={"testid": "result-p-marco-rossi"})
    assert event_token(a) == event_token(b) == "browser|click|link:result-<item>"
    # the message field's blur commit stamped right after the Send click goes before it
    send = _obs("s", 1_000, "click", BROWSER, role="button", hints={"testid": "send-button"})
    commit = _obs(
        "c",
        1_040,
        "text_commit",
        BROWSER,
        role="textfield",
        text="Hi",
        hints={"testid": "message-input"},
    )
    toks = sessionize([send, commit])[0].tokens
    assert toks == [
        "browser|text_commit|textfield:message-input",
        "browser|click|button:send-button",
    ]
