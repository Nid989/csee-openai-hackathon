"""L4: decide(state) -> quiet | offer. Plain code, the LLM never decides when to speak (§6.1).

w = Watcher(skills=store.load_all, suppressed=store.is_suppressed)
w.ingest(obs)                      # every in-scope observation
w.snapshot = source.snapshot()     # latest sheet snapshot (headers, records, status)
d = w.tick(now_ms)                 # Decision(action="offer"|"quiet", reason, candidate)
"""

from collections.abc import Callable
from dataclasses import dataclass

from brain.pipeline import NOISE_KINDS, detect, match_skill, routine_key, segment
from brain.schema import Candidate, Sop
from sensor.schema import Observation, SourceSnapshot

IDLE_MS = 2_000
COOLDOWN_MS = 5 * 60_000
MUTE_MS = 10 * 60_000
BREAK_KINDS = {"outcome", "submit"}


@dataclass
class Decision:
    action: str  # "offer" | "quiet"
    reason: str
    candidate: Candidate | None = None
    key: str | None = None  # routine key, for Not now / Never


class Watcher:
    def __init__(
        self,
        skills: Callable[[], list[Sop]] = list,
        suppressed: Callable[[str], bool] = lambda _k: False,
    ) -> None:
        self.observations: list[Observation] = []
        self.snapshot: SourceSnapshot | None = None
        self.skills = skills
        self.suppressed = suppressed
        self.last_offer_ms: int | None = None
        self.muted_until: dict[str, int] = {}
        self.busy = False  # an offer, preflight or run is open: stay quiet

    def ingest(self, obs: Observation) -> None:
        if obs.actor == "human":
            self.observations.append(obs)

    def reset(self) -> None:
        """Forget the rounds seen so far (after a run or a decision), keep mutes and cooldown."""
        self.observations = []

    def mute(self, key: str, now_ms: int) -> int:
        self.muted_until[key] = now_ms + MUTE_MS
        return self.muted_until[key]

    def _at_break(self, now_ms: int, recall_prefix_end: str | None) -> str | None:
        """Natural break: last event is an outcome / submit / sheet write (or, for recall, the
        distinguishing action that opens the compose panel) and 2 s passed with no new event."""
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
        if last.kind in BREAK_KINDS or is_sheet_write or recall_prefix_end:
            return None
        return "no natural break"

    def tick(self, now_ms: int) -> Decision:
        if self.busy:
            return Decision("quiet", "busy")
        snap = self.snapshot
        instances = segment(self.observations, snap)
        cand = match_skill(instances, snap, self.skills())
        recall_end = None
        if cand:
            sop = next(s for s in self.skills() if s.id == cand.matched_skill_id)
            latest = max(instances, key=lambda i: i.last_ts)
            if latest.steps and latest.steps[-1].token == sop.trigger_prefix[-1]:
                recall_end = sop.trigger_prefix[-1]
        else:
            cand = detect(instances, snap)
        if not cand:
            return Decision("quiet", "no routine")
        key = routine_key(cand.signature)
        if self.suppressed(key) or (
            cand.matched_skill_id and self.suppressed(cand.matched_skill_id)
        ):
            return Decision("quiet", "never", cand, key)
        if self.muted_until.get(key, 0) > now_ms:
            return Decision("quiet", "muted", cand, key)
        if self.last_offer_ms is not None and now_ms - self.last_offer_ms < COOLDOWN_MS:
            return Decision("quiet", "cooldown", cand, key)
        why_not = self._at_break(now_ms, recall_end)
        if why_not:
            return Decision("quiet", why_not, cand, key)
        self.last_offer_ms = now_ms
        return Decision("offer", "recall" if cand.matched_skill_id else "discovery", cand, key)
