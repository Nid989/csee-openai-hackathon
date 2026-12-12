"""T0030: the live forecast follows the human and never shows itself to others without an OK."""

import asyncio

from brain.cv_check import Finding
from brain.forecast import RawForecast, RawStep, check, load
from brain.forecast_live import ORIGIN, LiveForecast, read_step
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
        self.checked = []
        self.live = LiveForecast(self.send, predict=self.predict, driver=self, log=lambda _m: None,
                                 fetch=self.site, check_cv=self.check_cv)

    def site(self):
        return {"run": self.run, "cases": [c.model_dump() for c in self.inbox.values()]}

    async def send(self, msg):
        self.states.append(msg)

    def predict(self, case, did):
        self.calls.append((case.id, tuple(did)))
        rest = [a for a in self.inbox[case.id].steps if a not in did]
        like = LIKE.get(case.id) or (["H32", "H33", "H34"] if case.thread else [])
        raw = RawForecast(situation="x", similar_cases=like, slot="",
                          steps=[RawStep(action=a, detail="detail") for a in rest],
                          draft=f"Hi {case.applicant.split()[0]}, hello.",
                          manager_note="Can we do this?")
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
        return self.states[-1]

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


def test_the_cv_changes_the_forecast():
    async def go():
        w = World()
        await w.human(obs("/mail/A13"))
        assert w.steps() == ["open_cv", "open_role"] and "CV" in w.last["more"]
        await w.human(obs("/mail/A13/cv"))
        assert w.steps() == ["open_role", "add_to_tracker", "ask_hiring_manager"]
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
        assert not w.steps() and "not seen" in w.last["note"]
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
