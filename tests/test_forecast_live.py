"""T0030: the live forecast follows the human and never shows itself to others without an OK."""

import asyncio

from brain.cv_check import Finding
from brain.forecast import RawForecast, RawStep, check, load
from brain.forecast_live import ORIGIN, AlreadyDone, LiveForecast, habit, read_step
from sensor.schema import AppRef, Observation, Target

PAST = load("past_cases")
OPEN = {c.id: c for c in load("open_cases")}
LIKE = {"A14": ["H43", "H44", "H45"], "A15": ["H46", "H47", "H48"],
        "A01": ["H01", "H02", "H03"], "A04": ["H10", "H11", "H12"], "A13": ["H30", "H31"]}


def obs(path, testid=None, actor="human"):
    return Observation(
        id="o", ts=1, session_id="s", actor=actor, kind="click" if testid else "navigate",
        app=AppRef(bundle_id="com.google.Chrome", name="Chrome", app_class="browser"),
        context_id="t", url=ORIGIN + path,
        target=Target(role="button", hints={"testid": testid}, via="dom") if testid else None)


class World:
    """A perfect model, a recording driver and a pet that keeps the last state."""

    def __init__(self, fail_on=None):
        self.run, self.inbox = "r1", {c.id: c for c in OPEN.values()}
        self.calls, self.acted, self.states, self.fail_on = [], [], [], fail_on
        self.checked, self.allowed, self.pending = [], [], []
        self.live = LiveForecast(self.send, predict=self.predict, driver=self, log=lambda _m: None,
                                 fetch=self.site, check_cv=self.check_cv, preview_s=0.05,
                                 allow_excel=self.allow, excel_wait_s=0,
                                 excel_idle_s=0)

    def site(self):
        return {"run": self.run, "cases": [c.model_dump() for c in self.inbox.values()],
                "excel": {"auto": False, "pending": self.pending}}

    def allow(self, body):
        self.allowed.append(body)
        self.pending = []

    async def send(self, msg):
        self.states.append(msg)

    def predict(self, case, did, past=PAST):
        self.calls.append((case.id, tuple(did)))
        self.past = past
        rest = [a for a in self.inbox[case.id].steps if a not in did]
        like = LIKE.get(case.id) or (["H32", "H33", "H34"] if case.thread else [])
        raw = RawForecast(situation="x", opening="News.", similar_cases=like, slot="",
                          steps=[RawStep(action=a, detail="detail") for a in rest],
                          draft=f"Hi {case.applicant.split()[0]}, hello.")
        return check(raw, case, did, PAST)

    def check_cv(self, case):
        self.checked.append(case.id)
        return [Finding(need="Python", status="missing", evidence="")]

    async def do(self, action, case, text, at):
        if action == self.fail_on:
            raise RuntimeError("no button")
        self.acted.append((action, text))

    async def human(self, *events):
        for e in events:
            self.live.observe(e)
            await self.until(lambda: not self.live.tasks)

    async def until(self, cond):
        for _ in range(300):
            if cond():
                return
            await asyncio.sleep(0.01)
        raise AssertionError(f"timeout, last state {self.states[-1:]}")

    @property
    def last(self):
        return self.states[-1] if self.states else {}

    def steps(self):
        return [s["action"] for s in self.last["steps"]]


def test_observations_become_steps():
    assert read_step(obs("/messages")) == ("inbox", "linkedin_chat")
    assert read_step(obs("/mail/A13")) == ("open", "A13")
    assert read_step(obs("/mail/A13/cv")) == ("did", "open_cv")
    assert read_step(obs("/messages/A01", "reply-send")) == ("did", "reply_linkedin")
    assert read_step(obs("/messages/A01", "reply-input")) is None
    other = obs("/calendar").model_copy(update={"url": "http://127.0.0.1:8790/calendar"})
    assert read_step(other) is None


def test_the_forecast_moves_on_without_asking_the_model_again():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        assert w.steps() == ["check_calendar", "reply_linkedin", "update_tracker"]
        await w.human(obs("/calendar"))
        assert w.steps() == ["reply_linkedin", "update_tracker"]
        assert w.calls == [("A01", ())]
    asyncio.run(go())


