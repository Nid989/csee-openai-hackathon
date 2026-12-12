"""The mining decisions in Langfuse: every pattern the miner found and what became of it.

One `routine-mining` trace per distinct mining result (not per tick: mining reruns on every new
event, the trace is written only when the set of patterns changes), same Langfuse session as the
`capture-stream` and `pet-suggestion` traces:

    routine-mining                  span, input = how it mined, output = counts + the best routine
    ├─ sessions                     event: the rounds the log was cut into (steps, duration, record)
    ├─ pattern:<key>                event per pattern PrefixSpan returned, input = its steps
    │                               (value-free tokens), support, score, parameters;
    │                               output.decision = kept | rejected | pruned (+ why)
    └─ ...
    scores: mining_patterns (found), mining_routines_kept

Decisions, in the order the code takes them: PrefixSpan finds closed frequent step sequences
(support >= 2 sessions, >= 3 steps), `rank` scores them (support x mean duration) and drops the
ones contained in a higher-ranked pattern ("pruned"), `gate.routine_verdict` keeps those that end in
a verified outcome, move a sheet value and cover >= 2 records ("kept") or names why not
("rejected"). The offer itself (and why the pet stayed quiet) is the `gate` span of the
`pet-suggestion` trace. Method references: Robidium and SmartRPA (routine discovery from UI logs by
sequential pattern mining), PrefixSpan-py.

No-op without Langfuse or with CAPTURE_TRACE=off. Never raises.
"""

import contextlib

import ai.llm as llm
from brain.capture_trace import ENABLED, log
from brain.gate import SESSION_GAP_MS, routine_verdict, session_record
from brain.mining import Pattern, RoutineCandidate, Session

MAX_PATTERNS = 25  # pattern events per trace (the ranked ones first)
MIN_SUPPORT, MIN_LEN = 2, 3  # what Watcher.mine passes to prefixspan


class MiningTrace:
    def __init__(self, user_id: str | None = None, session_fn=lambda: None) -> None:
        self.user_id = user_id
        self.session_fn = session_fn
        self._last: tuple | None = None
        self.trace_ids: list[str] = []

    def record(
        self,
        sessions: list[Session],
        patterns: list[Pattern],
        ranked_all: list[RoutineCandidate],
        kept: list[RoutineCandidate],
    ) -> str | None:
        """Write one trace for this mining result; None if nothing changed or tracing is off."""
        if not ENABLED:
            return None
        sig = (len(sessions), tuple((rc.key, rc.support) for rc in ranked_all),
               len(patterns), tuple(rc.key for rc in kept))
        if sig == self._last:
            return None
        self._last = sig
        with contextlib.suppress(Exception):
            return self._write(sessions, patterns, ranked_all, kept)
        return None

    def _write(self, sessions, patterns, ranked_all, kept) -> str | None:
        from langfuse import get_client, propagate_attributes

        kept_keys = {rc.key for rc in kept}
        survivors = {rc.key for rc in ranked_all}
        trace_id = llm.new_trace_id()
        decisions = [decide(rc, sessions, kept_keys) for rc in ranked_all]
        # patterns the ranking dropped because a better pattern contains them
        pruned = [p for p in patterns if _key(p) not in survivors]
        with propagate_attributes(session_id=self.session_fn(), user_id=self.user_id,
                                  trace_name="routine-mining", tags=["mining"]):
            root = get_client().start_observation(
                name="routine-mining", trace_context={"trace_id": trace_id},
                input={"algorithm": "prefixspan (closed)", "min_support": MIN_SUPPORT,
                       "min_len": MIN_LEN, "session_gap_ms": SESSION_GAP_MS,
                       "sessions": len(sessions)})
            root.start_observation(as_type="event", name="sessions", input=[
                {"id": s.id, "steps": len(s.tokens), "duration_s": round(s.duration_s, 1),
                 "record": session_record(s), "tokens": s.tokens} for s in sessions])
            for d in decisions[:MAX_PATTERNS]:
                root.start_observation(
                    as_type="event", name=f"pattern:{d['key']}", input=d["input"],
                    output=d["output"], metadata={"decision": d["output"]["decision"]},
                    level="DEFAULT" if d["output"]["decision"] == "kept" else "DEBUG")
            for p in pruned[: max(0, MAX_PATTERNS - len(decisions))]:
                root.start_observation(
                    as_type="event", name=f"pattern:{_key(p)}",
                    input={"steps": len(p.tokens), "support": p.support, "tokens": p.tokens},
                    output={"decision": "pruned", "why": "contained in a higher-ranked pattern"},
                    metadata={"decision": "pruned"}, level="DEBUG")
            reasons: dict[str, int] = {}
            for d in decisions:
                if d["output"]["decision"] == "rejected":
                    why = d["output"]["why"]
                    reasons[why] = reasons.get(why, 0) + 1
            root.update(output={
                "patterns_found": len(patterns), "ranked": len(ranked_all),
                "pruned": len(patterns) - len(ranked_all), "kept": len(kept),
                "rejected_by": reasons,
                "best": decisions[[d["key"] for d in decisions].index(kept[0].key)]["input"]
                if kept else None})
            root.end()
        llm.score("mining_patterns", float(len(patterns)), trace_id)
        llm.score("mining_routines_kept", float(len(kept)), trace_id)
        self.trace_ids.append(trace_id)
        log(f"routine-mining: {len(patterns)} patterns, {len(ranked_all)} ranked, "
            f"{len(kept)} kept (trace {trace_id})")
        return trace_id


def _key(p: Pattern) -> str:
    from brain.mining import _routine_key

    return _routine_key(p.tokens)


def decide(rc: RoutineCandidate, sessions: list[Session], kept_keys: set[str]) -> dict:
    """The verdict on one ranked pattern, with the facts it was based on."""
    why = routine_verdict(rc, sessions)
    return {
        "key": rc.key,
        "input": {
            "steps": len(rc.tokens), "support": rc.support,
            "mean_duration_s": round(rc.mean_duration_s, 1), "score": round(rc.score, 2),
            "apps": rc.apps, "tokens": rc.tokens,
            "params": [{"name": p.name, "source": p.source, "field": p.field}
                       for p in rc.params],
            "sessions": rc.session_indices,
        },
        "output": ({"decision": "kept"} if rc.key in kept_keys and why is None
                   else {"decision": "rejected", "why": why or "not ranked first"}),
    }
