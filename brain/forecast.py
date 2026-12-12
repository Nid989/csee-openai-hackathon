"""Forecast: predict the recruiter's next steps, several ahead, for one applicant (T0030).

    uv run python -m brain.forecast A01                        # from the incoming message
    uv run python -m brain.forecast A01 --done check_calendar  # re-forecast after a step

The model reads the message and says which past cases are the same situation and what comes next.
Code decides what is shown: unknown actions are dropped, every step gets its support counted from
what the recruiter really did in those cases, the forecast is cut at the first weak step, and
steps other people can see are marked `needs_ok`. Nothing here acts; it only predicts.
"""

import argparse
import json
import textwrap
from pathlib import Path

from pydantic import BaseModel, Field

from ai.guard import MAX_VALUE, UNTRUSTED_RULE, check_draft, wrap_untrusted
from ai.llm import ask_json, observe

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "demo" / "hr"
PROMPT = ROOT / "ai" / "prompts" / "forecast.md"
MIN_SUPPORT = 0.5  # shown only if more than half of the similar cases went this way
CV_CLOSED = "(attached, not opened yet)"
MAX_STEPS = 6
FOLLOW_UP_DAYS = 5  # no answer for this long: time for a friendly nudge

# action -> (label, app, visible to others)
ACTIONS: dict[str, tuple[str, str, bool]] = {
    "open_cv": ("Open the CV", "mail", False),
    "open_role": ("Check the role facts", "sheet", False),
    "check_calendar": ("Check the calendar", "calendar", False),
    "search_profile": ("Search on LinkedIn", "linkedin", False),
    "view_profile": ("Open the LinkedIn profile", "linkedin", False),
    "send_connection": ("Send a connection request", "linkedin", True),
    "reply_linkedin": ("Reply on LinkedIn", "linkedin", True),
    "reply_email": ("Reply by email", "mail", True),
    "create_invite": ("Send the calendar invite", "calendar", True),
    "add_to_tracker": ("Add to the applicant sheet", "sheet", False),
    "update_tracker": ("Update the applicant sheet", "sheet", False),
    "set_reminder": ("Set a reminder", "calendar", False),
}
WRITES_TO_APPLICANT = {"reply_linkedin", "reply_email"}
LEARNED = "L"  # ids of cases Marble learned by watching start with this, the old ones with "H"
OWN_WAY = ("Past cases whose id starts with L are what this recruiter did today. "
           "If one of them is the same situation, follow it and list it first.\n")


class Case(BaseModel):
    id: str
    applicant: str
    current_company: str
    role: str
    channel: str
    message: str
    thread: list[str] = Field(default_factory=list)
    cv: str = ""
    steps: list[str] = Field(default_factory=list)  # what the recruiter really did
    turn: int = 0  # how often the applicant has answered since the case started
    cv_read: bool = False  # the recruiter opened the CV in an earlier turn
    waiting_days: int = 0  # days since the recruiter wrote last, without an answer
    new: bool = False  # added in Excel, nobody has written to them yet
    notes: str = ""  # the recruiter's own notes from Excel
    status: str = ""  # as in the applicant sheet
    contacted: str = ""  # someone from Excel: the action they were first contacted with
    busy: list[str] = Field(default_factory=list)  # calendar slots that other applicants have


NOT_FOR_MODEL = {"turn", "cv_read", "new", "notes", "contacted", "status", "busy"}


class RawStep(BaseModel):
    action: str
    detail: str


class RawForecast(BaseModel):  # what the model returns
    situation: str
    similar_cases: list[str]
    steps: list[RawStep]
    draft: str
    slot: str
    opening: str  # last: written first, it made the choice of similar cases worse


class Step(BaseModel):
    action: str
    label: str
    app: str
    detail: str
    needs_ok: bool
    seen: int  # similar past cases that went on like this
    of: int


