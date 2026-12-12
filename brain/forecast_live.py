"""The live forecast (T0030): follows the recruiter in the recruiting workspace, forecasts the next
steps, and, when asked, does them in Chrome.

Wire: brain -> pet `forecast:state {...}` (see state()) and `forecast:clear`.
      `forecast:due {people}`: applicants who have not answered for FOLLOW_UP_DAYS.
      pet -> brain `forecast:followup {caseId}`, `forecast:finish`, `forecast:ok {askId}`,
      `forecast:stop`.

Safety lives here, not in the pet: a step others can see runs only after `forecast:ok` carries the
id of exactly the question that is open, and sends the text held here, never one from the wire.
The site tells which applicants there are (`/api/cases`): new applications and answers arrive while
we watch. An answer starts a new turn: the steps done before it no longer count.
Stop takes effect between two steps: a click already made is verified, never cut in half.
"""

import asyncio
import json
import os
import re
import urllib.request
import uuid
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from brain import cv_check
from brain import forecast as fc
from brain.forecast import (
    ACTIONS,
    FOLLOW_UP_DAYS,
    WRITES_TO_APPLICANT,
    Case,
    Forecast,
    Step,
)
from sensor.schema import Observation

ORIGIN = os.getenv("DEMO_HR_ORIGIN", "http://127.0.0.1:8793")
CHANNEL = {"messages": "linkedin_chat", "mail": "email", "chat": "team_chat"}
CLICKS = {
    ("messages", "reply-send"): "reply_linkedin",
    ("mail", "reply-send"): "reply_email",
    ("chat", "ask-send"): "ask_hiring_manager",
    ("people", "connect-button"): "send_connection",
    ("calendar", "invite-send"): "create_invite",
    ("calendar", "reminder-save"): "set_reminder",
}
PREFETCH = 4  # forecasts computed at once
POLL_S = 1.0
TYPE_STEPS = 24  # a text appears in this many pieces, in about two marble glides


def fetch_cases() -> dict:
    with urllib.request.urlopen(f"{ORIGIN}/api/cases", timeout=1.5) as r:
        return json.load(r)


def read_step(obs: Observation) -> tuple[str, str] | None:
    """What an observation means here: ("inbox", channel) | ("open", case id) | ("did", action)."""
    url = urlsplit(obs.url or "")
    if f"{url.scheme}://{url.netloc}" != ORIGIN:
        return None
    parts = [p for p in url.path.split("/") if p] or ["messages"]
    section, item = parts[0], parts[1] if len(parts) > 1 else ""
    if obs.kind == "click":
        testid = ((obs.target.hints or {}).get("testid") if obs.target else None) or ""
        if section == "applicants" and testid == "tracker-save":
            return "did", "tracker"  # add or update: the open forecast knows which
        action = CLICKS.get((section, testid))
        return ("did", action) if action else None
    if obs.kind != "navigate":
        return None
    if section in CHANNEL:
        if parts[2:] == ["cv"]:
            return "did", "open_cv"
        return ("open", item) if item else ("inbox", CHANNEL[section])
    if section == "roles" and item:
        return "did", "open_role"
    if section == "calendar":
        return "did", "check_calendar"
    if section == "people":
        if item:
            return "did", "view_profile"
        return ("did", "search_profile") if "q=" in url.query else None
    return None


