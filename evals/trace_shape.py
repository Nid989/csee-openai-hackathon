"""Check the Langfuse trace shape offline: run the fixture flow and print the trace tree.

    uv run python -m evals.trace_shape          # tree, sessions, scores; nothing leaves the machine
    uv run python -m evals.trace_shape --json   # same as JSON (used by tests/test_trace_shape.py)

It drives the brain through the same round trip as brain/tests/test_ws.py (offer -> choice ->
preflight -> edit one draft -> approve -> run -> done) with tracing switched on against a dummy
Langfuse host, collects the spans in memory and records every score() call instead of sending it.
Expected: root `pet-suggestion` (children `detect-pattern`, `gate`, `draft-sop`), then
`draft-messages`, `run-skill` (with `step:*` tool and `question:*` children), `explain-run` as own
traces, plus `capture-stream` batches of `obs:*` events, all in one session, user `demo-user`.
"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

# Tracing on, against a host nobody listens on: spans stay in memory, nothing is exported.
os.environ.update(
    LANGFUSE_PUBLIC_KEY="pk-shape-check",
    LANGFUSE_SECRET_KEY="sk-shape-check",
    LANGFUSE_BASE_URL="http://127.0.0.1:9",
    BRAIN_LLM="off",
    LLM_CACHE="off",
)
os.environ.pop("PET_REPLAY", None)
os.environ["LANGFUSE_TRACING_ENVIRONMENT"] = "shape-check"

from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

EXPORTER = InMemorySpanExporter()
PROVIDER = TracerProvider()
PROVIDER.add_span_processor(SimpleSpanProcessor(EXPORTER))
Langfuse(
    public_key="pk-shape-check",
    secret_key="sk-shape-check",
    base_url="http://127.0.0.1:9",
    tracer_provider=PROVIDER,
    flush_interval=3600,
)

import ai.llm as llm  # noqa: E402
from brain.tests import test_ws  # noqa: E402

SCORES: list[dict] = []


def _record_score(name, value, trace_id, comment=None, score_id=None):
    SCORES.append({"name": name, "value": value, "trace_id": trace_id})


def collect() -> dict:
    """Run the flow: {traces: [{trace_id, session, user, spans: [(name, parent)], scores}]}."""
    assert llm.TRACING, "tracing did not switch on"
    llm.score = _record_score  # brain.server calls llm.score; keep scores local
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(test_ws.round_trip(Path(tmp)))
    traces: dict[str, dict] = {}
    for span in EXPORTER.get_finished_spans():
        a = dict(span.attributes or {})
        tid = format(span.context.trace_id, "032x")
        sid = format(span.context.span_id, "016x")
        parent = format(span.parent.span_id, "016x") if span.parent else None
        t = traces.setdefault(tid, {"trace_id": tid, "spans": {}, "session": None, "user": None})
        t["session"] = t["session"] or a.get("session.id")
        t["user"] = t["user"] or a.get("user.id")
        t["spans"][sid] = {"name": span.name, "parent": parent, "start": span.start_time}
    out = []
    for t in traces.values():
        spans = sorted(t["spans"].items(), key=lambda kv: kv[1]["start"])
        names = {sid: s["name"] for sid, s in spans}
        out.append(
            {
                "trace_id": t["trace_id"],
                "session": t["session"],
                "user": t["user"],
                "spans": [(s["name"], names.get(s["parent"])) for _, s in spans],
                "scores": [
                    {"name": x["name"], "value": x["value"]}
                    for x in SCORES
                    if x["trace_id"] == t["trace_id"]
                ],
            }
        )
    out.sort(key=lambda t: min(s["start"] for s in traces[t["trace_id"]]["spans"].values()))
    orphans = [s for s in SCORES if s["trace_id"] not in traces]
    return {"traces": out, "scores_without_trace": orphans}


def main() -> None:
    result = collect()
    if "--json" in sys.argv:
        print(json.dumps(result))
        return
    for t in result["traces"]:
        root = t["spans"][0][0]
        print(f"\n{root}  trace {t['trace_id'][:8]}  session={t['session']}  user={t['user']}")
        for name, parent in t["spans"][1:]:
            print(f"  └ {name}  (parent: {parent})")
        for s in t["scores"]:
            print(f"  ★ {s['name']} = {s['value']}")
    if result["scores_without_trace"]:
        print("\nscores on unknown traces:", result["scores_without_trace"])


if __name__ == "__main__":
    main()
