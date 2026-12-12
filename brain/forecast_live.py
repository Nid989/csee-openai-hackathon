"""The live forecast (T0030): follows the recruiter in the recruiting workspace, forecasts the next
steps, and, when asked, does them in Chrome.

Wire: brain -> pet `forecast:state {...}` (see state()) and `forecast:clear`.
      `forecast:due {people}`: applicants who have not answered for FOLLOW_UP_DAYS, or (with
      `role`) people added in Excel whom nobody has contacted yet. That is offered only after the
      recruiter did the same steps for REPEATS of them (`pattern`: how often, and which steps), or
      (T0033) as soon as they start the same steps for the next person (brain/routines.py;
      `pattern.like`: for whom they did it, `pattern.now`: who is next).
      pet -> brain `forecast:contact {caseIds}`: do it for these, `forecast:dismiss`: not now.
Excel is never written without an OK: a change that waits (`excel.pending` from the site) is asked
about once; saying yes to the routine also covers Excel from then on. After a contact the recruiter
fills in the sheet herself, so we ask only once she has gone on to someone else, or has stopped.
      pet -> brain `forecast:followup {caseId}`, `forecast:finish {planId, scope}`,
      `forecast:ok {askId}`, `forecast:stop`.

Safety lives here, not in the pet: one approval covers what the card showed, nothing else.
`forecast:finish` names the plan it saw (`planId`); if that is still the plan, exactly its texts may
go out. A text that was not shown asks first, with everything that is left in one question. Scope
"conversation" also lets Marble answer and invite this one applicant in later rounds. Every text is
shown for PREVIEW_S before it is sent, and Stop works until the click on Send.
Marble learns: a case the recruiter handled differently than forecast becomes a past case, for this
session only and in memory.
The site tells which applicants there are (`/api/cases`): new applications and answers arrive while
we watch. An answer starts a new turn: the steps done before it no longer count.
A click already made is verified, never cut in half.
"""

import asyncio
import hashlib
import json
import os
import random
import re
import urllib.request
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from brain import cv_check, first_contact
from brain import forecast as fc
from brain.forecast import (
    ACTIONS,
    FOLLOW_UP_DAYS,
    LEARNED,
    WRITES_TO_APPLICANT,
    Case,
    Forecast,
    Step,
)
from brain.routines import Round, Routines
from sensor.schema import Observation

ORIGIN = os.getenv("DEMO_HR_ORIGIN", "http://127.0.0.1:8793")
CHANNEL = {"messages": "linkedin_chat", "mail": "email"}
CLICKS = {
    ("messages", "reply-send"): "reply_linkedin",
    ("mail", "reply-send"): "reply_email",
    ("people", "connect-button"): "send_connection",
    ("calendar", "invite-send"): "create_invite",
    ("calendar", "reminder-save"): "set_reminder",
}
PREFETCH = 4  # forecasts computed at once
POLL_S = 1.0
PREVIEW_S = float(os.getenv("PET_PREVIEW_S", "1.5"))  # a text is shown this long before it goes out
CONVERSATION = WRITES_TO_APPLICANT | {"create_invite"}  # what scope "conversation" may do unasked
BATCH = 3  # first messages in one question: more would not fit on the card
REPEATS = 2  # the same steps for so many people: offer to take over
EXCEL_WAIT_S = float(os.getenv("PET_EXCEL_WAIT_S", "8"))  # time to fill in the sheet oneself
EXCEL_IDLE_S = float(os.getenv("PET_EXCEL_IDLE_S", "60"))  # no activity for so long: she stopped
SHOWN = 8  # people on that offer; only who was on the card is contacted
EXCEL_HOLD_S = 180  # the sheet sync rests while the CUA agent types there; renewed as it works
MAX_ROUNDS = 5  # after so many answers the conversation needs a new OK


CONTACT = {"send_connection", *WRITES_TO_APPLICANT}
# a round counts once it changed something; looking around is no routine
EFFECTS = {a for a, (_, _, seen) in ACTIONS.items() if seen} | {
    "add_to_tracker", "update_tracker", "set_reminder"}


def bare_request(case: Case) -> str:
    """What the card says for a connection request without a message. Never typed on the page."""
    return f"Connection request to {case.applicant}"


def step_label(step: str) -> str:
    action, _, column = step.partition(":")
    if action == "copy":
        return f"Copy {column} from Excel"
    return "Open the conversation" if action == "open_chat" else ACTIONS[action][0]


def fetch_cases() -> dict:
    with urllib.request.urlopen(f"{ORIGIN}/api/cases", timeout=1.5) as r:
        return json.load(r)


def allow_excel(body: dict) -> None:
    req = urllib.request.Request(f"{ORIGIN}/api/excel", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=1.5).close()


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
    if section == "applicants":
        return "sheet", ""
    return None


def excel_fields(p: dict) -> str:
    """What would be written to Excel for one person."""
    fields = p.get("fields") or {"Status": p["to"]}
    if list(fields) == ["Status"]:
        return p["to"]
    return ", ".join(v if k == "Status" else f"{k} {v}" if k == "Last contact" else f"{k}: “{v}”"
                     for k, v in fields.items())


def excel_text(wait: list[dict]) -> str:
    more = f"\nand {len(wait) - SHOWN} more" if len(wait) > SHOWN else ""
    return "\n".join(f"{p['name']}: {excel_fields(p)}" for p in wait[:SHOWN]) + more


class AlreadyDone(RuntimeError):
    """The page already shows this step as sent for this applicant, so nothing was sent."""


def habit(did: list[str]) -> list[str]:
    """The steps worth remembering: the reminder form is on the calendar page, so opening the
    calendar right before it is only the way there."""
    return [a for a, then in zip(did, [*did[1:], ""], strict=True)
            if (a, then) != ("check_calendar", "set_reminder")]


class Stopped(Exception):
    """Stop was pressed before the next click."""


