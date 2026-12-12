"""L4: decide(state) -> quiet | offer. Plain code, the LLM never decides when to speak (§6.1).

Detection is brain/mining.py (routine rules 2, 3, 5), 0 LLM calls:
    sessionize -> prefixspan -> extract_params -> rank -> to_candidate      (discovery)
    match_prefix(first 2-3 steps of the live session, saved trigger_prefix)  (recall)

w = Watcher(skills=store.load_all, suppressed=store.is_suppressed)
w.ingest(obs)                      # every in-scope observation
w.snapshot = source.snapshot()     # latest sheet snapshot (headers, records, status)
d = w.tick(now_ms)                 # Decision(action="offer"|"quiet", reason, candidate, routine)
"""

import contextlib
import os
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

from brain.mining import (
    NOISE_KINDS,
    RoutineCandidate,
    Session,
    _eligible_records,
    match_prefix,
    prefixspan,
    rank,
    sessionize,
    to_candidate,
)
from brain.schema import Candidate, Sop
from brain.skills import tied_skills
from sensor.schema import Observation, SourceSnapshot


def _env_ms(name: str, default_s: float) -> int:
    try:
        return int(float(os.getenv(name, default_s)) * 1000)
    except ValueError:
        return int(default_s * 1000)


MUTE_MS = _env_ms("PET_MUTE_S", 5 * 60)  # "Not now" without a pick: quiet for 5 min
MUTE_CHOICES_MIN = (1, 2, 5)  # what the pet's "Not now" offers
SESSION_GAP_MS = 30_000
MAX_SESSIONS = 8  # mine only the recent past: PrefixSpan stays cheap on every new event
MAX_TOKENS = 80
TRIGGER_LEN = 3  # recall offers after the first 2-3 steps of a saved routine
VERIFIED = "|outcome|outcome:verified"


@dataclass
class Decision:
    action: str  # "offer" | "quiet"
    reason: str
    candidate: Candidate | None = None
    key: str | None = None  # routine key, for Not now / Never
    routine: RoutineCandidate | None = None  # the mined pattern (discovery)
    sessions: list[Session] = field(default_factory=list)
    recall_steps: int | None = None  # live steps seen when the saved routine's prefix matched


def session_record(s: Session) -> str | None:
    """The record a session worked on: the first record_id it touched."""
    for o in s.observations:
        rid = (o.record_ref or {}).get("record_id")
        if rid:
            return str(rid)
    return None


def routine_verdict(rc: RoutineCandidate, sessions: list[Session]) -> str | None:
    """Why a mined pattern is not a routine worth offering (None = it is one). A routine finished
    with a verified outcome, moved a sheet value (a parameter bound to a column) and was done for
    >= 2 different records."""
    if not any(t.endswith(VERIFIED) for t in rc.tokens):
        return "no verified outcome at the end"
    if not any(p.field for p in rc.params):
        return "no value taken from the sheet"
    records = {session_record(sessions[i]) for i in rc.session_indices}
    records.discard(None)
    if len(records) < 2:
        return f"done for {len(records)} record(s), needs 2"
    return None


def is_routine(rc: RoutineCandidate, sessions: list[Session]) -> bool:
    return routine_verdict(rc, sessions) is None


def eligible(
    snapshot: SourceSnapshot | None,
    exclude: set[str],
    status_field: str | None = None,
    status_value: str | None = None,
) -> list[str]:
    """Records still to do. T0025: a workflow with its own status column (CRM) reads only that."""
    return _eligible_records(snapshot, exclude, status_field, status_value)