def test_a_step_card_shows_how_the_recruiter_last_did_that_step():
    async def go():
        w = World()
        w.live.shoot = lambda bundle: f"shot of {bundle}"
        await w.human(obs("/messages/A01"))
        assert "frames" not in w.last  # nothing seen yet: the pet draws a stand-in
        await w.human(obs("/calendar"))  # by hand: this is how that step looks
        assert w.live.shots == {"check_calendar": "shot of com.google.Chrome"}
        await w.human(obs("/messages/A02"))
        assert w.steps()[0] == "check_calendar" and len(w.steps()) > 1
        assert w.last["frames"] == ["shot of com.google.Chrome", *[""] * (len(w.steps()) - 1)]
    asyncio.run(go())


def test_the_cv_changes_the_forecast():
    async def go():
        w = World()
        await w.human(obs("/mail/A13"))
        assert w.steps() == ["open_cv", "open_role"] and "CV" in w.last["more"]
        await w.human(obs("/mail/A13/cv"))
        assert w.steps() == ["open_role", "add_to_tracker"]
    asyncio.run(go())


def test_another_way_is_forecast_again():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/people/A01"))
        assert w.calls[-1] == ("A01", ("view_profile",))
    asyncio.run(go())


def test_a_visible_step_waits_for_exactly_this_ok():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        await w.live.finish()
        await w.until(lambda: w.last["status"] == "ask")
        assert [a for a, _ in w.acted] == ["check_calendar"]
        await w.live.ok({"askId": "wrong"})
        await asyncio.sleep(0.05)
        assert [a for a, _ in w.acted] == ["check_calendar"]
        assert w.last["ask"]["text"] == "Hi Clara, hello."
        await w.live.ok({"askId": w.last["ask"]["id"], "text": "something else"})
        await w.until(lambda: w.last["status"] == "finished")
        assert w.acted == [("check_calendar", "detail"), ("reply_linkedin", "Hi Clara, hello."),
                           ("update_tracker", "detail")]
    asyncio.run(go())


def test_stop_while_waiting_sends_nothing():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/calendar"))
        await w.live.finish()
        await w.until(lambda: w.last["status"] == "ask")
        await w.live.stop()
        assert not w.acted and w.last["status"] == "ready"
    asyncio.run(go())


def test_the_human_may_do_the_asked_step_and_the_pet_goes_on():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/calendar"))
        await w.live.finish()
        await w.until(lambda: w.last["status"] == "ask")
        await w.human(obs("/messages/A01", "reply-send"))
        await w.until(lambda: w.last["status"] == "finished")
        assert [a for a, _ in w.acted] == ["update_tracker"]
    asyncio.run(go())


def test_a_failed_step_stops_and_says_so():
    async def go():
        w = World(fail_on="open_role")
        await w.human(obs("/messages/A04"))
        await w.live.finish()
        await w.until(lambda: not w.live.running)
        assert not w.acted and "did not work" in w.last["note"]
    asyncio.run(go())


def test_a_step_already_sent_is_skipped_not_called_failed():
    async def go():
        w = World()
        real = w.do

        async def do(action, case, text, at):
            if action == "reply_linkedin":
                raise AlreadyDone("reply_linkedin was already sent to A01")
            await real(action, case, text, at)

        w.live.driver.do = do
        await w.human(obs("/messages/A01"))
        await w.live.finish()
        await w.until(lambda: w.last.get("ask"))
        await w.live.ok({"askId": w.last["ask"]["id"]})
        await w.until(lambda: not w.live.running)
        assert [a for a, _ in w.acted] == ["check_calendar", "update_tracker"]  # goes on, no resend
        assert any("already sent" in s.get("note", "") for s in w.states)
        assert not any("did not work" in s.get("note", "") for s in w.states)
    asyncio.run(go())


def test_coming_back_to_a_case_does_not_start_it_again():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/calendar"),
                      obs("/messages/A01", "reply-send"), obs("/messages/A04"),
                      obs("/messages/A01"))
        assert w.steps() == ["update_tracker"]
    asyncio.run(go())


def test_open_case_answers_are_not_on_the_site():
    from demo.hr import site
    assert all("steps" not in c for c in site.cases())
    assert not site.act("A01", "reply_linkedin", "  ")
    assert not site.act("A01", "reject", "x")


def test_an_answer_starts_a_new_turn_and_is_forecast_again():
    async def go():
        w = World()
        await w.human(obs("/mail/A06"), obs("/mail/A06/cv"), obs("/mail/A06", "reply-send"))
        w.inbox["A06"] = w.inbox["A06"].model_copy(update={
            "turn": 1, "message": "Thursday 16:30 works.", "thread": ["Lea: Thu 16:30?"],
            "steps": ["check_calendar", "create_invite", "reply_email", "update_tracker"]})
        await w.live.sync()
        await w.live.follow_answer()
        assert w.steps() == ["check_calendar", "create_invite", "reply_email", "update_tracker"]
        assert w.last["did"] == [] and w.live.case.cv_read
        await w.live.reset()
    asyncio.run(go())


