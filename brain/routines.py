"""Finds a routine by itself (T0033): nothing here knows a workflow. Plain code, no LLM.

A round is what the recruiter does for one person. A round that achieved something is remembered.
When a later round starts like exactly one remembered routine, that is the moment to offer help.

    r = Routines(does_something)
    r.begin("copy:Name"); r.add("search_profile:Name"); r.add("view_profile"); ...
    hit = r.match()      # the routine this round follows, with the person it was learned from
"""

from collections.abc import Callable
from dataclasses import dataclass, field

MIN_START = 2  # so many equal steps before we speak: one alone (a copied name) says nothing


@dataclass
class Round:
    steps: list[str] = field(default_factory=list)
    person: str = ""
    status: str = ""  # of the person before the round, so we can find others like them
    new: bool = False
    said: bool = False  # offered already


class Routines:
    def __init__(self, does_something: Callable[[str], bool]) -> None:
        self.does_something = does_something
        self.known: dict[tuple[str, ...], Round] = {}  # steps -> the latest round, oldest first
        self.now = Round()
        self.handled: set[str] = set()  # people whose round is complete

    def begin(self, step: str) -> None:
        """The next person: what we saw so far was a whole round, or nothing."""
        self.finish()
        self.now = Round([step])

    def finish(self) -> None:
        r = self.now
        if r.person and len(r.steps) > MIN_START and any(map(self.does_something, r.steps)):
            self.known.pop(tuple(r.steps), None)
            self.known[tuple(r.steps)] = r
            self.handled.add(r.person)
        self.now = Round()

    def add(self, step: str) -> None:
        if self.now.steps and step not in self.now.steps:  # going back to a page is no new step
            self.now.steps.append(step)

    def match(self) -> Round | None:
        """The one routine this round follows. With several it waits for the step that tells them
        apart; if one only goes on longer than the other, the latest counts."""
        n = len(self.now.steps)
        if n < MIN_START or not self.now.person or any(map(self.does_something, self.now.steps)):
            return None
        fits = [r for s, r in self.known.items() if len(s) > n and s[:n] == tuple(self.now.steps)]
        if not fits:
            return None
        short = min(fits, key=lambda r: len(r.steps)).steps
        return fits[-1] if all(r.steps[:len(short)] == short for r in fits) else None