class Forecast(BaseModel):
    case_id: str
    situation: str
    opening: str = ""  # the news in one spoken sentence
    like: str = ""  # the applicant this was learned from, if it was learned today
    similar_cases: list[str]
    steps: list[Step]
    cut: list[str] = Field(default_factory=list)  # predicted, but too weak to show
    draft: str = ""
    draft_problem: str = ""  # why the draft was withheld
    slot: str = ""  # the calendar slot the applicant picked
    more: str = ""  # why the forecast stops early


def load(name: str) -> list[Case]:
    lines = (DATA / f"{name}.jsonl").read_text().splitlines()
    return [Case.model_validate_json(line) for line in lines if line.strip()]


def company() -> dict:
    return json.loads((DATA / "company.json").read_text())


def support(path: list[str], similar: list[Case]) -> int:
    """How many similar cases did these steps in this order, ending with the same action.
    A step the case never had (a look-up in between) does not count against it."""
    return sum(
        path[-1] in c.steps
        and c.steps[: len(own := [a for a in path if a in c.steps])] == own
        for c in similar
    )


def offer(actions: list[str], nudge: bool = False) -> str:
    """What Marble offers to do. Written by code from the steps that are really left, so it never
    promises a step that was cut."""
    if not actions:
        return ""
    if "open_cv" in actions:
        return "Shall I open the CV first?"
    if "create_invite" in actions:
        return "Shall I set it up?"
    write = next((i for i, a in enumerate(actions) if a in WRITES_TO_APPLICANT), None)
    if write is not None:
        if nudge:
            return "Shall I write a short nudge?"
        times = "check_calendar" in actions[:write]
        return "Shall I suggest some times?" if times else "Shall I answer?"
    if "send_connection" in actions:
        return "Shall I get in touch?"
    return "Shall I take care of the rest?"


def cv_unread(case: Case, done: list[str]) -> bool:
    return bool(case.cv) and "open_cv" not in done and not case.cv_read


def for_model(case: Case) -> dict:
    out = case.model_dump(exclude=NOT_FOR_MODEL)
    if not case.waiting_days:
        del out["waiting_days"]
    return out


def free_slots(case: Case) -> list[str]:
    return [s for s in company()["free_slots"] if s not in case.busy]


def slots_for(case: Case) -> str:
    """The slots for the prompt. Same text until one is booked: cached answers stay valid."""
    free = free_slots(case)
    taken = [s for s in company()["free_slots"] if s not in free]
    if not taken:
        return ", ".join(free)
    say = "offer the free slots instead" if free else "say that Lea will send new times"
    return (f"{', '.join(free) or 'none'}\nAlready booked by someone else: {', '.join(taken)}. "
            "Never offer or confirm a booked slot. If the applicant picks a booked one, say it "
            f"has just been taken and {say}: no calendar invite, and the same situation is then a "
            "past case where the applicant wants a call and Lea offers times.")


def whole(text: str) -> str | list[str]:
    """Long text (a pasted CV) in pieces: the guard cuts every single value at MAX_VALUE."""
    return text if len(text) <= MAX_VALUE else textwrap.wrap(text, MAX_VALUE - 20)