def test_an_answer_withdraws_the_text_waiting_for_an_ok():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/calendar"))
        await w.live.finish()
        await w.until(lambda: w.last["status"] == "ask")
        old = w.last["ask"]["id"]
        w.inbox["A01"] = w.inbox["A01"].model_copy(update={"turn": 1, "message": "Wait"})
        await w.live.sync()
        await w.live.follow_answer()
        await w.live.ok({"askId": old})
        assert not w.acted and w.live.case.turn == 1
        await w.live.reset()
    asyncio.run(go())


def test_new_mail_is_read_ahead_and_a_site_reset_forgets_everything():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/calendar"))
        w.inbox["N01"] = OPEN["A13"].model_copy(update={"id": "N01"})
        await w.live.sync()
        await w.until(lambda: ("N01", ()) in w.calls)
        w.run = "r2"
        await w.live.sync()
        assert not w.live.history and w.live.case is None and w.last["type"] == "forecast:clear"
        await w.live.reset()
    asyncio.run(go())


def test_an_unknown_situation_is_not_called_finished():
    async def go():
        w = World()
        w.inbox["N01"] = OPEN["A01"].model_copy(
            update={"id": "N01", "message": "pizza", "thread": []})
        await w.human(obs("/messages/N01"))
        assert not w.steps() and "Do it once yourself" in w.last["note"]
        await w.live.reset()
    asyncio.run(go())


def test_the_cv_is_checked_once_and_only_after_the_recruiter_opened_it():
    async def go():
        w = World()
        await w.human(obs("/mail/A13"))
        assert not w.checked and w.last["checks"] == []
        await w.human(obs("/mail/A13/cv"))
        assert w.last["checks"] == [{"need": "Python", "status": "missing", "evidence": ""}]
        await w.human(obs("/mail/A06"))
        assert w.last["checks"] == []  # nothing of Simon on Robert's card
        await w.human(obs("/mail/A13"))
        assert w.last["checks"] and w.checked == ["A13"]
        await w.live.reset()
    asyncio.run(go())


def test_an_inbox_names_who_has_gone_quiet_and_a_nudge_needs_the_ok():
    async def go():
        w = World()
        await w.human(obs("/messages"))
        due = [m for m in w.states if m["type"] == "forecast:due"][-1]
        assert [(p["caseId"], p["days"]) for p in due["people"]] == [("A15", 8), ("A14", 6)]
        await w.live.follow_up({"caseId": "A16"})  # two days: too early
        await w.live.follow_up({"caseId": "A15"})
        await w.until(lambda: w.last.get("status") == "ask")
        assert not w.acted and w.last["ask"]["text"] == "Hi Malik, hello."
        w.inbox["A15"] = w.inbox["A15"].model_copy(update={"waiting_days": 0})
        await w.live.ok({"askId": w.last["ask"]["id"]})
        await w.until(lambda: w.last["status"] == "finished")
        assert [a for a, _ in w.acted] == ["reply_email", "update_tracker"]
        await w.human(obs("/mail"))
        assert [p["caseId"] for p in w.last["people"]] == ["A14"]
        await w.live.reset()
    asyncio.run(go())


def test_an_open_forecast_is_not_pushed_aside_and_two_days_are_too_early():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/messages"))
        assert w.last["type"] == "forecast:state" and w.last["caseId"] == "A01"
        await w.human(obs("/messages/A16"))
        assert not w.steps() and "2 days" in w.last["note"]
        assert "A16" not in [c for c, _ in w.calls]
        await w.live.reset()
    asyncio.run(go())


def finish(w, **more):
    return w.live.finish({"planId": w.last["planId"], **more})


def test_one_yes_covers_exactly_the_texts_on_the_card():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        assert [s["text"] for s in w.last["sends"]] == ["Hi Clara, hello."]
        await finish(w)
        await w.until(lambda: w.last["status"] == "finished")
        assert not any(s.get("ask") for s in w.states)  # no second question
        assert ("reply_linkedin", "Hi Clara, hello.") in w.acted
        shown = next(i for i, s in enumerate(w.states) if s.get("preview"))
        assert w.states[shown]["preview"]["text"] == "Hi Clara, hello."
    asyncio.run(go())


