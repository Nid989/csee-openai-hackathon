"""L4: decide(state) -> quiet | offer. Plain code, the LLM never decides when to speak (§6.1).

Detection is brain/mining.py (routine rules 2, 3, 5), 0 LLM calls:
    sessionize -> prefixspan -> extract_params -> rank -> to_candidate      (discovery)
    match_prefix(first 2-3 steps of the live session, saved trigger_prefix)  (recall)

w = Watcher(skills=store.load_all, suppressed=store.is_suppressed)
w.ingest(obs)                      # every in-scope observation
w.snapshot = source.snapshot()     # latest sheet snapshot (headers, records, status)
d = w.tick(now_ms)                 # Decision(action="offer"|"quiet", reason, candidate, routine)
"""

import os
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

from brain.mining import (
    DONE_STATUSES,
    NOISE_KINDS,
    RoutineCandidate,
    Session,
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


IDLE_MS = 2_000
COOLDOWN_MS = _env_ms("PET_COOLDOWN_S", 5 * 60)  # after an offer: no second one for 5 min
MUTE_MS = _env_ms("PET_MUTE_S", 10 * 60)  # "Not now": this routine is quiet for 10 min
BREAK_KINDS = {"outcome", "submit"}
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


def is_routine(rc: RoutineCandidate, sessions: list[Session]) -> bool:
    """A routine worth offering: it finished with a verified outcome, it moved a sheet value
    (a parameter bound to a column) and it was done for >= 2 different records."""
    if not any(t.endswith(VERIFIED) for t in rc.tokens):
        return False
    if not any(p.field for p in rc.params):
        return False
    records = {session_record(sessions[i]) for i in rc.session_indices}
    records.discard(None)
    return len(records) >= 2


def eligible(snapshot: SourceSnapshot | None, exclude: set[str]) -> list[str]:
    out: list[str] = []
    for r in snapshot.records if snapshot else []:
        status = (r.status or next(
            (v for k, v in r.fields.items() if k.strip().lower() == "status"), "") or "")
        if r.id not in exclude and status.strip().lower() not in DONE_STATUSES:
            out.append(r.id)
    return out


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
        self.last_offer_ms: int | None = None
        self.muted_until: dict[str, int] = {}
        self.busy = False  # an offer, preflight or run is open: stay quiet
        self._mined_for: tuple | None = None
        self._mined: tuple[list[Session], list[RoutineCandidate]] = ([], [])

    def ingest(self, obs: Observation) -> None:
        if obs.actor == "human":
            self.observations.append(obs)

    def reset(self) -> None:
        """Forget the rounds seen so far (after a run or a decision), keep mutes and cooldown."""
        self.observations = []

    def clear_mutes(self) -> None:
        """demo:restart: forget mutes and the cooldown (not "never", which is saved)."""
        self.muted_until.clear()
        self.last_offer_ms = None

    def mute(self, key: str, now_ms: int) -> int:
        self.muted_until[key] = now_ms + MUTE_MS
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
            ranked = [rc for rc in rank(patterns, sessions) if is_routine(rc, sessions)]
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
                sop, matched_len = self._break_tie(live[:n], skills)  # type: ignore[assignment]
                if sop is None:
                    continue
            remaining = eligible(snap, self._seen_records())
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
        rc = ranked[0]
        cand = to_candidate(rc, self.snapshot, sessions)
        remaining = eligible(self.snapshot, self._seen_records())
        if len(remaining) < 2:
            return None
        return cand.model_copy(update={"remaining_entities": remaining}), rc

    # ---- gate --------------------------------------------------------------------------------

    def _at_break(self, now_ms: int, recall: bool) -> str | None:
        """Natural break: 2 s with no new event, and the last meaningful event is an outcome /
        submit / sheet write. For recall, the matched first steps of a saved routine are enough."""
        # selection / focus / navigate / idle are noise: a cell click after the Status write
        # must not hide the break (the last meaningful event decides)
        events = [o for o in self.observations if o.kind not in NOISE_KINDS]
        if not events:
            return "no events"
        last = max(events, key=lambda o: o.ts)
        if now_ms - max(o.ts for o in self.observations) < IDLE_MS:
            return "not idle"
        if now_ms - last.ts < IDLE_MS:
            return "not idle"
        is_sheet_write = last.kind == "text_commit" and bool((last.record_ref or {}).get("field"))
        if last.kind in BREAK_KINDS or is_sheet_write or recall:
            return None
        return "no natural break"

    def tick(self, now_ms: int) -> Decision:
        if self.busy:
            return Decision("quiet", "busy")
        sessions, ranked = self.mine()
        routine: RoutineCandidate | None = None
        steps: int | None = None
        found = self._recall(sessions)
        if found:
            cand, steps = found
            key = cand.matched_skill_id
        else:
            disc = self._discover(sessions, ranked)
            if not disc:
                return Decision("quiet", "no routine", sessions=sessions)
            cand, routine = disc
            key = routine.key

        def quiet(reason: str) -> Decision:
            return Decision("quiet", reason, cand, key, routine, sessions, steps)

        skill = cand.matched_skill_id
        if self.suppressed(key) or (skill and self.suppressed(skill)):
            return quiet("never")
        if self.muted_until.get(key, 0) > now_ms:
            return quiet("muted")
        if self.last_offer_ms is not None and now_ms - self.last_offer_ms < COOLDOWN_MS:
            return quiet("cooldown")
        why_not = self._at_break(now_ms, recall=bool(cand.matched_skill_id))
        if why_not:
            return quiet(why_not)
        self.last_offer_ms = now_ms
        reason = "recall" if cand.matched_skill_id else "discovery"
        return Decision("offer", reason, cand, key, routine, sessions, steps)


def _tail(s: Session) -> Session:
    if len(s.tokens) <= MAX_TOKENS:
        return s
    obs, toks = s.observations[-MAX_TOKENS:], s.tokens[-MAX_TOKENS:]
    return Session(id=s.id, observations=obs, tokens=toks, start_ts=obs[0].ts, end_ts=obs[-1].ts)