@dataclass
class Grant:
    """What the recruiter approved, for one applicant."""

    case: str
    turn: int
    texts: set[tuple[str, str]] = field(default_factory=set)  # (action, exact text)
    conversation: bool = False

    def covers(self, case: Case, action: str, text: str) -> bool:
        if case.id != self.case:
            return False
        if case.turn == self.turn and (action, text) in self.texts:
            return True
        return self.conversation and action in CONVERSATION and case.turn - self.turn <= MAX_ROUNDS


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
        preview_s: float = PREVIEW_S,
        write_first: Callable[[Case, bool], str] = first_contact.draft,
        allow_excel: Callable[[dict], None] = allow_excel,
        excel_wait_s: float = EXCEL_WAIT_S,
        excel_idle_s: float = EXCEL_IDLE_S,
        connect_run: Callable | None = None,
        screen: tuple[float, float] = (1440.0, 900.0),
        shoot: Callable[[str], str | None] | None = None,
    ) -> None:
        # shoot(bundle id) -> a small screenshot of that app's window (data URL); live only.
        # The offer and the forecast show one per step, as the recruiter last did it by hand.
        self.shoot, self.shots = shoot, {}
        self.snapping: dict[str, list[str]] = {}  # bundle id -> the steps its next shot is for
        # PET_CONNECT_LANE=cua: ConnectRun (executor/cua_connect.py), else None = the fixed way
        self.connect_run, self.screen = connect_run, screen
        self.excel_idle_s, self.active = excel_idle_s, 0.0  # when the recruiter last did something
        self.excel_wait_s = excel_wait_s
        self.ui_lock = asyncio.Lock()  # one observation after the other
        self.allow_excel = allow_excel
        self.excel: dict = {}  # {auto, pending: [{case, name, to}]} from the site
        self.forget_routine()
        self.write_first = write_first
        self.no_text: set[str] = set()  # new people without a safe first message: not offered again
        self.preview_s = preview_s
        self.grant: Grant | None = None
        # (case id, turn) -> the case as the recruiter handled it
        self.learned: dict[tuple[str, int], Case] = {}
        self.taught: dict[tuple[str, int], int] = {}  # steps that were not what we expected
        self.past = fc.load("past_cases")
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

    def forget_routine(self) -> None:
        self.asked: set[tuple[str, str]] = set()  # Excel changes we asked about: once is enough
        self.open_since: dict[tuple[str, str], float] = {}  # when we first saw each of them
        self.routines = Routines(lambda step: step in EFFECTS)  # T0033
        self.like: Round | None = None  # the round we offered to repeat
        self.clip = ("", "")  # (column, text) copied last from the sheet
        self.row: int | None = None  # the row it was in
        self.query = ""  # searched last
        self.ours: set[str] = set()  # new people Marble contacted, not the recruiter
        self.trail: list[str] = []  # the recruiter's steps since the last new person
        self.ways: dict[str, list[str]] = {}  # new person -> the steps the recruiter did
        self.offered = 0  # how often they had done it when we last offered
        self.trusted = False  # said yes once: later additions are offered right away

    def clear_state(self) -> None:
        self.offering = False  # the offer for the new people is on screen
        self.offer_for = ("", [])  # who they are looking up now, and all ids on the card
        self.asking_excel = False
        self.batch_id = uuid.uuid4().hex[:8]  # a card that was hidden stays hidden, a new one shows
        self.batch: list[Case] = []  # new people being contacted; then there is no open case
        self.said = ("", "")  # title and second line of the card while there is a batch
        self.case: Case | None = None
        self.did: list[str] = []
        self.forecast: Forecast | None = None
        self.steps: list[Step] = []
        self.thinking = False
        self.note = ""
        self.doing = ""  # the action being done right now
        self.ask: dict | None = None  # {id, text, items: [{action, label, text}]}
        self.preview: dict | None = None  # the text that goes out now: {action, label, text}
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
        self.active = asyncio.get_running_loop().time()
        if obs.kind in ("copy", "navigate", "click"):
            self.spawn(self.watch(obs))
        if obs.app.app_class != "browser":
            return
        seen = read_step(obs)
        if seen:
            if seen[0] == "did":
                if self.trail[-1:] != [seen[1]]:
                    self.trail = [*self.trail, seen[1]][-12:]
                # the forecast's step cards: how this step looked when they last did it
                tracker = seen[1] == "tracker"  # add or update: the same page
                for action in ("add_to_tracker", "update_tracker") if tracker else (seen[1],):
                    self.snap(action, obs.app.bundle_id)
            self.spawn(self.handle(*seen))
            if self.poller is None or self.poller.done():
                self.poller = asyncio.ensure_future(self._poll())

    async def watch(self, obs: Observation) -> None:
        """T0033: the recruiter's steps, one round per person. Nothing is predefined: a round is
        learned when it is over, and offered when the next one starts the same way."""
        async with self.ui_lock:
            before = list(self.routines.now.steps)
            if obs.kind == "copy":
                await self.copied(obs)
            else:
                self.stepped(obs)
            r = self.routines.now
            if r.steps and r.steps != before:
                self.snap(r.steps[-1], obs.app.bundle_id)
            if self.offering and self.like and r.said and r.steps != self.like.steps[:len(r.steps)]:
                r.said, self.like = False, None  # they go on differently: we were wrong
                await self.reset(keep_polling=True)
            like = None if r.said else self.routines.match()
            if not like or like.person == r.person:
                return
            self.like = like
            now = next((c for c in self.new_people() if c.id == r.person), None)
            if not now:
                self.like = None
                return
            r.said = True
            if self.asking_excel:  # the offer covers Excel too
                await self.stop()
            await self.offer_new(now)

    async def copied(self, obs: Observation) -> None:
        ref = obs.record_ref or {}
        column, row = str(ref.get("field") or ""), ref.get("row")
        if obs.app.app_class != "spreadsheet" or not column:
            return
        self.clip = (column, " ".join((obs.text or "").split()))
        if row is not None and row == self.row:
            return self.routines.add(f"copy:{column}")  # more about the same person
        await self.sync()  # someone may have been added a moment ago
        self.row = row
        self.routines.begin(f"copy:{column}")
        self.about(next((c.id for c in self.cases.values() if c.applicant == self.clip[1]), ""))
        # busy with the next one: what is missing in Excel can wait
        self.open_since = dict.fromkeys(self.open_since, asyncio.get_running_loop().time())

    def stepped(self, obs: Observation) -> None:
        seen = read_step(obs)
        if not seen or seen[0] not in ("open", "did"):
            return
        step = "open_chat" if seen[0] == "open" else seen[1]
        if step == "search_profile":
            query = " ".join(parse_qs(urlsplit(obs.url or "").query).get("q", [""])[0].split())
            if query and query == self.clip[1]:
                step = f"{step}:{self.clip[0]}"  # what they search for comes from the sheet
            elif query != self.query:  # typed by hand: that is how this round starts
                self.row, self.query = None, query
                return self.routines.begin(step)
            self.query = query
        parts = urlsplit(obs.url or "").path.strip("/").split("/")
        case = parts[1] if len(parts) > 1 else ""
        if case in self.cases:
            self.about(case)
            if case != self.routines.now.person:
                return  # looking at someone else
        self.routines.add("update_tracker" if step == "tracker" else step)

    def snap(self, step: str, bundle: str) -> None:
        """The window as it looks right after this step, for the offer's step cards."""
        if not self.shoot:
            return
        shoot = self.shoot
        waiting = self.snapping.setdefault(bundle, [])
        waiting.append(step)
        if len(waiting) > 1:
            return  # the shot on its way is for this step too (a routine step and a forecast one)

        async def grab() -> None:
            try:
                await asyncio.sleep(0.6)  # the page has drawn
            finally:
                steps = self.snapping.pop(bundle)  # also when cancelled: the next step shoots again
            try:
                url = await asyncio.to_thread(shoot, bundle)
            except Exception as err:
                return self.log(f"step shot: {err!r}")
            if url:
                self.shots.update(dict.fromkeys(steps, url))

        self.spawn(grab())

    def about(self, case: str) -> None:
        r = self.routines.now
        if case and r.steps and not r.person:
            r.person, r.status, r.new = case, self.cases[case].status, self.cases[case].new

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
            self.learned.clear()
            self.taught.clear()
            self.no_text.clear()
            self.forget_routine()
            known = None
        else:
            known = self.cases if self.site_run else None
        self.site_run, self.cases = run, {c.id: c for c in cases}
        for c in cases if known is not None else ():
            if c.message and (c.id not in known or known[c.id].turn != c.turn):
                self.ahead(self.current(c), [])  # new mail: ready before it is opened
        mine = self.cases.get(self.case.id) if self.case else None
        if mine and self.case and mine.busy != self.case.busy and not self.running:
            self.case = self.case.model_copy(update={"busy": mine.busy})
            if self.steps or self.thinking:  # someone else took a slot: plan again without it
                self.spawn(self.refresh())
        self.excel = got.get("excel") or {}
        self.watch_routine()
        done = len(self.by_hand())
        typed = known is not None and any(c.new and c.id not in known for c in cases)
        ready = self.way() and self.new_people()
        if ready and (done > self.offered or (typed and self.trusted)):
            if self.asking_excel:  # the offer covers Excel too: one question, not two
                await self.stop()
            await self.offer_new()
        elif self.offering and set(self.offer_for[1]) - {c.id for c in self.new_people()}:
            # the recruiter did one of them
            await self.offer_new()
        await self.ask_excel()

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
            if self.grant and self.grant.conversation:  # approved: handle the whole conversation
                await self.finish()

    async def handle(self, what: str, value: str) -> None:
        if what in ("inbox", "open", "sheet"):
            await self.sync()
        if what == "sheet":
            return await self.offer_new()
        if what == "inbox":  # the list is on screen: read ahead, so opening one is instant
            new = self.learn()  # first, so reading ahead already knows it
            for case in self.cases.values():
                fresh = bool(case.message) and not case.waiting_days
                if case.channel == value and (fresh or self.is_due(case)):
                    self.ahead(self.current(case), [])
            if new and not self.running and not self.steps:
                self.note = "Got it. Next time I can do it like this."
                return await self.push()
            await self.remind()
        elif what == "open":
            if value in self.cases and not (self.case and self.case.id == value):
                await self.open(self.cases[value])
        elif self.case:
            if value == "tracker":
                nxt = [s.action for s in self.steps if s.action.endswith("_tracker")]
                value = nxt[0] if nxt else "update_tracker"
            await self.advance(value, human=True)

    def learn(self) -> bool:
        """The recruiter leaves this case. If they did it another way than forecast, remember how:
        one example is enough to recognise the next one like it. True if something is new."""
        c = self.case
        key = (c.id, c.turn) if c else ("", 0)
        if not c or not self.taught.get(key) or len(self.did) < 2:
            return False
        if not any(ACTIONS[a][2] or a.endswith("_tracker") for a in self.did):
            return False  # only looked around
        old, steps = self.learned.get(key), habit(self.did)
        if old and old.steps == steps:
            return False
        n = old.id if old else f"{LEARNED}{len(self.learned) + 1:02}"
        self.learned[key] = c.model_copy(update={"id": n, "steps": steps})
        self.log(f"forecast: learned {n} from {c.id}: {', '.join(steps)}")
        return True

    def is_due(self, case: Case) -> bool:
        return case.waiting_days >= FOLLOW_UP_DAYS

    async def remind(self) -> None:
        """An inbox is on screen and nothing else is going on: who has gone quiet?"""
        due = sorted(filter(self.is_due, self.cases.values()), key=lambda c: -c.waiting_days)
        if not due or self.running or self.thinking or self.steps or self.offering:
            return
        self.clear_state()
        await self.send({"type": "forecast:due", "people": [
            {"caseId": c.id, "name": c.applicant, "days": c.waiting_days} for c in due]})

    def new_people(self) -> list[Case]:
        """Whom the routine is for: new people from Excel, or, once we saw a round, everyone who
        is where that person was before it."""
        def fits(c: Case) -> bool:
            like = self.like
            if not like or like.person not in self.cases:
                return c.new
            return (c.channel == self.cases[like.person].channel and c.id not in self.ours
                    and (c.new, c.status) == (like.new, like.status)
                    and c.id not in self.routines.handled)

        new = [c for c in self.cases.values() if c.id not in self.no_text and fits(c)]
        return sorted(new, key=lambda c: c.id)  # as in the sheet

    def watch_routine(self) -> None:
        """The recruiter contacted a new person: the steps since the last one are how."""
        for c in self.cases.values():
            if c.contacted and c.id not in self.ours and c.id not in self.ways:
                here = [n for n, a in enumerate(self.trail) if a == c.contacted]
                cut = here[0] + 1 if here else 0
                # each step where it was done last: the page we came from is not a step
                steps = [a for a in dict.fromkeys(reversed(self.trail[:cut])) if a != c.contacted]
                self.ways[c.id] = [*reversed(steps), c.contacted]
                self.trail = self.trail[cut:]

    def by_hand(self) -> list[list[str]]:
        """How the recruiter contacted new people, only those like the latest one."""
        ways = list(self.ways.values())
        return [w for w in ways if w[-1] == ways[-1][-1]]

    def routine(self) -> list[str]:
        """The steps every one of the latest REPEATS had in common, in order. Empty: no routine."""
        ways = self.by_hand()[-REPEATS:]
        if len(ways) < REPEATS:
            return []
        return [a for a in ways[-1] if all(a in w for w in ways)]

    def way(self) -> list[str]:
        """The steps we would repeat for the others. Empty: none yet."""
        return self.like.steps if self.like else self.routine()

    def contact_by(self) -> str:
        """The one thing we can do for the others (T0030): contact new people, in one way. Empty:
        we know the steps, but the recruiter has to do them."""
        does = [a for a in self.way() if a in EFFECTS]
        able = len(does) == 1 and does[0] in CONTACT and (not self.like or self.like.new)
        return does[0] if able else ""

    async def offer_new(self, now: Case | None = None) -> None:
        """The recruiter did the same for REPEATS new people: offer to do the rest. Only an offer,
        nothing is written or sent yet. `now`: they are just looking this one up (T0033)."""
        new, steps = self.new_people(), self.way()
        if now is None:  # still the one they looked up when we offered?
            now = next((c for c in new if c.id == self.offer_for[0]), None)
        new = sorted(new, key=lambda c: now is None or c.id != now.id)[:SHOWN]
        if self.running or self.thinking:
            return
        if not new or not steps:
            if self.offering:
                await self.reset(keep_polling=True)
            return
        if self.grant and self.grant.conversation:
            return  # still handling a whole chat: do not drop it
        self.clear_state()
        # this round counts already: finishing it by hand is no reason to ask again
        self.offered, self.offering = len(self.by_hand()) + (now is not None), True
        self.offer_for = (now.id if now else "", [c.id for c in new])
        roles = fc.company()["roles"]
        await self.send({
            "type": "forecast:due",
            "pattern": {"count": self.offered, "again": self.trusted, "action": self.contact_by(),
                        **({"like": self.cases[self.like.person].applicant, "now": now.applicant}
                           if now and self.like else {}),
                        "steps": [step_label(a) for a in steps],
                        **({"frames": [self.shots.get(a, "") for a in steps]}
                           if any(a in self.shots for a in steps) else {})},
            "people": [{"caseId": c.id, "name": c.applicant, "days": 0,
                        "role": roles[c.role]["title"]} for c in new]})

    async def dismiss(self, msg: dict | None = None) -> None:
        """"Not now": quiet until the recruiter does it by hand again."""
        self.offering = False

    async def excel_yes(self, body: dict) -> None:
        """Pass the OK on. If that fails the change just keeps waiting, it is never lost."""
        try:
            await asyncio.to_thread(self.allow_excel, body)
        except Exception as err:
            self.log(f"excel: {err!r}")

    async def ask_excel(self) -> None:
        """Something changed on the site: may it go into the Excel file? Asked once per change."""
        if self.asking_excel:
            return await self.refresh_excel()
        wait = [p for p in self.excel.get("pending", [])
                if (p["case"], p.get("status", p["to"])) not in self.asked and self.left(p["case"])]
        now = asyncio.get_running_loop().time()
        since = {(p["case"], p.get("status", p["to"])): now for p in wait}
        self.open_since = since | {k: t for k, t in self.open_since.items() if k in since}
        if any(now - t < self.excel_wait_s for t in self.open_since.values()):
            return  # they may still fill it in themselves
        if not wait or self.running or self.thinking or self.offering:
            return
        if self.grant and self.grant.conversation:
            return
        if self.case and self.steps and any(p["case"] == self.case.id for p in wait):
            return  # in the middle of this one: ask when it is done
        self.asked |= {(p["case"], p.get("status", p["to"])) for p in wait}
        people = [self.cases[p["case"]] for p in wait if p["case"] in self.cases]
        if not people:
            return
        self.clear_state()
        self.batch, self.asking_excel, self.stopping = people, True, False
        self.runner = asyncio.ensure_future(self._run_excel(wait))

    def left(self, case: str) -> bool:
        """The recruiter is done with this person, so what is missing in Excel was forgotten."""
        c, r = self.cases.get(case), self.routines.now
        if not c or not c.contacted:
            return True  # only the site changed, there is nothing she would type
        idle = asyncio.get_running_loop().time() - self.active
        return bool(r.steps and r.person != case) or idle >= self.excel_idle_s

    async def refresh_excel(self) -> None:
        """She filled something in while the question was open: show what is left, or nothing."""
        if not self.ask:
            return
        ids = {c.id for c in self.batch}
        wait = [p for p in self.excel.get("pending", []) if p["case"] in ids]
        if not wait:
            await self.stop()
            return await self.reset(keep_polling=True)
        text = excel_text(wait)
        if text != self.ask["text"]:
            self.ask["text"] = self.ask["items"][0]["text"] = text
            await self.push()

    async def _question(self, title: str, sub: str, items: list[dict], **labels: str) -> bool:
        self.said = (title, sub)
        self.answer, self.approved = asyncio.Event(), False
        self.ask = {"id": uuid.uuid4().hex[:8], "text": items[0]["text"], "items": items, **labels}
        await self.push()
        await self.answer.wait()
        self.ask = None
        return self.approved and not self.stopping

    async def _run_excel(self, wait: list[dict]) -> None:
        self.said = ("", "")
        try:
            if not await self._question(
                    "Shall I update your Excel sheet?", "This is still missing there",
                    [{"action": "excel", "label": "Excel", "text": excel_text(wait)}],
                    yes="Yes, update it", no="Not now"):
                self.said = ("Excel stays as it is", "")
                return
            ids = [p["case"] for p in wait]
            self.said = ("Updating Excel…", "")
            await self.push()
            await asyncio.to_thread(self.allow_excel, {"cases": ids})
            for _ in range(20):  # say it is done only once the site says so
                await asyncio.sleep(0.5 if self.preview_s >= 1 else 0.01)
                got = (await asyncio.to_thread(self.fetch)).get("excel") or {}
                if not any(p["case"] in ids for p in got.get("pending", [])):
                    self.said = ("Excel is up to date", ", ".join(p["name"] for p in wait))
                    return
            self.said = ("Excel does not answer", "Is a cell being edited? I keep trying.")
        except Exception as err:
            self.log(f"excel: {err!r}")
            self.said = ("That did not work", "Please check the Excel sheet")
        finally:
            self.ask, self.runner, self.asking_excel = None, None, False
            await self.push()

    async def contact(self, msg: dict | None = None) -> None:
        """Yes to the offer, for the people on the card. The messages, also those in a connection
        request, are drafted first and asked about once, word for word."""
        shown = [str(i) for i in (msg or {}).get("caseIds", [])]
        self.spawn(self._contact(shown))

    async def _contact(self, shown: list[str]) -> None:
        action = self.contact_by()
        self.offering = True  # no other question while we look again
        await self.sync()
        people = [c for c in self.new_people() if c.id in shown]
        if not people or not action or self.running or self.thinking:
            self.offering = False
            return
        self.clear_state()
        self.grant = None
        connect = action == "send_connection"
        people = people[:BATCH]
        self.batch, self.thinking = people, True
        n = len(people)
        who = people[0].applicant.split()[0] if n == 1 else f"{n} new people"
        self.said = (f"Writing to {who}…", "Nothing is sent yet")
        await self.push()
        got = await asyncio.gather(
            *(asyncio.to_thread(self.write_first, c, connect) for c in people),
            return_exceptions=True)
        if self.batch is not people:
            return  # the recruiter opened someone meanwhile
        self.thinking = False
        texts = [(c, t) for c, t in zip(people, got, strict=True) if isinstance(t, str) and t]
        left = [c for c in people if c.id not in {d.id for d, _ in texts}]
        if left:
            self.no_text |= {c.id for c in left}
            self.note = f"No safe text for {', '.join(c.applicant for c in left)}, please write it"
        if not texts:
            self.said = ("Over to you", "")
            return await self.push()
        self.stopping = False
        self.runner = asyncio.ensure_future(self._run_batch(texts, connect))

    async def _run_batch(self, texts: list[tuple[Case, str]], connect: bool = False) -> None:
        """Asks first, then one person after the other, exactly `texts`. `connect`: each text goes
        out as the message of a connection request."""
        def action(c: Case) -> str:
            if connect:
                return "send_connection"
            return "reply_email" if c.channel == "email" else "reply_linkedin"

        def item(c: Case, text: str) -> dict:
            by = ("Connection request" if connect else
                  "Email" if action(c) == "reply_email" else "LinkedIn")
            return {"action": action(c), "label": f"{c.applicant} · {by}", "text": text}

        sent: list[str] = []
        failed = False
        try:
            ok = await self._question(
                "This is what I would send. OK?", "I also keep your Excel sheet up to date",
                [item(c, t) for c, t in texts])
            if ok:
                self.trusted = True
                await self.excel_yes({"auto": True})
            cua = ok and connect and self.connect_run
            by_cua = await self._by_cua(texts, item) if cua else None
            if by_cua is not None:
                sent, failed = by_cua
            for c, text in texts if ok and by_cua is None else ():
                now = self.cases.get(c.id)
                if self.stopping:
                    break
                if not now or not now.new or now.applicant != c.applicant:
                    continue  # the recruiter was faster, or took them off the list
                first = c.applicant.split()[0]
                self.said = (f"Connecting with {first}…" if connect else f"Writing to {first}…",
                             f"{len(sent) + 1} of {len(texts)}")
                self.preview = item(c, text)
                await self.push()
                end = asyncio.get_running_loop().time() + self.preview_s
                while not self.stopping and asyncio.get_running_loop().time() < end:
                    await asyncio.sleep(0.03)
                if self.stopping:
                    break
                self.doing = action(c)
                self.ours.add(c.id)
                self.agent_active(True)
                try:
                    await self.driver.do(self.doing, c, text, self._at)
                except AlreadyDone as err:
                    self.log(f"first contact: {err}, going on")
                sent.append(c.applicant)
                await asyncio.sleep(0.4)  # late browser events still count as ours
                self.doing = ""
                self.agent_active(False)
        except Stopped:
            pass
        except Exception as err:
            failed = True
            self.log(f"first contact failed: {err!r}")
        finally:
            if failed:
                self.note = "The last one did not work. Please check it before you go on."
            stopped = self.stopping
            self.doing, self.ask, self.point, self.preview = "", None, None, None
            self.agent_active(False)
            self.runner = None
            people = f"{len(sent)} {'person' if len(sent) == 1 else 'people'}"
            did = "I connected with" if connect else "I wrote to"
            self.said = ((f"{did} {people}", ", ".join(sent)) if sent
                         else ("Nothing sent", "They stay on your list"))
            await self.push()
        if sent and not stopped and not failed:
            await self.sync()
            if self.new_people():  # the next few, again with their own OK
                await asyncio.sleep(2)  # the result stays readable for a moment
                if not self.case:
                    await self.offer_new()

    async def _by_cua(self, texts: list[tuple[Case, str]], item: Callable) -> (
            tuple[list[str], bool] | None):
        """The approved connection requests by the computer-use agent, in the site and in Excel.
        (who was contacted, did something go wrong), or None: it could not even start, so the
        fixed way may do it."""
        people = {c.id: (c, t) for c, t in texts
                  if (now := self.cases.get(c.id)) and now.new and now.applicant == c.applicant}
        if not people or self.stopping:
            return [], False

        async def progress(p) -> None:
            if p.record_id in people:
                first = people[p.record_id][0].applicant.split()[0]
                at = list(people).index(p.record_id) + 1
                self.said = (f"Connecting with {first}…", f"{p.label} · {at} of {len(people)}")
                self.preview = item(*people[p.record_id])
            if p.screen_point:
                (x, y), (w, h) = p.screen_point, self.screen
                self.point = (x / w, y / h)
            await self.push()
            await self.excel_yes({"hold": EXCEL_HOLD_S})

        self.said = ("Opening the recruiting site and Excel…", "Please leave both windows to me")
        await self.push()
        self.doing = "send_connection"
        self.ours |= set(people)
        self.agent_active(True)
        sent: set[str] = set()
        await self.excel_yes({"hold": EXCEL_HOLD_S})
        try:
            run = self.connect_run([{"id": i, "name": c.applicant, "text": t}
                                    for i, (c, t) in people.items()], progress, ORIGIN)
            task = asyncio.ensure_future(run.execute())
            while not task.done():
                if self.stopping:
                    run.cancel()
                await asyncio.wait([task], timeout=0.1)
            report = task.result()
            sent = set(report.verified_ids)
            if not run.touched and not sent and not report.unknown_ids and not self.stopping:
                self.log(f"connect: CUA could not start, the fixed way does it: {report.summary}")
                return None
            for i in set(people) - sent:
                self.log(f"connect: {i} not confirmed: {report.summary}")
            return ([c.applicant for i, (c, _) in people.items() if i in sent],
                    not self.stopping and len(sent) < len(people))
        finally:
            self.ours -= set(people) - sent
            await self.excel_yes({"hold": 0})  # the sync fills in what is still missing
            await asyncio.sleep(0.4 if self.preview_s >= 1 else 0)  # late browser events are ours
            self.doing, self.preview, self.point = "", None, None
            self.agent_active(False)

    def batch_state(self) -> dict:
        status = ("thinking" if self.thinking else "ask" if self.ask else
                  "acting" if self.running else "finished")
        return {
            "type": "forecast:state", "caseId": f"new:{self.batch_id}", "name": "",
            "batch": True, "status": status, "situation": "", "opening": self.said[0],
            "offer": self.said[1], "did": [], "steps": [], "more": "", "note": self.note,
            "preview": self.preview, "ask": self.ask, "checks": [],
            "target": self.point and {"fx": self.point[0], "fy": self.point[1]},
        }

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
        self.learn()
        if self.grant and self.grant.case != case.id:
            self.grant = None  # an approval never outlives looking at someone else
        self.clear_state()
        self.case = self.current(case)
        self.did = self.history.setdefault((case.id, case.turn), [])
        await self.refresh()

    async def advance(self, action: str, human: bool = False) -> None:
        """One more step is done, by the human or by us."""
        if action in self.did:
            return  # looking at the calendar twice is not a new step
        self.did.append(action)
        if action == "open_cv" and self.case:
            self.cv_read.add(self.case.id)
            self.spawn(self.read_cv(self.case))
        self.note = ""
        expected = bool(self.steps) and self.steps[0].action == action
        if human and not expected and self.case:
            key = (self.case.id, self.case.turn)
            self.taught[key] = self.taught.get(key, 0) + 1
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
        # never the case itself: that would be the answer
        own = [c for (cid, _), c in self.learned.items() if cid != case.id]
        same = case.model_dump_json(exclude={"new", "notes", "contacted", "status"})
        key = (same, tuple(did), tuple((c.id, *c.steps) for c in own))
        task = self.cache.get(key)
        if task is None or (task.done() and (task.cancelled() or task.exception())):

            async def run() -> Forecast:
                async with self.slots:
                    args = (case, list(did), [*self.past, *own]) if own else (case, list(did))
                    return await asyncio.to_thread(self.predict, *args)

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
        if not case.message and not case.waiting_days:  # someone from Excel: nothing to read yet
            self.forecast, self.steps, self.thinking = None, [], False
            self.note = "Not contacted yet" if case.new else "Waiting for the first answer"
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
            self.note = ("I haven't seen a case like this yet. "
                         "Do it once yourself and I'll learn the steps.")
        await self.push()

    # ---- wire ----

    def sends(self) -> list[dict]:
        """Everything the steps left would send, word for word."""
        return [{"action": s.action, "label": s.label, "text": text}
                for s in self.steps if s.needs_ok and (text := self.text_for(s))]

    def plan_id(self) -> str:
        c = self.case
        plan = [c.id, c.turn, self.sends()] if c else []
        return hashlib.sha256(json.dumps(plan).encode()).hexdigest()[:12]

    def state(self) -> dict:
        if self.batch:
            return self.batch_state()
        case, f = self.case, self.forecast
        assert case
        offer = fc.offer([s.action for s in self.steps], bool(case.waiting_days))
        if f and f.like and offer:
            offer = f"{offer.rstrip('?')}, like you did for {f.like.split()[0]}?"
        status = ("ask" if self.ask else "acting" if self.running else
                  "thinking" if self.thinking else "ready" if self.steps else "finished")
        frames = [self.shots.get(s.action, "") for s in self.steps]
        return {
            "type": "forecast:state", "caseId": case.id, "name": case.applicant, "status": status,
            "situation": f.situation if f else "",
            "opening": f.opening if f else "",
            "offer": offer,
            "sends": self.sends(), "planId": self.plan_id(),
            "scope": "conversation" if self.grant and self.grant.conversation else "",
            "preview": self.preview,
            "did": [ACTIONS[a][0] for a in self.did],
            "steps": [{"action": s.action, "label": s.label, "detail": s.detail, "app": s.app,
                       "needsOk": s.needs_ok, "seen": s.seen, "of": s.of} for s in self.steps],
            "more": f.more if f and self.steps else "", "note": self.note,
            "checks": self.shown_checks(),
            "ask": self.ask,
            "target": self.point and {"fx": self.point[0], "fy": self.point[1]},
            **({"frames": frames} if any(frames) else {}),  # a shot per step, "" = none
        }

    async def push(self) -> None:
        if self.case or self.batch:
            await self.send(self.state())

    async def reset(self, keep_polling: bool = False) -> None:
        if self.poller and not keep_polling:
            self.poller.cancel()
            self.poller = None
        await self.stop()
        self.grant = None
        self.clear_state()
        await self.send({"type": "forecast:clear"})

    # ---- doing it ----

    @property
    def running(self) -> bool:
        return self.runner is not None and not self.runner.done()

    async def finish(self, msg: dict | None = None) -> None:
        if self.case and self.steps and not self.running and not self.thinking:
            if msg and msg.get("planId") == self.plan_id():  # they saw exactly these texts
                self.allow(self.sends(), conversation=msg.get("scope") == "conversation")
            self.stopping = False
            self.runner = asyncio.ensure_future(self._run(self.case))

    def allow(self, items: list[dict], conversation: bool = False) -> None:
        c = self.case
        assert c
        if not self.grant or self.grant.case != c.id:
            self.grant = Grant(c.id, c.turn)
        if conversation:  # a new OK also starts the count of rounds again
            self.grant.conversation = True
        if self.grant.turn != c.turn:
            self.grant.turn, self.grant.texts = c.turn, set()
        self.grant.texts |= {(i["action"], i["text"]) for i in items}

    async def ok(self, msg: dict) -> None:
        if self.ask and msg.get("askId") == self.ask["id"]:
            if not self.batch:  # a batch sends exactly what was asked, it needs no grant
                self.allow(self.ask["items"])
            self.approved = True
            self.answer.set()

    async def stop(self, msg: dict | None = None) -> None:
        if msg is not None:  # the recruiter said stop: no approval is left
            self.grant = None
        if not self.running:
            if msg is not None:
                await self.push()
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
            "create_invite": f.slot,
            "send_connection": bare_request(case),
        }.get(step.action, step.detail)

    async def _approved(self) -> bool:
        """One question for everything that is left to send."""
        self.answer, self.approved = asyncio.Event(), False
        items = self.sends()
        self.ask = {"id": uuid.uuid4().hex[:8], "text": items[0]["text"], "items": items}
        await self.push()
        try:
            await self.answer.wait()
        finally:
            self.ask = None
        return self.approved and not self.stopping

    async def _shown(self, step: Step, text: str) -> bool:
        """The text is in the notch for a moment, so the recruiter sees it and can stop it.
        False if they stopped, or did something themselves meanwhile."""
        self.preview = {"action": step.action, "label": step.label, "text": text}
        await self.push()
        end = asyncio.get_running_loop().time() + self.preview_s
        while asyncio.get_running_loop().time() < end:
            if self.stopping or self.thinking or not self.steps or self.steps[0] is not step:
                return False
            await asyncio.sleep(0.03)
        return True

    def answered(self, case: Case) -> bool:
        return case.id in self.cases and self.cases[case.id].turn > case.turn

    async def _run(self, case: Case) -> None:
        self.log(f"forecast: finishing {case.id} from step {len(self.did) + 1}")
        try:
            while self.steps and not self.stopping and self.case is case:
                if self.thinking:  # the recruiter did a step: wait for the new forecast
                    await asyncio.sleep(0.03)
                    continue
                step = self.steps[0]
                text = self.text_for(step)
                self.preview = None
                if step.needs_ok:
                    if not text:
                        self.note = "I have no safe text for this one. Please write it yourself."
                        break
                    if self.answered(case):
                        break  # written before the newest message: read that first
                    if case.id in self.cases and self.cases[case.id].busy != case.busy:
                        self.note = "Someone else just took a slot. Let me plan again."
                        break  # the next sync forecasts with the slots that are left
                    if not (self.grant and self.grant.covers(case, step.action, text)):
                        before = len(self.did)
                        if not await self._approved() and len(self.did) == before:
                            break  # stopped
                        continue  # approved, or the human did a step: look again
                    if not await self._shown(step, text):
                        continue
                self.doing = step.action
                self.agent_active(True)
                await self.push()
                again = False
                try:
                    await self.driver.do(step.action, case, text, self._at)
                    if step.action.endswith("_tracker"):  # this step was on the approved card
                        await self.excel_yes({"cases": [case.id]})
                except AlreadyDone as err:  # sent before we looked: a done step, not a failed one
                    self.log(f"forecast: {err}, going on")
                    again = True
                await asyncio.sleep(0.4)  # late browser events still count as ours
                self.doing = ""
                self.agent_active(False)
                await self.advance(step.action)
                if again:
                    self.note = "Was already sent earlier, not sent again."
        except Stopped:
            pass
        except Exception as err:
            self.log(f"forecast: step failed: {err!r}")
            self.grant = None  # something is off: nothing more goes out without a new OK
            step_label = self.steps[0].label if self.steps else "That step"
            self.note = f"“{step_label}” did not work. Please check it before you go on."
        finally:
            self.doing, self.ask, self.point, self.preview = "", None, None, None
            self.agent_active(False)
            self.runner = None
            await self.push()

    async def _at(self, point: tuple[float, float]) -> None:
        if self.stopping:
            raise Stopped
        self.point = point
        await self.push()