def test_a_plan_that_was_not_on_the_card_still_asks():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        await w.live.finish({"planId": "old", "scope": "conversation"})
        await w.until(lambda: w.last["status"] == "ask")
        assert not any(a == "reply_linkedin" for a, _ in w.acted)
        await w.live.stop({})
    asyncio.run(go())


def test_stop_during_the_preview_sends_nothing_and_ends_the_approval():
    async def go():
        w = World()
        w.live.preview_s = 5
        await w.human(obs("/messages/A01"))
        await finish(w, scope="conversation")
        await w.until(lambda: w.last.get("preview"))
        await w.live.stop({})
        assert [a for a, _ in w.acted] == ["check_calendar"]
        assert w.live.grant is None and w.last["scope"] == ""
    asyncio.run(go())


def answer(w, cid, turn, steps):
    w.inbox[cid] = w.inbox[cid].model_copy(update={
        "turn": turn, "message": "Yes!", "thread": ["Lea: Tue?"], "steps": steps})


def test_the_whole_chat_goes_on_by_itself_but_only_for_this_person_and_only_answers():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        await finish(w, scope="conversation")
        await w.until(lambda: w.last["status"] == "finished" and not w.live.running)
        answer(w, "A01", 1, ["check_calendar", "reply_linkedin"])
        before = len(w.acted)
        await w.live.sync()
        await w.live.follow_answer()
        await w.until(lambda: not w.live.running)
        assert [a for a, _ in w.acted[before:]] == ["check_calendar", "reply_linkedin"]
        g, case = w.live.grant, w.live.case
        assert not g.covers(case, "send_connection", "x")
        assert not g.covers(OPEN["A04"], "reply_linkedin", "x")
        assert not g.covers(case.model_copy(update={"turn": 9}), "reply_linkedin", "x")
        await w.human(obs("/messages/A04"))
        assert w.live.grant is None
        await w.live.reset()
    asyncio.run(go())


def test_one_round_approved_is_not_the_next_round_approved():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        await finish(w)
        await w.until(lambda: w.last["status"] == "finished" and not w.live.running)
        answer(w, "A01", 1, ["check_calendar", "reply_linkedin"])
        before = len(w.acted)
        await w.live.sync()
        await w.live.follow_answer()
        await asyncio.sleep(0.1)
        assert len(w.acted) == before and w.last["status"] == "ready"
        await w.live.reset()
    asyncio.run(go())


def test_marble_learns_a_case_the_recruiter_did_another_way():
    async def go():
        w = World()
        w.inbox["N01"] = OPEN["A01"].model_copy(
            update={"id": "N01", "applicant": "Mia Lund", "message": "A dog?", "thread": []})
        await w.human(obs("/messages/N01"), obs("/roles/R1"), obs("/calendar", "reminder-save"),
                      obs("/applicants", "tracker-save"), obs("/messages"))
        learned = list(w.live.learned.values())
        assert [(c.id, c.applicant, c.steps) for c in learned] == [
            ("L01", "Mia Lund", ["open_role", "set_reminder", "update_tracker"])]
        await w.human(obs("/messages/A03"))
        assert "L01" in [c.id for c in w.past]
        w.run = "r2"  # the site is reset
        await w.live.sync()
        assert not w.live.learned
        await w.live.reset()
    asyncio.run(go())


def test_opening_the_calendar_for_a_reminder_is_not_a_habit():
    assert habit(["check_calendar", "set_reminder"]) == ["set_reminder"]
    assert habit(["check_calendar", "create_invite"]) == ["check_calendar", "create_invite"]


def test_following_the_forecast_or_only_looking_teaches_nothing():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"), obs("/calendar"), obs("/messages/A01", "reply-send"),
                      obs("/messages/A04"), obs("/people/A04"), obs("/calendar"), obs("/messages"))
        assert not w.live.learned
        await w.live.reset()
    asyncio.run(go())


def add_new(w, *names):
    for n, name in enumerate(names, 1):
        w.inbox[f"E{n:02}"] = OPEN["A01"].model_copy(update={
            "id": f"E{n:02}", "applicant": name, "message": "", "thread": [], "new": True})


