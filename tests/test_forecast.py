"""T0030: code's checks on the predicted steps. No model call."""

from brain.forecast import ACTIONS, RawForecast, RawStep, build_prompt, check, load
from evals.forecast import baseline

PAST, OPEN = load("past_cases"), load("open_cases")
CASE = OPEN[0]  # Clara wants a call; past cases H01-H03


def raw(*actions, similar=("H01", "H02", "H03"), draft="Hi Clara, does Tuesday suit you?",
        note="", slot=""):
    return RawForecast(situation="wants a call", similar_cases=list(similar),
                       steps=[RawStep(action=a, detail="x") for a in actions], draft=draft,
                       manager_note=note, slot=slot)


def actions(fc):
    return [s.action for s in fc.steps]


def test_data_uses_known_actions_and_past_cases_hold_no_open_applicant():
    assert all(a in ACTIONS for c in PAST + OPEN for a in c.steps)
    assert len({c.applicant for c in PAST}) == len(PAST)
    assert not {c.applicant for c in PAST} & {c.applicant for c in OPEN}


def test_prompt_never_contains_the_answer():
    case = CASE.model_copy(update={"steps": ["SECRET-ANSWER"]})
    assert "SECRET-ANSWER" not in build_prompt(case, [], PAST)


def test_steps_carry_support_and_visible_steps_need_ok():
    fc = check(raw("check_calendar", "reply_linkedin", "update_tracker"), CASE, [], PAST)
    assert [(s.seen, s.of, s.needs_ok) for s in fc.steps] == [
        (3, 3, False), (3, 3, True), (3, 3, False)]
    assert fc.draft


def test_forecast_is_cut_at_the_first_step_past_cases_do_not_back():
    fc = check(raw("check_calendar", "create_invite", "update_tracker"), CASE, [], PAST)
    assert actions(fc) == ["check_calendar"]
    assert fc.cut == ["create_invite", "update_tracker"]


def test_invented_actions_and_invented_cases_show_nothing():
    assert not check(raw("reject_applicant"), CASE, [], PAST).steps
    assert not check(raw("check_calendar", similar=("H99",)), CASE, [], PAST).steps


def test_an_extra_step_by_the_user_does_not_end_the_forecast():
    fc = check(raw("check_calendar", "reply_linkedin"), CASE, ["view_profile"], PAST)
    assert actions(fc) == ["check_calendar", "reply_linkedin"]


def test_draft_with_a_foreign_address_is_withheld():
    bad = raw("check_calendar", "reply_linkedin", draft="Hi Clara, write to x@mail.example")
    fc = check(bad, CASE, [], PAST)
    assert not fc.draft and "e-mail" in fc.draft_problem


def test_baseline_continues_like_the_channel():
    case = next(c for c in OPEN if c.channel == "team_chat")
    assert baseline(case, [], PAST) == case.steps


def test_an_unread_cv_is_neither_sent_nor_guessed():
    case = next(c for c in OPEN if c.id == "A13")
    assert "bootcamp" not in build_prompt(case, [], PAST)
    assert "bootcamp" in build_prompt(case, ["open_cv"], PAST)
    plan = raw(*(next(c for c in PAST if c.id == "H16").steps), similar=("H16", "H17", "H18"))
    fc = check(plan, case, [], PAST)
    assert actions(fc) == ["open_cv", "open_role"] and "CV" in fc.more and not fc.draft


def test_slot_must_be_a_free_one():
    case = next(c for c in OPEN if c.id == "A02")
    plan = {"similar": ("H04", "H05", "H06")}
    steps = ("check_calendar", "create_invite")
    assert check(raw(*steps, slot="Tue 15 Dec 10:00", **plan), case, [], PAST).slot
    assert not check(raw(*steps, slot="Sun 20 Dec 23:00", **plan), case, [], PAST).slot


def test_a_long_cv_reaches_the_model_whole_and_bookkeeping_does_not():
    cv = "word " * 200 + "LAST-LINE"
    case = CASE.model_copy(update={"cv": cv, "turn": 7})
    prompt = build_prompt(case, ["open_cv"], PAST)
    assert "LAST-LINE" in prompt and "cv_read" not in prompt and '"turn"' not in prompt