class LiveForecast:
    def __init__(
        self,
        send: Callable[[dict], Awaitable[None]],
        predict: Callable[[Case, list[str]], Forecast] = fc.predict,
        driver=None,
        agent_active: Callable[[bool], None] = lambda _on: None,
        log: Callable[[str], None] = print,
        fetch: Callable[[], dict] = fetch_cases,
        check_cv: Callable[[Case], list[cv_check.Finding]] = cv_check.check_cv,
    ) -> None:
        self.send, self.predict, self.log = send, predict, log
        self.driver = driver or WorkspaceDriver()
        self.agent_active = agent_active
        self.fetch, self.check_cv = fetch, check_cv
        # (case id, CV) -> what it shows for each must-have
        self.checks: dict[tuple[str, str], list[cv_check.Finding]] = {}
        self.cases = {c.id: c for c in fc.load("open_cases")}  # until the site answers
        self.site_run = ""  # changes when the site is reset
        self.poller: asyncio.Task | None = None
        self.cv_read: set[str] = set()
        self.cache: dict[tuple, asyncio.Task] = {}
        self.slots = asyncio.Semaphore(PREFETCH)
        self.tasks: set[asyncio.Task] = set()
        self.runner: asyncio.Task | None = None
        # (case id, turn) -> steps done, kept when you come back
        self.history: dict[tuple[str, int], list[str]] = {}
        self.clear_state()

    def clear_state(self) -> None:
        self.case: Case | None = None
        self.did: list[str] = []
        self.forecast: Forecast | None = None
        self.steps: list[Step] = []
        self.thinking = False
        self.note = ""
        self.doing = ""  # the action being done right now
        self.ask: dict | None = None  # {id, action, text}
        self.answer: asyncio.Event = asyncio.Event()
        self.approved = False
        self.stopping = False
        self.point: tuple[float, float] | None = None

    # ---- following the human ----

    def spawn(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def observe(self, obs: Observation) -> None:
        if obs.actor != "human" or self.doing:
            return
        seen = read_step(obs)
        if seen:
            self.spawn(self.handle(*seen))
            if self.poller is None or self.poller.done():
                self.poller = asyncio.ensure_future(self._poll())

    async def _poll(self) -> None:
        while True:
            await asyncio.sleep(POLL_S)
            try:
                await self.sync()
                await self.follow_answer()
            except Exception as err:
                self.log(f"forecast: {err!r}")

    async def sync(self) -> None:
        """Who is in the inboxes now. Without the site we keep what we know."""
        try:
            got = await asyncio.to_thread(self.fetch)
            run, cases = got["run"], [Case.model_validate(c) for c in got["cases"]]
        except Exception:
            return
        if self.site_run and run != self.site_run:  # site reset: nothing has been done yet
            await self.reset(keep_polling=True)
            self.history.clear()
            self.cv_read.clear()
            self.cache.clear()
            known = None
        else:
            known = self.cases if self.site_run else None
        self.site_run, self.cases = run, {c.id: c for c in cases}
        for c in cases if known is not None else ():
            if c.id not in known or known[c.id].turn != c.turn:
                self.ahead(self.current(c), [])  # new mail: ready before it is opened

    def current(self, case: Case) -> Case:
        return case.model_copy(update={"cv_read": case.id in self.cv_read and case.turn > 0})

    async def follow_answer(self) -> None:
        """The applicant we look at has answered: forecast again from the new message."""
        new = self.cases.get(self.case.id) if self.case else None
        if not new or not self.case or new.turn <= self.case.turn:
            return
        if self.ask:  # the text waiting for an OK was written before this answer
            await self.stop()
        if not self.running:  # else: let the open step list end first
            await self.open(new)

    async def handle(self, what: str, value: str) -> None:
        if what in ("inbox", "open"):
            await self.sync()
        if what == "inbox":  # the list is on screen: read ahead, so opening one is instant
            for case in self.cases.values():
                if case.channel == value and (not case.waiting_days or self.is_due(case)):
                    self.ahead(self.current(case), [])
            await self.remind()
        elif what == "open":
            if value in self.cases and not (self.case and self.case.id == value):
                await self.open(self.cases[value])
        elif self.case:
            if value == "tracker":
                nxt = [s.action for s in self.steps if s.action.endswith("_tracker")]
                value = nxt[0] if nxt else "update_tracker"
            await self.advance(value)

    def is_due(self, case: Case) -> bool:
        return case.waiting_days >= FOLLOW_UP_DAYS

    async def remind(self) -> None:
        """An inbox is on screen and nothing else is going on: who has gone quiet?"""
        due = sorted(filter(self.is_due, self.cases.values()), key=lambda c: -c.waiting_days)
        if not due or self.running or self.thinking or self.steps:
            return
        self.clear_state()
        await self.send({"type": "forecast:due", "people": [
            {"caseId": c.id, "name": c.applicant, "days": c.waiting_days} for c in due]})

    async def follow_up(self, msg: dict) -> None:
        """"Draft a nudge" in the notch: forecast this one and go on to the question for the OK."""
        self.spawn(self._follow_up(msg))  # the socket stays free, so Stop gets through

    async def _follow_up(self, msg: dict) -> None:
        case = self.cases.get(str(msg.get("caseId")))
        if case and self.is_due(case) and not self.running:
            await self.open(case)
            if self.case and self.case.id == case.id:
                await self.finish()

    async def read_cv(self, case: Case) -> None:
        """The recruiter opened the CV: look for every must-have, beside the forecast."""
        key = (case.id, case.cv)
        if not case.cv or key in self.checks:
            return
        self.checks[key] = []  # on its way
        try:
            self.checks[key] = await asyncio.to_thread(self.check_cv, case)
        except Exception as err:
            self.log(f"cv check failed: {err!r}")
            del self.checks[key]
            return
        if self.case and self.case.id == case.id:
            await self.push()

    def shown_checks(self) -> list[dict]:
        """Only while the application itself is the question, not in the later conversation."""
        c = self.case
        if not c or c.turn or c.id not in self.cv_read:
            return []
        return [f.model_dump() for f in self.checks.get((c.id, c.cv), [])]

    async def open(self, case: Case) -> None:
        await self.stop()
        self.clear_state()
        self.case = self.current(case)
        self.did = self.history.setdefault((case.id, case.turn), [])
        await self.refresh()

    async def advance(self, action: str) -> None:
        """One more step is done, by the human or by us."""
        if action in self.did:
            return  # looking at the calendar twice is not a new step
        self.did.append(action)
        if action == "open_cv" and self.case:
            self.cv_read.add(self.case.id)
            self.spawn(self.read_cv(self.case))
        self.note = ""
        expected = bool(self.steps) and self.steps[0].action == action
        if self.ask:  # the human did something while we waited for an OK: look again
            self.answer.set()
        if expected:
            self.steps = self.steps[1:]
        # new information, another way, or the end of what we could see: forecast again
        unsure = bool(self.forecast and self.forecast.more)
        if action == "open_cv" or not expected or (not self.steps and unsure):
            await self.refresh()
        else:
            await self.push()

    def ahead(self, case: Case, did: list[str]) -> asyncio.Task:
        key = (case.model_dump_json(), tuple(did))
        task = self.cache.get(key)
        if task is None or (task.done() and (task.cancelled() or task.exception())):

            async def run() -> Forecast:
                async with self.slots:
                    return await asyncio.to_thread(self.predict, case, list(did))

            task = self.cache[key] = asyncio.ensure_future(run())
            task.add_done_callback(lambda t: t.cancelled() or t.exception())  # no "never retrieved"
        return task

    async def refresh(self) -> None:
        case, did = self.case, list(self.did)
        if not case:
            return
        if case.waiting_days and not self.is_due(case):  # nothing to read: too early for a nudge
            days = case.waiting_days
            self.forecast, self.steps, self.thinking = None, [], False
            self.note = f"Waiting for an answer, {days} day{'s' if days > 1 else ''} so far"
            return await self.push()
        self.thinking = True
        await self.push()
        try:
            found = await asyncio.shield(self.ahead(case, did))
        except Exception as err:
            self.log(f"forecast failed: {err!r}")
            found = None
        if self.case is not case or self.did != did:
            return  # the human moved on: a newer forecast is on its way
        self.thinking = False
        self.forecast = found
        self.steps = list(found.steps) if found else []
        self.note = "" if found else "No forecast right now"
        if found and not found.steps and (found.cut or not did):  # unknown is not "finished"
            self.note = "I have not seen a case like this before"
        await self.push()

    # ---- wire ----

    def state(self) -> dict:
        case, f = self.case, self.forecast
        assert case
        status = ("ask" if self.ask else "acting" if self.running else
                  "thinking" if self.thinking else "ready" if self.steps else "finished")
        return {
            "type": "forecast:state", "caseId": case.id, "name": case.applicant, "status": status,
            "situation": f.situation if f else "",
            "did": [ACTIONS[a][0] for a in self.did],
            "steps": [{"action": s.action, "label": s.label, "detail": s.detail, "app": s.app,
                       "needsOk": s.needs_ok, "seen": s.seen, "of": s.of} for s in self.steps],
            "more": f.more if f and self.steps else "", "note": self.note,
            "checks": self.shown_checks(),
            "ask": self.ask and {"id": self.ask["id"], "text": self.ask["text"]},
            "target": self.point and {"fx": self.point[0], "fy": self.point[1]},
        }

    async def push(self) -> None:
        if self.case:
            await self.send(self.state())

    async def reset(self, keep_polling: bool = False) -> None:
        if self.poller and not keep_polling:
            self.poller.cancel()
            self.poller = None
        await self.stop()
        self.clear_state()
        await self.send({"type": "forecast:clear"})

    # ---- doing it ----

    @property
    def running(self) -> bool:
        return self.runner is not None and not self.runner.done()

    async def finish(self, _msg: dict | None = None) -> None:
        if self.case and self.steps and not self.running and not self.thinking:
            self.stopping = False
            self.runner = asyncio.ensure_future(self._run(self.case))

    async def ok(self, msg: dict) -> None:
        if self.ask and msg.get("askId") == self.ask["id"]:
            self.approved = True
            self.answer.set()

    async def stop(self, _msg: dict | None = None) -> None:
        if not self.running:
            return
        self.stopping = True
        self.answer.set()
        if asyncio.current_task() is not self.runner:
            await asyncio.wait([self.runner])

    def text_for(self, step: Step) -> str:
        f, case = self.forecast, self.case
        assert f and case
        if step.action in WRITES_TO_APPLICANT:
            return f.draft
        return {
            "ask_hiring_manager": f.manager_note,
            "create_invite": f.slot,
            "send_connection": f"Connection request to {case.applicant}",
        }.get(step.action, step.detail)

    async def _approved(self, step: Step, text: str) -> bool:
        self.answer, self.approved = asyncio.Event(), False
        self.ask = {"id": uuid.uuid4().hex[:8], "action": step.action, "text": text}
        await self.push()
        try:
            await self.answer.wait()
        finally:
            self.ask = None
        return self.approved and not self.stopping

    async def _run(self, case: Case) -> None:
        self.log(f"forecast: finishing {case.id} from step {len(self.did) + 1}")
        try:
            while self.steps and not self.stopping and self.case is case:
                step = self.steps[0]
                text = self.text_for(step)
                if step.needs_ok:
                    if not text:
                        self.note = "I have no safe text for this one. Please write it yourself."
                        break
                    before = len(self.did)
                    if not await self._approved(step, text):
                        if len(self.did) == before:
                            break  # stopped
                        while self.thinking and not self.stopping:
                            await asyncio.sleep(0.05)
                        continue  # the human did a step: go on from the new forecast
                self.doing = step.action
                self.agent_active(True)
                await self.push()
                await self.driver.do(step.action, case, text, self._at)
                await asyncio.sleep(0.4)  # late browser events still count as ours
                self.doing = ""
                self.agent_active(False)
                await self.advance(step.action)
        except Exception as err:
            self.log(f"forecast: step failed: {err!r}")
            step_label = self.steps[0].label if self.steps else "That step"
            self.note = f"“{step_label}” did not work. Please check it before you go on."
        finally:
            self.doing, self.ask, self.point = "", None, None
            self.agent_active(False)
            self.runner = None
            await self.push()

    async def _at(self, point: tuple[float, float]) -> None:
        self.point = point
        await self.push()


class WorkspaceDriver:
    """Clicks through the recruiting workspace in the demo Chrome (CDP), one visible step at a
    time, and returns only once the page itself shows the result. The pet's marble goes to every
    element first (0.75 s glide, styles.css .marble-cursor), so the human sees what comes next."""

    def __init__(self, cdp_url: str = "http://127.0.0.1:9222", pace_s: float = 0.8) -> None:
        self.cdp_url, self.pace_s = cdp_url, pace_s

    async def do(self, action: str, case: Case, text: str, at) -> None:
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.connect_over_cdp(self.cdp_url, timeout=3000)
            pages = [p for c in browser.contexts for p in c.pages
                     if p.url.startswith(ORIGIN) and urlsplit(p.url).path != "/apply"]
            if not pages:
                raise RuntimeError("the recruiting workspace is not open in the demo Chrome")
            page = pages[0]
            page.set_default_timeout(5000)
            if await page.evaluate("document.visibilityState") != "visible":
                await page.bring_to_front()  # another tab is open: the human should see the work
            await self._do(page, action, case, text, at)
            # leaving the context manager only disconnects: Chrome stays open

    async def _do(self, page, action: str, case: Case, text: str, at) -> None:
        async def reach(testid: str):
            """The marble goes to the element first; act only once it is there."""
            el = page.get_by_test_id(testid).first
            await el.scroll_into_view_if_needed()
            await at(await el.evaluate(_POINT))
            await asyncio.sleep(self.pace_s)
            return el

        async def click(testid: str) -> None:
            await (await reach(testid)).click()
            await page.wait_for_load_state()

        async def fill(testid: str, value: str) -> None:
            el = await reach(testid)
            for k in range(1, TYPE_STEPS):  # grows like typing
                await el.fill(value[: len(value) * k // TYPE_STEPS])
                await asyncio.sleep(self.pace_s * 2 / TYPE_STEPS)
            await el.fill(value)
            await asyncio.sleep(self.pace_s / 2)

        async def choose(testid: str, value: str) -> None:
            await (await reach(testid)).select_option(value)
            await asyncio.sleep(self.pace_s / 2)

        async def section(name: str) -> None:
            await click(f"nav-{name}")

        async def find_person() -> None:
            await section("people")
            await fill("people-search", case.applicant)
            await click("people-search-submit")

        i = case.id
        if action == "open_cv":
            await section("mail")
            await click(f"open-{i}")
            await click(f"cv-{i}")
            return await page.get_by_test_id("cv-text").wait_for()
        if action == "open_role":
            await section("roles")
            await click(f"role-{case.role}")
            return await page.wait_for_url(re.compile(rf"/roles/{case.role}$"))
        if action == "check_calendar":
            await section("calendar")
            return await page.wait_for_url(re.compile(r"/calendar$"))
        if action == "search_profile":
            await find_person()
            return await page.get_by_test_id(f"person-{i}").wait_for()
        if action == "view_profile":
            if not await page.get_by_test_id(f"person-{i}").count():
                await find_person()
            await click(f"person-{i}")
            return await page.wait_for_url(re.compile(rf"/people/{i}$"))

        if action == "send_connection":
            if urlsplit(page.url).path != f"/people/{i}":
                await find_person()
                await click(f"person-{i}")
            button = "connect-button"
        elif action in WRITES_TO_APPLICANT:
            await section("mail" if action == "reply_email" else "messages")
            await click(f"open-{i}")
            await fill("reply-input", text)
            button = "reply-send"
        elif action == "ask_hiring_manager":
            await section("chat")
            await fill("ask-input", text)
            button = "ask-send"
        elif action in ("create_invite", "set_reminder"):
            await section("calendar")
            if action == "create_invite":
                await choose("invite-applicant", i)
                await choose("invite-slot", text)
                button = "invite-send"
            else:
                await choose("reminder-applicant", i)
                await fill("reminder-note", text)
                button = "reminder-save"
        elif action in ("add_to_tracker", "update_tracker"):
            await section("applicants")
            await fill("tracker-note", text)
            button = "tracker-save"
        else:
            raise ValueError(f"unknown action {action}")
        # the page must be about this applicant before anything is sent
        owner = await page.locator("form[data-action]").filter(
            has=page.get_by_test_id(button)).locator("[name=case]").input_value()
        if owner != i:
            raise RuntimeError(f"the page is about {owner}, not {i}")
        marks = [f"done-{a}-{i}" for a in (
            ("add_to_tracker", "update_tracker") if action.endswith("_tracker") else (action,))]
        mark = page.locator(", ".join(f'[data-testid="{m}"]' for m in marks)).first
        if ACTIONS[action][2] and await mark.count():
            raise RuntimeError(f"{action} was already sent to {i}")  # never twice
        await click(button)
        await mark.wait_for()


# the element's centre as a fraction of the screen, for the marble
_POINT = """el => { const r = el.getBoundingClientRect();
  const x = window.screenX + (window.outerWidth - window.innerWidth) / 2 + r.x + r.width / 2;
  const y = window.screenY + (window.outerHeight - window.innerHeight) + r.y + r.height / 2;
  return [x / screen.width, y / screen.height]; }"""
