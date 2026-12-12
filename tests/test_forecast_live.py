"""T0030: the live forecast follows the human and never shows itself to others without an OK."""

import asyncio

from brain.forecast import RawForecast, RawStep, check, load
from brain.forecast_live import ORIGIN, LiveForecast, read_step
from sensor.schema import AppRef, Observation, Target

PAST = load("past_cases")
OPEN = {c.id: c for c in load("open_cases")}
LIKE = {"A01": ["H01", "H02", "H03"], "A04": ["H10", "H11", "H12"], "A13": ["H30", "H31"]}


def obs(path, testid=None, actor="human"):
    return Observation(
        id="o", ts=1, session_id="s", actor=actor, kind="click" if testid else "navigate",
        app=AppRef(bundle_id="com.google.Chrome", name="Chrome", app_class="browser"),
        context_id="t", url=ORIGIN + path,
        target=Target(role="button", hints={"testid": testid}, via="dom") if testid else None)


class World:
    """A perfect model, a recording driver and a pet that keeps the last state."""

    def __init__(self, fail_on=None):
        self.calls, self.acted, self.states, self.fail_on = [], [], [], fail_on
        self.live = LiveForecast(self.send, predict=self.predict, driver=self, log=lambda _m: None)

    async def send(self, msg):
        self.states.append(msg)

    def predict(self, case, did):
        self.calls.append((case.id, tuple(did)))
        rest = [a for a in OPEN[case.id].steps if a not in did]
        raw = RawForecast(situation="x", similar_cases=LIKE[case.id], slot="",
                          steps=[RawStep(action=a, detail="detail") for a in rest],
                          draft=f"Hi {case.applicant.split()[0]}, hello.",
                          manager_note="Can we do this?")
        return check(raw, case, did, PAST)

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
    assert all("steps" not in c for c in site.CASES)
    assert not site.act("A01", "reply_linkedin", "  ")
    assert not site.act("A01", "reject", "x")