async def by_hand(w, case, testid="connect-button", action="send_connection"):
    """The recruiter looks someone up and contacts them."""
    page = f"/people/{case}" if action == "send_connection" else f"/messages/{case}"
    await w.human(obs(f"/people?q={case}"), obs(f"/people/{case}"), obs(page, testid),
                  obs(page))  # the page reloads
    w.inbox[case] = w.inbox[case].model_copy(update={"new": False, "contacted": action})
    w.pending = [{"case": case, "name": w.inbox[case].applicant, "to": "Contacted"}]
    await w.live.sync()


def contact_world(*names):
    w = World()
    w.live.write_first = lambda c, connect: (
        f"Hi {c.applicant.split()[0]}" + (f", {c.notes}" if connect and c.notes else ""))
    add_new(w, *names)
    return w


FOUR = ("Nina Vogel", "Omar Haddad", "Pia Lohse", "Quentin Maar")


def test_one_time_is_no_pattern_but_excel_is_asked_about_once():
    async def go():
        w = contact_world(*FOUR)
        await w.human(obs("/applicants"))
        assert not w.states  # new people alone are no reason to speak
        await by_hand(w, "E01")
        await w.until(lambda: w.last.get("status") == "ask")
        assert w.last["ask"]["text"] == "Nina Vogel: Contacted" and not w.allowed
        await w.live.sync()
        assert w.last["status"] == "ask"  # the next look does not take the question away
        await w.live.ok({"askId": w.last["ask"]["id"]})
        await w.until(lambda: w.last.get("status") == "finished")
        assert w.allowed == [{"cases": ["E01"]}] and w.last["opening"] == "Excel is up to date"
    asyncio.run(go())


def test_no_to_excel_is_not_asked_again():
    async def go():
        w = contact_world(*FOUR)
        await by_hand(w, "E01")
        await w.until(lambda: w.last.get("status") == "ask")
        await w.live.stop({})
        n = len(w.states)
        await w.live.sync()
        await asyncio.sleep(0.05)
        assert len(w.states) == n and not w.allowed
    asyncio.run(go())


def test_the_second_time_marble_offers_the_same_steps_for_the_people_left():
    async def go():
        w = contact_world(*FOUR)
        await by_hand(w, "E01")
        await w.until(lambda: w.last.get("status") == "ask")
        await by_hand(w, "E02")  # the Excel question was still open: the offer covers it
        assert w.last["type"] == "forecast:due" and not w.allowed and not w.acted
        assert w.last["pattern"] == {
            "count": 2, "again": False, "action": "send_connection",
            "steps": ["Search on LinkedIn", "Open the LinkedIn profile",
                      "Send a connection request"]}
        assert [p["caseId"] for p in w.last["people"]] == ["E03", "E04"]
        w.inbox["E03"] = w.inbox["E03"].model_copy(update={"notes": "met in Munich"})
        await w.live.contact({"caseIds": ["E03"]})  # only who was on the card
        await w.until(lambda: w.last.get("status") == "ask")
        (item,) = w.last["ask"]["items"]
        assert item["text"] == "Hi Pia, met in Munich" and "Connection request" in item["label"]
        assert not w.acted and not w.allowed  # the message from the notes is shown first
        await w.live.ok({"askId": w.last["ask"]["id"]})
        await w.until(lambda: w.last.get("status") == "finished")
        assert w.acted == [("send_connection", "Hi Pia, met in Munich")]
        assert w.allowed == [{"auto": True}]
    asyncio.run(go())


def test_not_now_is_quiet_until_it_is_done_by_hand_again():
    async def go():
        w = contact_world(*FOUR)
        await by_hand(w, "E01")
        await by_hand(w, "E02")
        await w.live.dismiss()
        n = sum(s["type"] == "forecast:due" for s in w.states)
        w.pending = []
        await w.live.sync()
        assert sum(s["type"] == "forecast:due" for s in w.states) == n
        await by_hand(w, "E03")
        assert w.last["type"] == "forecast:due" and w.last["pattern"]["count"] == 3
    asyncio.run(go())


def test_different_ways_are_no_pattern():
    async def go():
        w = contact_world(*FOUR)
        await by_hand(w, "E01")
        await by_hand(w, "E02", "reply-send", "reply_linkedin")
        assert not any(s["type"] == "forecast:due" for s in w.states)
    asyncio.run(go())