class Watcher:
    def __init__(
        self,
        skills: Callable[[], list[Sop]] = list,
        suppressed: Callable[[str], bool] = lambda _k: False,
        tiebreak: Callable[[list[str], list[Sop]], Sop | None] | None = None,
        background_tiebreak: bool = False,
    ) -> None:
        self.observations: list[Observation] = []
        self.snapshot: SourceSnapshot | None = None
        self.skills = skills
        self.suppressed = suppressed
        self.tiebreak = tiebreak  # 2+ skills tie on the live prefix: one or None (pick_skill)
        self._ties: dict[tuple, Sop | Future | None] = {}
        # live brain: the tie-break (a Decisions API call) runs in a worker thread, so tick() never
        # blocks the event loop; the tie stays quiet until the answer is in
        self._pool = ThreadPoolExecutor(max_workers=1) if background_tiebreak else None
        self.muted_until: dict[str, int] = {}
        self.busy = False  # an offer, preflight or run is open: stay quiet
        # Called with (sessions, patterns, ranked_all, kept) whenever mining ran on new events:
        # the decisions, for the Langfuse mining trace (brain/mining_trace.py). Must be cheap.
        self.on_mined: Callable[..., None] | None = None
        self._mined_for: tuple | None = None
        self._mined: tuple[list[Session], list[RoutineCandidate]] = ([], [])

    def ingest(self, obs: Observation) -> None:
        if obs.actor == "human":
            self.observations.append(obs)

    def reset(self) -> None:
        """Forget the rounds seen so far (after a run or a decision), keep mutes."""
        self.observations = []

    def clear_mutes(self) -> None:
        """demo:restart: forget mutes (not "never", which is saved)."""
        self.muted_until.clear()

    def mute(self, key: str, now_ms: int, minutes: float | None = None) -> int:
        """"Not now": quiet for the minutes the user picked (1, 2 or 5), else MUTE_MS."""
        ms = int(minutes * 60_000) if minutes and minutes > 0 else MUTE_MS
        self.muted_until[key] = now_ms + ms
        return self.muted_until[key]

    # ---- mining (cached per new event) ------------------------------------------------------

    def mine(self) -> tuple[list[Session], list[RoutineCandidate]]:
        """Sessions and ranked routines (best first) over the recent sessions."""
        obs = self.observations
        stamp = (len(obs), obs[-1].id if obs else None)
        if stamp == self._mined_for:
            return self._mined
        sessions = sessionize(obs, gap_ms=SESSION_GAP_MS)[-MAX_SESSIONS:]
        sessions = [_tail(s) for s in sessions]
        ranked: list[RoutineCandidate] = []
        if len(sessions) >= 2:
            patterns = prefixspan([s.tokens for s in sessions], min_support=2, min_len=3)
            ranked_all = rank(patterns, sessions)
            ranked = [rc for rc in ranked_all if is_routine(rc, sessions)]
            if self.on_mined:
                with contextlib.suppress(Exception):
                    self.on_mined(sessions, patterns, ranked_all, ranked)
        self._mined_for, self._mined = stamp, (sessions, ranked)
        return self._mined

    def _seen_records(self) -> set[str]:
        """Records the human worked on. Noise does not count: after typing Status + Return,
        Excel selects the next row, which the human has not started."""
        return {str(o.record_ref["record_id"]) for o in self.observations
                if o.kind not in NOISE_KINDS and o.record_ref and o.record_ref.get("record_id")}

    def _recall(self, sessions: list[Session]) -> tuple[Candidate, int] | None:
        """The live session started like exactly one saved skill (its first 2-3 steps)."""
        snap = self.snapshot
        if not sessions or not snap:
            return None
        columns = {c.strip().lower() for c in snap.columns}
        skills = [s for s in self.skills() if len(s.trigger_prefix) >= 2
                  and {c.lower() for c in s.required_columns} <= columns]
        if not skills:
            return None
        live = sessions[-1].tokens
        for n in range(2, len(live) + 1):
            m = match_prefix(live[:n], skills, k_min=2, k_max=TRIGGER_LEN)
            if m is not None:
                sop: Sop = m.routine  # type: ignore[assignment]
                matched_len = m.matched_len
            else:  # a tie stays quiet unless the tie-break (one cached decide call) is confident
                # T0025: skills that differ in a later first step (Leads → CRM vs outreach both
                # start with the sheet copy) are told apart by the next live step, not the LLM
                tied, _k = tied_skills(live[:n], skills, k_min=2, k_max=TRIGGER_LEN)
                if len({tuple(s.trigger_prefix) for s in tied}) > 1:
                    continue
                sop, matched_len = self._break_tie(live[:n], skills)  # type: ignore[assignment]
                if sop is None:
                    continue
            remaining = eligible(snap, self._seen_records(), sop.status_field, sop.status_value)
            if not remaining:
                return None
            cand = Candidate(
                id=f"recall-{sop.id}",
                confidence=1.0,
                repetitions=1,
                signature=list(live[:n]),
                evidence_instance_ids=[sessions[-1].id],
                params=sop.params,
                remaining_entities=remaining,
                matched_skill_id=sop.id,
                match_score=round(matched_len / len(sop.trigger_prefix), 3),
                workflow_key=sop.workflow_key,  # T0025
                workflow_name=sop.workflow_name,
                status_field=sop.status_field,
                status_value=sop.status_value,
            )
            return cand, n
        return None

    def _break_tie(self, live: list[str], skills: list[Sop]) -> tuple[Sop | None, int]:
        tied, k = tied_skills(live, skills, k_min=2, k_max=TRIGGER_LEN)
        if not tied or self.tiebreak is None:
            return None, 0
        key = (tuple(s.id for s in tied), tuple(live[-k:]))
        if key not in self._ties:  # also caches "no answer": a tick runs 4x a second
            if self._pool is not None:
                self._ties[key] = self._pool.submit(self.tiebreak, live[-k:], tied)
            else:
                self._ties[key] = self.tiebreak(live[-k:], tied)
        got = self._ties[key]
        if isinstance(got, Future):
            if not got.done():
                return None, 0
            try:
                got = got.result()
            except Exception:
                got = None
            self._ties[key] = got
        return got, k

    def _discover(self, sessions, ranked) -> tuple[Candidate, RoutineCandidate] | None:
        if not ranked:
            return None
        # T0025: the routine whose latest round is the most recent (the one just done twice);
        # on a tie the score order of `ranked` wins (max keeps the first)
        rc = max(ranked, key=lambda r: max(r.session_indices, default=-1))
        cand = to_candidate(rc, self.snapshot, sessions)
        remaining = eligible(self.snapshot, self._seen_records(), cand.status_field,
                             cand.status_value)
        if len(remaining) < 2:
            return None
        return cand.model_copy(update={"remaining_entities": remaining}), rc

    # ---- gate --------------------------------------------------------------------------------

    def tick(self, now_ms: int) -> Decision:
        if self.busy:
            return Decision("quiet", "busy")
        sessions, ranked = self.mine()
        routine: RoutineCandidate | None = None
        steps: int | None = None
        found = self._recall(sessions)
        if found:
            cand, steps = found
            key = cand.workflow_key or cand.matched_skill_id  # T0025: mute/never by workflow
        else:
            disc = self._discover(sessions, ranked)
            if not disc:
                return Decision("quiet", "no routine", sessions=sessions)
            cand, routine = disc
            key = cand.workflow_key or routine.key

        def quiet(reason: str) -> Decision:
            return Decision("quiet", reason, cand, key, routine, sessions, steps)

        skill = cand.matched_skill_id
        if self.suppressed(key) or (skill and self.suppressed(skill)):
            return quiet("never")
        if self.muted_until.get(key, 0) > now_ms:
            return quiet("muted")
        reason = "recall" if cand.matched_skill_id else "discovery"
        return Decision("offer", reason, cand, key, routine, sessions, steps)


def _tail(s: Session) -> Session:
    if len(s.tokens) <= MAX_TOKENS:
        return s
    obs, toks = s.observations[-MAX_TOKENS:], s.tokens[-MAX_TOKENS:]
    return Session(id=s.id, observations=obs, tokens=toks, start_ts=obs[0].ts, end_ts=obs[-1].ts)