class WorkspaceDriver:
    """Works in the recruiting workspace in the demo Chrome (CDP) the way a person would: stays on
    the page when it is already the right one, types, and looks at a page before going on. Returns
    only once the page itself shows the result."""

    def __init__(self, cdp_url: str = "http://127.0.0.1:9222", pace_s: float = 0.7) -> None:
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
            for p in pages:  # two tabs open: the one the recruiter is looking at
                if await p.evaluate("document.visibilityState") == "visible":
                    page = p
                    break
            page.set_default_timeout(5000)
            await self._do(page, action, case, text, at)
            # leaving the context manager only disconnects: Chrome stays open

    async def _do(self, page, action: str, case: Case, text: str, at) -> None:
        async def pause(beats: float = 1.0) -> None:
            await asyncio.sleep(self.pace_s * beats * random.uniform(0.7, 1.3))

        async def click(testid: str) -> None:
            el = page.get_by_test_id(testid).first
            await el.scroll_into_view_if_needed()
            where = await el.evaluate(_POINT)
            await at(where)
            await pause()
            await at(where)  # last chance for Stop
            await el.click()
            await page.wait_for_load_state()

        async def fill(testid: str, value: str) -> None:
            el = page.get_by_test_id(testid).first
            await at(await el.evaluate(_POINT))
            if await el.evaluate("e => e.tagName") == "INPUT":
                value = " ".join(value.split())  # Enter in a one-line field would submit the form
            await el.fill("")
            per_key = min(0.03, 3 * self.pace_s / max(1, len(value)))  # a long text types faster
            await el.press_sequentially(value, delay=per_key * 1000, timeout=20000)
            if await el.input_value() != value:  # exactly the approved text, whatever happened
                await el.fill(value)
            await pause(0.6)

        async def choose(testid: str, value: str) -> None:
            el = page.get_by_test_id(testid).first
            await at(await el.evaluate(_POINT))
            await pause()
            await el.select_option(value)

        def here() -> str:
            return urlsplit(page.url).path.rstrip("/") or "/messages"

        async def go(name: str, item: str = "") -> None:
            """To a section, or on to an item in it, with only the clicks that are needed."""
            target = f"/{name}/{i}" if item else f"/{name}"
            if item == f"role-{case.role}":
                target = f"/roles/{case.role}"
            if here() == target:
                await page.reload()  # already there: just make sure nothing on it is old
                return
            if here() != f"/{name}":
                await click(f"nav-{name}")
            if item:
                await click(item)

        async def find_person() -> None:
            await go("people")
            await fill("people-search", case.applicant)
            await click("people-search-submit")

        i = case.id
        if action == "open_cv":
            if here() != f"/mail/{i}/cv":
                await go("mail", f"open-{i}")
                await click(f"cv-{i}")
            await page.get_by_test_id("cv-text").wait_for()
            return await pause(2)
        if action == "open_role":
            await go("roles", f"role-{case.role}")
            await page.wait_for_url(re.compile(rf"/roles/{case.role}$"))
            return await pause(1.5)
        if action == "check_calendar":
            await go("calendar")
            await page.wait_for_url(re.compile(r"/calendar$"))
            return await pause(1.5)
        if action == "search_profile":
            await find_person()
            return await page.get_by_test_id(f"person-{i}").wait_for()
        if action == "view_profile":
            if not await page.get_by_test_id(f"person-{i}").count():
                await find_person()
            await click(f"person-{i}")
            await page.wait_for_url(re.compile(rf"/people/{i}$"))
            return await pause(1.5)

        if action == "send_connection":
            if urlsplit(page.url).path != f"/people/{i}":
                await find_person()
                await click(f"person-{i}")
            if text != bare_request(case):
                await fill("connect-message", text)
            elif await page.get_by_test_id("connect-message").input_value():
                raise RuntimeError("there is a message in the box that nobody approved")
            button = "connect-button"
        elif action in WRITES_TO_APPLICANT:
            await go("mail" if action == "reply_email" else "messages", f"open-{i}")
            await fill("reply-input", text)
            button = "reply-send"
        elif action in ("create_invite", "set_reminder"):
            await go("calendar")
            if action == "create_invite":
                await choose("invite-applicant", i)
                await choose("invite-slot", text)
                button = "invite-send"
            else:
                await choose("reminder-applicant", i)
                await fill("reminder-note", text)
                button = "reminder-save"
        elif action in ("add_to_tracker", "update_tracker"):
            await go("applicants")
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
            raise AlreadyDone(f"{action} was already sent to {i}")  # never twice
        await click(button)
        await mark.wait_for()


# the element's centre as a fraction of the screen, for the marble
_POINT = """el => { const r = el.getBoundingClientRect();
  const x = window.screenX + (window.outerWidth - window.innerWidth) / 2 + r.x + r.width / 2;
  const y = window.screenY + (window.outerHeight - window.innerHeight) + r.y + r.height / 2;
  return [x / screen.width, y / screen.height]; }"""
