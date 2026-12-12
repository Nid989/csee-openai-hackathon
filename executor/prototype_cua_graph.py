# ruff: noqa: E501
"""PROTOTYPE, throwaway: the CUA lane with a human in the loop, rebuilt on LangGraph.

Question this answers: does LangGraph's own human-in-the-loop (`interrupt()` + `Command(resume=...)`) and its
checkpointer give us "park the questions, ask them all at the end, then continue" plus memory that survives a
stop or a restart, while keeping cua-driver screenshots, gpt-6.2-sol, Langfuse and the island as they are?

    uv run python -m executor.prototype_cua_graph                    # new run; needs the pet (cd app && npm start)
    uv run python -m executor.prototype_cua_graph --resume <thread>  # continue a stopped run from its checkpoint
    uv run python -m executor.prototype_cua_graph --list             # threads saved in the checkpoint DB

The graph (state is checkpointed to executor/.prototype-cua/graph-checkpoints.sqlite after every node):

    START -> agent --(tool call)--> act --(finish, questions saved)--> ask --(more questions)--> ask
               ^  \\--(no call)--> END  |                              |
               |                       +--(finish, none saved)--> END   +--(all answered)--> agent
               +-----------------------+--(screen action / ask_human)

  * agent: one gpt-6.2-sol call (Responses API, screenshots as input_image), same prompt and tools as before.
  * act:   runs the tool call through cua-driver and appends a fresh screenshot. `ask_human` does not interrupt:
           it only saves the question in state and the agent goes on with the next row.
  * ask:   one saved question per pass, through LangGraph's `interrupt()`. The runner shows it in the island as
           "Question i of n" and resumes with `Command(resume=answer)`. Each answer is checkpointed, so a stop or
           crash mid-batch keeps the answers already given. When all are answered, the agent gets them as the
           result of its `finish` call and completes those rows.
  * Stop (island Cancel / Stop / Esc): the run ends, the pet resets to watching, the thread stays in the DB, and
    `--resume <thread>` continues from the last checkpoint (it re-asks an open question, or picks up the work).

Exception to AGENTS.md "LLM calls go through ai/llm.py": the model call stays the langfuse.openai Responses client
from prototype_cua_lane (input_image + function tools, which ask() does not offer). Throwaway, logged in PROGRESS.md.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ai import tracing
from executor.prototype_cua_hitl import (
    SYSTEM,
    HitlIsland,
    Stopped,
    answers_text,
    hitl_tools,
)
from executor.prototype_cua_lane import (
    DEFAULT_SOP,
    MODEL,
    OUT,
    Screen,
    image_items,
    openai_client,
    prune,
    span,
)

DB = OUT / "graph-checkpoints.sqlite"
MAX_ROUNDS = 3  # how often finish may turn into another round of questions


class CuaState(TypedDict, total=False):
    history: list[dict]  # Responses API items: the model's memory (older screenshots pruned to placeholders)
    pending: list[dict]  # function calls from the last model turn, not yet run
    queue: list[dict]  # saved questions, asked at the end
    answered: list[dict]  # questions with the human's answers
    finish_call: str | None  # call_id of a finish that is waiting for the answers
    batch_n: int  # how many questions this round asks
    summary: str | None
    step: int
    rounds: int


def build_graph(screen: Screen, island: HitlIsland, sop: str, args, checkpointer):
    """Nodes close over the live screen, island and model client; only plain data goes into the checkpoint."""
    client = openai_client()

    def check_stop() -> None:
        if island.stop.is_set():
            raise Stopped

    def agent(state: CuaState) -> dict:
        check_stop()
        step = state.get("step", 0) + 1
        history = list(state["history"])
        prune(history)
        resp = client.responses.create(
            model=MODEL, instructions=SYSTEM + sop, input=history, tools=hitl_tools(),
            reasoning={"effort": args.effort}, parallel_tool_calls=False,
            **({"name": f"cua-step-{step}"} if tracing.TRACING else {}),
        )
        history += [o.model_dump(exclude_none=True) for o in resp.output]
        calls = [{"call_id": o.call_id, "name": o.name, "arguments": o.arguments} for o in resp.output if o.type == "function_call"]
        if not calls:
            print(f"[{step}] model stopped without finish: {resp.output_text[:300]}")
        return {"history": history, "pending": calls, "step": step}

    def act(state: CuaState) -> dict:
        history, queue = list(state["history"]), list(state.get("queue") or [])
        summary, finish_call, rounds, batch_n = state.get("summary"), None, state.get("rounds", 0), 0
        for c in state["pending"]:
            check_stop()  # never act after the human said stop
            a = json.loads(c["arguments"] or "{}")
            print(f"[{state['step']}] {c['name']} {json.dumps(a)[:160]}")
            if c["name"] == "ask_human":
                queue.append({"row": a.get("row", ""), "question": a.get("question", ""), "options": [str(o) for o in a.get("options") or []]})
                output: str | list = "Saved for the end of the run. Leave this row as it is and go on with the next row."
            elif c["name"] == "finish" and queue and rounds < MAX_ROUNDS:
                print(f"  asking {len(queue)} saved question(s) now")
                finish_call, rounds, batch_n = c["call_id"], rounds + 1, len(queue)
                continue  # its output is the answers, written by the ask node
            elif c["name"] == "finish":
                summary, output = a.get("summary", ""), "ok"
            else:
                saved = f" · {len(queue)} question{'s' * (len(queue) != 1)} for the end" if queue else ""
                island.progress(state["step"], args.max_steps, c["name"].replace("_", " ") + (f" {a['app']}" if a.get("app") else "") + saved, len(queue), row=a.get("row"))
                res = {} if c["name"] == "screenshot" else screen.act(c["name"], a)
                time.sleep(0.6)
                which = a.get("app", "browser") if c["name"] != "screenshot" or a.get("app") else "all"
                note = json.dumps({k: res.get(k) for k in ("ok", "effect", "route", "error", "hint") if k in res})
                output = [{"type": "input_text", "text": f"result: {note}"}, *image_items(screen.look(which))]
            history.append({"type": "function_call_output", "call_id": c["call_id"], "output": output})
        return {"history": history, "pending": [], "queue": queue, "summary": summary, "finish_call": finish_call, "rounds": rounds, "batch_n": batch_n}

    def ask(state: CuaState) -> dict:
        # LangGraph re-runs this node from the top on resume: nothing before interrupt() may have side effects.
        queue, answered = list(state["queue"]), list(state.get("answered") or [])
        n, i = state["batch_n"], state["batch_n"] - len(queue) + 1
        q = queue.pop(0)
        answer = interrupt({"i": i, "n": n, **q})
        print(f"  human ({i}/{n}): {answer}")
        answered.append({**q, "answer": str(answer), "round": state["rounds"]})
        update: dict[str, Any] = {"queue": queue, "answered": answered}
        if not queue:  # last answer of this round: hand them all to the agent as the result of its finish call
            this_round = [x for x in answered if x.get("round") == state["rounds"]]
            update["history"] = [*state["history"], {"type": "function_call_output", "call_id": state["finish_call"], "output": answers_text(this_round)}]
            update["finish_call"] = None
        return update

    def after_agent(state: CuaState) -> str:
        return "act" if state.get("pending") else END

    def after_act(state: CuaState) -> str:
        if state.get("finish_call"):
            return "ask"
        return END if state.get("summary") is not None else "agent"

    def after_ask(state: CuaState) -> str:
        return "ask" if state.get("queue") else "agent"

    g = StateGraph(CuaState)
    g.add_node("agent", agent)
    g.add_node("act", act)
    g.add_node("ask", ask)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", after_agent, ["act", END])
    g.add_conditional_edges("act", after_act, ["agent", "ask", END])
    g.add_conditional_edges("ask", after_ask, ["ask", "agent"])
    return g.compile(checkpointer=checkpointer)


def list_threads() -> int:
    if not DB.exists():
        print("no checkpoint DB yet")
        return 0
    with sqlite3.connect(DB) as db:
        for (tid,) in db.execute("SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"):
            print(tid)
    return 0


def run(args) -> int:
    thread = args.resume or "cua-graph-" + time.strftime("%H%M%S-") + uuid.uuid4().hex[:6]
    run_dir = OUT / thread
    run_dir.mkdir(parents=True, exist_ok=True)
    screen = Screen(run_dir, thread, False, {"sheet": args.sheet_title, "browser": args.browser_title})
    screen.find_windows()
    island = HitlIsland(thread)
    sop = Path(args.sop).read_text()
    print(f"thread {thread}: island on ws://127.0.0.1:8787/pet, checkpoints in {DB}")

    conn = sqlite3.connect(DB, check_same_thread=False)
    graph = build_graph(screen, island, sop, args, SqliteSaver(conn))
    config: dict[str, Any] = {"configurable": {"thread_id": thread}, "recursion_limit": 3 * args.max_steps + 20, "run_name": "cua-graph"}
    tags = ["prototype", "cua-lane", "hitl", "langgraph", MODEL, "mode:windows", f"effort:{args.effort}"]
    if tracing.TRACING:
        from langfuse.langchain import CallbackHandler
        config["callbacks"] = [CallbackHandler()]

    snap = graph.get_state(config)
    if args.resume:
        if not snap.values:
            print(f"no saved state for thread {thread}")
            return 1
        print(f"resuming at {snap.next or '(finished)'}, step {snap.values.get('step')}, "
              f"{len(snap.values.get('queue') or [])} open question(s), {len(snap.values.get('answered') or [])} answered")
        todo: Any = None  # continue from the checkpoint; an open interrupt is surfaced again below
    else:
        first = screen.look()
        todo = {"history": [{"role": "user", "content": [{"type": "input_text", "text": "Here is the screen. Start."}, *image_items(first)]}],
                "pending": [], "queue": [], "answered": [], "finish_call": None, "summary": None, "step": 0, "rounds": 0}

    stopped = False
    # One Langfuse trace per run: every invoke (the first one and each resume after an answer) nests under `cua-run`.
    attrs = tracing.propagate_attributes(session_id=thread, tags=tags, trace_name="cua-graph-prototype",
                                         metadata={"sop": Path(args.sop).parent.name}) if tracing.TRACING else contextlib.nullcontext()
    with attrs, span("cua-run", "agent", input={"thread": thread, "resume": bool(args.resume)}) as root:
        try:
            while True:
                out = graph.invoke(todo, config, version="v2")
                if not out.interrupts:
                    break
                q = out.interrupts[0].value
                head = f"Question {q['i']} of {q['n']}" + (f" · {q['row']}" if q.get("row") else "")
                with span(f"human:question {q['i']}/{q['n']}", "tool", input=q) as wait:  # the time the human took
                    answer = island.ask(f"{head}: {q['question']}", q.get("options") or [])
                    if wait is not None:
                        wait.update(output={"answer": answer})
                todo = Command(resume=answer)
        except Stopped:
            stopped = True
        if root is not None:
            done = graph.get_state(config).values
            root.update(output={"summary": done.get("summary"), "answered": done.get("answered"), "unasked": done.get("queue"),
                                "steps": done.get("step"), "stopped": stopped},
                        level="WARNING" if stopped else None, status_message="stopped by the human" if stopped else None)

    final = graph.get_state(config).values
    (run_dir / "asked.json").write_text(json.dumps(final.get("answered") or [], indent=2))
    if tracing.TRACING:
        tracing.get_client().flush()
    conn.close()
    if stopped:
        island.hand_back()
        print(f"\n=== stopped by the human after {final.get('step')} steps; control is back with the user")
        print(f"    continue later with: uv run python -m executor.prototype_cua_graph --resume {thread}")
        time.sleep(1.5)  # let the reset reach the pet before the server goes away
        return 0
    summary = final.get("summary")
    island.result(summary or "Stopped before finishing.", [{"row": q.get("row"), "what": f"not asked: {q['question']}"} for q in final.get("queue") or []])
    print("\n=== summary:", summary or "(no finish)")
    for q in final.get("answered") or []:
        print(f"  asked: {q['question']} -> {q['answer']}")
    print(f"island: result card sent; keeping it up {args.island_hold}s (Ctrl+C to quit)")
    with contextlib.suppress(KeyboardInterrupt):
        time.sleep(args.island_hold)
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sop", default=str(DEFAULT_SOP), help="SKILL.md of the saved routine")
    p.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    p.add_argument("--max-steps", type=int, default=150)
    p.add_argument("--sheet-title", default="leads")
    p.add_argument("--browser-title", default="network.demo")
    p.add_argument("--island-hold", type=int, default=600, help="seconds to keep the result card up after the run")
    p.add_argument("--resume", metavar="THREAD", help="continue a saved thread from its last checkpoint")
    p.add_argument("--list", action="store_true", help="list saved threads")
    a = p.parse_args()
    sys.exit(list_threads() if a.list else run(a))