def test_messages_are_shown_word_for_word_before_the_ok():
    async def go():
        w = contact_world(*FOUR)
        await by_hand(w, "E01", "reply-send", "reply_linkedin")
        await by_hand(w, "E02", "reply-send", "reply_linkedin")
        await w.live.contact({"caseIds": ["E03", "E04"]})
        await w.until(lambda: w.last.get("batch") and w.last["status"] == "ask")
        assert [i["text"] for i in w.last["ask"]["items"]] == ["Hi Pia", "Hi Quentin"]
        assert not w.acted and not w.allowed
        w.inbox["E03"] = w.inbox["E03"].model_copy(update={"new": False})  # did it herself
        await w.live.sync()
        await w.live.ok({"askId": "wrong"})
        await asyncio.sleep(0.05)
        assert not w.acted
        await w.live.ok({"askId": w.last["ask"]["id"]})
        await w.until(lambda: w.last.get("status") == "finished")
        assert w.acted == [("reply_linkedin", "Hi Quentin")]
    asyncio.run(go())


def test_after_one_yes_a_new_row_is_offered_right_away_and_a_reset_forgets_it():
    async def go():
        w = contact_world(*FOUR[:3])
        await by_hand(w, "E01")
        await by_hand(w, "E02")
        await w.live.contact({"caseIds": ["E03"]})
        await w.until(lambda: w.last.get("status") == "ask")
        await w.live.ok({"askId": w.last["ask"]["id"]})
        await w.until(lambda: w.last.get("status") == "finished")
        w.pending = []
        w.inbox["E03"] = w.inbox["E03"].model_copy(update={
            "new": False, "contacted": "send_connection"})
        w.inbox["E04"] = w.inbox["E02"].model_copy(update={
            "id": "E04", "applicant": "Rosa Tamm", "new": True, "contacted": ""})
        await w.live.sync()
        assert w.last["type"] == "forecast:due" and w.last["pattern"]["again"]
        assert w.last["pattern"]["count"] == 2  # Marble's own work does not count
        w.run, w.inbox = "r2", {}
        await w.live.sync()
        assert not w.live.trusted and not w.live.routine()
    asyncio.run(go())


def test_a_plan_with_the_sheet_step_also_covers_excel():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        await w.live.finish({"planId": w.last["planId"], "scope": "plan"})
        await w.until(lambda: w.last["status"] == "finished")
        assert w.allowed == [{"cases": ["A01"]}]
    asyncio.run(go())


# ---- T0033: copied from Excel, offered in the second round ----


def copied(name, field="Name", row=None):
    return Observation(
        id="o", ts=1, session_id="s", actor="human", kind="copy", context_id="x", text=name,
        app=AppRef(bundle_id="com.microsoft.Excel", name="Excel", app_class="spreadsheet"),
        record_ref={"source_id": "excel:applicants.xlsx!Applicants", "record_id": "14",
                    "field": field, "row": row or name})


def look_up(name):
    return [copied(name), obs("/people"), obs(f"/people?q={name.replace(' ', '+')}")]


async def first_round(w):
    await w.human(*look_up("Nina Vogel"), obs("/people/E01"), obs("/people/E01", "connect-button"),
                  obs("/people/E01"))
    w.inbox["E01"] = w.inbox["E01"].model_copy(
        update={"new": False, "contacted": "send_connection"})
    await w.live.sync()


def due(w):
    return [s for s in w.states if s["type"] == "forecast:due"]


def test_after_one_round_the_next_name_searched_is_offered_with_the_rest():
    async def go():
        w = contact_world(*FOUR)
        w.inbox["E02"].channel = "email"
        await first_round(w)
        assert not due(w)
        await w.human(*look_up("Quentin Maar")[:2])
        assert not due(w)  # copied, not searched yet
        await w.human(look_up("Quentin Maar")[2])
        (offer,) = due(w)
        assert [p["name"] for p in offer["people"]] == ["Quentin Maar", "Pia Lohse"]  # no email
        assert offer["pattern"]["like"] == "Nina Vogel"
        assert offer["pattern"]["now"] == "Quentin Maar"
        assert offer["pattern"]["action"] == "send_connection"
        assert offer["pattern"]["steps"] == [
            "Copy Name from Excel", "Search on LinkedIn", "Open the LinkedIn profile",
            "Send a connection request"]
        assert not w.acted and not w.allowed
    asyncio.run(go())


def test_another_search_or_a_person_already_contacted_is_not_offered():
    async def go():
        w = contact_world(*FOUR)
        await first_round(w)
        await w.human(copied("Pia Lohse"), obs("/people"), obs("/people?q=Omar+Haddad"))
        await w.human(*look_up("Nina Vogel"))
        await w.human(copied("Data Engineer", "Role"), obs("/people?q=Pia+Lohse"))
        assert not due(w)
    asyncio.run(go())