def check(raw: RawForecast, case: Case, done: list[str], past: list[Case]) -> Forecast:
    """Code's verdict on the model's prediction."""
    by_id = {c.id: c for c in past}
    similar = [by_id[i] for i in dict.fromkeys(raw.similar_cases) if i in by_id][:3]
    # what this recruiter did today counts more than the old cases
    similar = [c for c in similar if c.id.startswith(LEARNED)] or similar
    like = similar[0].applicant if similar and similar[0].id.startswith(LEARNED) else ""
    unread = cv_unread(case, done) and not case.thread  # later the conversation decides
    if unread:  # nobody knows yet what the CV says: count every application, whatever came of it
        similar, like = [c for c in past if c.cv], ""
    if case.busy and all(s.action != "create_invite" for s in raw.steps):
        # the slot they want may be gone: then it goes like the past cases, only without the invite,
        # and the answer goes out on this applicant's channel
        reply = "reply_email" if case.channel == "email" else "reply_linkedin"
        similar = [c.model_copy(update={"steps": [reply if a in WRITES_TO_APPLICANT else a
                                                  for a in c.steps if a != "create_invite"]})
                   for c in similar]
    steps: list[Step] = []
    cut: list[str] = []
    path = list(done)
    for s in raw.steps[:MAX_STEPS]:
        path.append(s.action)
        seen = support(path, similar)
        no_slot = s.action == "create_invite" and case.busy and raw.slot not in free_slots(case)
        weak = not similar or seen / len(similar) <= MIN_SUPPORT
        if cut or no_slot or weak or s.action not in ACTIONS:
            cut.append(s.action)
            continue
        label, app, visible = ACTIONS[s.action]
        steps.append(Step(action=s.action, label=label, app=app, detail=s.detail[:120],
                          needs_ok=visible, seen=seen, of=len(similar)))
    draft = problem = ""
    if any(s.action in WRITES_TO_APPLICANT for s in steps):
        fields = {"Name": case.applicant, "Company": case.current_company}
        ok, problem = check_draft(raw.draft, fields)
        draft = raw.draft if ok else ""
    slot = raw.slot if raw.slot in free_slots(case) else ""
    if not any(s.action == "create_invite" for s in steps):
        slot = ""
    more = ""
    if cut and steps:
        more = "Then it depends on the CV" if unread else "After that I'm not sure yet"
    opening = " ".join(raw.opening.split())[:90]
    if not check_draft(opening, {"Name": case.applicant, "Company": case.current_company})[0]:
        opening = ""  # the card falls back to the situation
    return Forecast(case_id=case.id, situation=raw.situation[:120], opening=opening,
                    like=like if steps else "",
                    similar_cases=[c.id for c in similar], steps=steps, cut=cut,
                    draft=draft, draft_problem=problem, slot=slot, more=more)


def build_prompt(case: Case, done: list[str], past: list[Case]) -> str:
    info = company()
    # never `case.steps`: for an open case that is the answer
    current = {**for_model(case), "done_steps": done}
    del current["steps"]
    current["message"] = whole(case.message)
    current["cv"] = whole(case.cv)
    if cv_unread(case, done):
        current["cv"] = CV_CLOSED  # the model sees the CV only after the recruiter opened it
    values = {
        "actions": ", ".join(ACTIONS),
        "slots": slots_for(case),
        "role": json.dumps(info["roles"][case.role], ensure_ascii=False),
        "past": (OWN_WAY if any(c.id.startswith(LEARNED) for c in past) else "")
        + wrap_untrusted([for_model(c) for c in past]),
        "case": wrap_untrusted(current),
    }
    text = PROMPT.read_text()
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


@observe(name="forecast-steps")
def predict(case: Case, done: list[str] | None = None, past: list[Case] | None = None) -> Forecast:
    done = done or []
    past = load("past_cases") if past is None else past
    raw = ask_json(build_prompt(case, done, past), RawForecast, system=UNTRUSTED_RULE)
    return check(raw, case, done, past)


def show(case: Case, fc: Forecast) -> str:
    ask = offer([s.action for s in fc.steps], bool(case.waiting_days))
    out = [f'{case.applicant}: "{case.message}"', f"Situation: {fc.situation}",
           f"Marble: {fc.opening} {ask}", ""]
    for i, s in enumerate(fc.steps, 1):
        ok = "  [needs your OK]" if s.needs_ok else ""
        out.append(f"  {i}. {s.label}: {s.detail}  (seen {s.seen} of {s.of}){ok}")
    if not fc.steps:
        out.append("  No forecast: this does not look like a past case.")
    if fc.more:
        out.append(f"  … {fc.more}")
    if fc.draft or fc.draft_problem:
        out += ["", f"Draft: {fc.draft or 'withheld, ' + fc.draft_problem}"]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id")
    ap.add_argument("--done", nargs="*", default=[], choices=list(ACTIONS))
    args = ap.parse_args()
    case = next((c for c in load("open_cases") if c.id == args.case_id), None)
    if case is None:
        ap.error(f"no open case {args.case_id}")
    print(show(case, predict(case, args.done)))


if __name__ == "__main__":
    main()
