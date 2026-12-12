"""T0030: code's checks on the predicted steps. No model call."""

from brain.forecast import ACTIONS, RawForecast, RawStep, build_prompt, check, load, offer
from evals.forecast import baseline

PAST, OPEN = load("past_cases"), load("open_cases")
CASE = OPEN[0]  # Clara wants a call; past cases H01-H03


def raw(*actions, similar=("H01", "H02", "H03"), draft="Hi Clara, does Tuesday suit you?",
        slot="", opening="Clara would like a call."):
    return RawForecast(situation="wants a call", opening=opening, similar_cases=list(similar),
                       steps=[RawStep(action=a, detail="x") for a in actions], draft=draft,
                       slot=slot)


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
    case = next(c for c in PAST if c.channel == "team_chat")  # a referral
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


def test_the_offer_names_only_what_is_really_left():
    assert offer(["check_calendar", "create_invite", "reply_linkedin"]) == "Shall I set it up?"
    assert offer(["open_cv", "open_role"]) == "Shall I open the CV first?"
    assert offer(["check_calendar", "reply_email"]) == "Shall I suggest some times?"
    assert offer(["reply_email", "update_tracker"]) == "Shall I answer?"
    assert offer(["reply_email", "update_tracker"], nudge=True) == "Shall I write a short nudge?"
    assert offer(["reply_email", "check_calendar"]) == "Shall I answer?"
    assert offer([]) == ""


def test_an_opening_with_a_foreign_address_is_dropped():
    good = check(raw("check_calendar"), CASE, [], PAST)
    bad = check(raw("check_calendar", opening="Write to x@mail.example"), CASE, [], PAST)
    assert good.opening == "Clara would like a call." and bad.opening == ""


def test_what_the_recruiter_did_today_wins_over_old_cases():
    own = PAST[0].model_copy(update={"id": "L01", "applicant": "Mia Lund",
                                     "steps": ["open_role", "set_reminder"]})
    fc = check(raw("open_role", "set_reminder", similar=("H01", "L01")),
               CASE, [], [*PAST, own])
    assert actions(fc) == ["open_role", "set_reminder"] and fc.like == "Mia Lund"
    assert "did today" in build_prompt(CASE, [], [*PAST, own])
    assert "did today" not in build_prompt(CASE, [], PAST)


def test_a_slot_someone_else_has_is_neither_offered_nor_booked():
    case = next(c for c in OPEN if c.id == "A02")
    taken = case.model_copy(update={"busy": ["Tue 15 Dec 10:00"]})
    prompt = build_prompt(taken, [], PAST)
    assert "Free calendar slots: Wed 16 Dec 14:00, Thu 17 Dec 16:30\n" in prompt
    assert "booked by someone else" not in build_prompt(case, [], PAST)  # cached answers stay valid
    plan = raw("check_calendar", "create_invite", slot="Tue 15 Dec 10:00",
               similar=("H04", "H05", "H06"))
    assert actions(check(plan, case, [], PAST)) == ["check_calendar", "create_invite"]
    fc = check(plan, taken, [], PAST)
    assert actions(fc) == ["check_calendar"] and not fc.slot


def test_when_the_picked_slot_is_gone_the_answer_still_goes_out():
    case = next(c for c in OPEN if c.id == "A02").model_copy(update={"busy": ["Tue 15 Dec 10:00"]})
    plan = raw("check_calendar", "reply_linkedin", similar=("H04", "H05", "H06"),
               draft="Hallo Jonas, Dienstag ist leider weg. Passt Mi 14:00?")
    fc = check(plan, case, [], PAST)
    assert actions(fc) == ["check_calendar", "reply_linkedin"] and fc.draft
    by_mail = raw("check_calendar", "reply_linkedin", similar=("H35", "H36"))
    assert actions(check(by_mail, case, [], PAST)) == ["check_calendar", "reply_linkedin"]
    free = case.model_copy(update={"busy": []})
    assert actions(check(plan, free, [], PAST)) == ["check_calendar"]