def test_a_note_copied_on_the_way_does_not_break_the_round():
    async def go():
        w = contact_world(*FOUR)
        await w.human(*look_up("Nina Vogel"), copied("met at a meetup", "Notes", "Nina Vogel"),
                      obs("/people/E01"), obs("/people/E01", "connect-button"))
        await w.human(*look_up("Omar Haddad"))
        assert len(due(w)) == 1
    asyncio.run(go())


def test_contacting_someone_else_does_not_complete_the_round():
    async def go():
        w = contact_world(*FOUR)
        await w.human(*look_up("Nina Vogel"), obs("/people/E02"),
                      obs("/people/E02", "connect-button"))
        await w.human(*look_up("Pia Lohse"))
        assert not due(w)
    asyncio.run(go())


def test_not_now_then_by_hand_is_quiet_until_the_next_search():
    async def go():
        w = contact_world(*FOUR)
        await first_round(w)
        await w.human(*look_up("Omar Haddad"))
        await w.live.dismiss()
        await w.human(obs("/people/E02"), obs("/people/E02", "connect-button"))
        w.inbox["E02"] = w.inbox["E02"].model_copy(
            update={"new": False, "contacted": "send_connection"})
        await w.live.sync()
        assert len(due(w)) == 1
        await w.human(*look_up("Pia Lohse"))
        assert len(due(w)) == 2 and w.last["pattern"]["like"] == "Omar Haddad"
    asyncio.run(go())


def test_the_card_follows_when_the_recruiter_goes_on_by_hand():
    async def go():
        w = contact_world(*FOUR)
        await first_round(w)
        await w.human(*look_up("Omar Haddad"))
        for case in ("E02", "E03", "E04"):
            w.inbox[case] = w.inbox[case].model_copy(update={"new": False})
            await w.live.sync()
        assert [[p["caseId"] for p in d["people"]] for d in due(w)] == [
            ["E02", "E03", "E04"], ["E03", "E04"], ["E04"]]
        assert w.last["type"] == "forecast:clear"
    asyncio.run(go())


def test_excel_waits_for_the_recruiter_and_names_every_missing_field():
    async def go():
        w = contact_world(*FOUR)
        w.live.excel_wait_s = 0.1
        w.pending = [{"case": "E01", "name": "Nina Vogel", "to": "Contacted", "status": "Contacted",
                      "fields": {"Status": "Contacted", "Last contact": "Sat 12 Dec, 18:00",
                                 "Notes": "met · Follow up on Thu 17 Dec if no reply"}}]
        await w.live.sync()
        assert not w.states  # she may still type it
        await asyncio.sleep(0.12)
        await w.live.sync()
        await w.until(lambda: w.last.get("status") == "ask")
        assert w.last["ask"]["text"] == (
            "Nina Vogel: Contacted, Last contact Sat 12 Dec, 18:00, "
            "Notes: “met · Follow up on Thu 17 Dec if no reply”")
        await w.live.stop({})
    asyncio.run(go())


def mark(w, case, **update):
    w.inbox[case] = w.inbox[case].model_copy(update=update)


def test_any_other_order_of_steps_is_learned_too_and_kept_apart():
    """Nothing is predefined: role facts, a reminder in the calendar, no contact at all."""
    async def go():
        w = contact_world(*FOUR)
        await w.human(copied("Nina Vogel"), obs("/people?q=Nina+Vogel"), obs("/roles/R1"),
                      obs("/calendar"), obs("/calendar", "reminder-save"))
        await w.human(copied("Omar Haddad"), obs("/people?q=Omar+Haddad"))
        assert len(due(w)) == 1
        await w.human(obs("/people/E02"))  # goes on differently: the offer was wrong
        assert w.last["type"] == "forecast:clear"
        await w.human(obs("/people/E02", "connect-button"))
        mark(w, "E02", new=False, contacted="send_connection")
        await w.live.sync()
        await w.human(copied("Pia Lohse"), obs("/people?q=Pia+Lohse"))
        assert len(due(w)) == 1  # two ways are possible after the search: wait
        await w.human(obs("/roles/R1"))
        p = due(w)[-1]["pattern"]
        assert p["like"] == "Nina Vogel" and p["steps"][-1] == "Set a reminder"
        assert p["action"] == ""  # recognised, but Marble cannot do this one
        n = len(w.states)
        await w.live.contact({"caseIds": ["E03"]})
        await w.until(lambda: not w.live.tasks)
        assert not w.acted and len(w.states) == n
    asyncio.run(go())


def test_a_routine_for_people_already_contacted():
    async def go():
        w = contact_world(*FOUR)
        for c, status in (("E01", "Contacted"), ("E02", "Contacted"), ("E03", "Replied")):
            mark(w, c, new=False, status=status)
        await w.human(copied("Nina Vogel"), obs("/messages/E01"),
                      obs("/messages/E01", "reply-send"))
        await w.human(copied("Omar Haddad"), obs("/messages/E02"))
        got = [x for x in due(w) if x.get("pattern")]
        assert "E02" in [p["caseId"] for p in got[-1]["people"]]
        assert not {"E03", "E04"} & {p["caseId"] for p in got[-1]["people"]}
    asyncio.run(go())


def test_a_name_typed_into_the_search_starts_a_round_as_well():
    async def go():
        w = contact_world(*FOUR)
        await w.live.sync()
        await w.human(obs("/people?q=nina"), obs("/people/E01"),
                      obs("/people/E01", "connect-button"))
        mark(w, "E01", new=False, contacted="send_connection")
        await w.human(obs("/people?q=omar"))
        assert not due(w)
        await w.human(obs("/people/E02"))
        assert due(w)[-1]["pattern"]["now"] == "Omar Haddad"
    asyncio.run(go())


def test_only_looking_around_is_no_routine():
    async def go():
        w = contact_world(*FOUR)
        for name, case in (("Nina Vogel", "E01"), ("Omar Haddad", "E02"), ("Pia Lohse", "E03")):
            await w.human(*look_up(name), obs(f"/people/{case}"))
        assert not due(w) and not w.live.routines.known
    asyncio.run(go())


FIELDS = {"Status": "Contacted", "Last contact": "Sat 12 Dec, 18:42", "Notes": "Follow up"}


def left_open(w, *names):
    w.pending = [{"case": "E01", "name": "Nina Vogel", "status": "Contacted",
                  "to": FIELDS[names[0]], "fields": {n: FIELDS[n] for n in names}}]


def test_excel_is_asked_about_only_once_she_has_gone_on():
    async def go():
        w = contact_world(*FOUR)
        w.live.excel_idle_s = 60
        await first_round(w)
        left_open(w, *FIELDS)
        await w.live.sync()
        await asyncio.sleep(0.05)
        assert not w.states  # still busy with Nina, however long it takes
        await w.human(copied("Data Engineer", "Role", "Omar Haddad"))  # someone else now
        await w.live.sync()
        await w.until(lambda: w.last.get("status") == "ask")
        await w.live.stop({})
    asyncio.run(go())


def test_excel_is_asked_about_when_she_stops_working():
    async def go():
        w = contact_world(*FOUR)
        w.live.excel_idle_s = 0.2
        await first_round(w)
        left_open(w, *FIELDS)
        await w.live.sync()
        assert not w.states
        await asyncio.sleep(0.25)
        await w.live.sync()
        await w.until(lambda: w.last.get("status") == "ask")
        await w.live.stop({})
    asyncio.run(go())


def test_the_open_question_follows_what_she_types_in_excel():
    async def go():
        w = contact_world(*FOUR)
        await first_round(w)
        left_open(w, *FIELDS)
        await w.live.sync()
        await w.until(lambda: w.last.get("status") == "ask")
        left_open(w, "Notes")
        await w.live.sync()
        assert w.last["ask"]["items"][0]["text"] == "Nina Vogel: Notes: “Follow up”"
        w.pending = []
        await w.live.sync()
        assert w.last["type"] == "forecast:clear" and not w.allowed
    asyncio.run(go())


def test_a_slot_taken_meanwhile_is_planned_again_and_never_sent():
    async def go():
        w = World()
        await w.human(obs("/messages/A01"))
        took = w.inbox["A01"].model_copy(update={"busy": ["Tue 15 Dec 10:00"]})
        w.live.cases["A01"] = w.inbox["A01"] = took  # booked for someone else after the forecast
        before = len(w.calls)
        await finish(w)
        await w.until(lambda: not w.live.running)
        assert [a for a, _ in w.acted] == ["check_calendar"]
        await w.live.sync()
        await w.until(lambda: len(w.calls) > before and not w.live.thinking)
        assert w.live.case.busy == ["Tue 15 Dec 10:00"] and w.steps()
        await w.live.reset()
    asyncio.run(go())
