"""The one entry point brain/ calls. T0010 owns the implementation; the signature is the contract.

    run = Run(plan, hooks)          # hooks: on_progress, on_question, on_rule_used
    report = await run.execute()    # returns brain.schema.RunReport
    run.pause(); run.resume(); run.cancel()
    run.answer(question_id, option_id)  # option_id "skip" | "self" hands the record back
    run.add_rule(node_id, rule)         # learned rule, used for later records in this run

Rows are independent: a question parks its record (blocking=False) and the run continues.
Status "Sent" is written to the source only after the outcome is verified, and the action ledger
(executor/ledger.py, keyed by run_id+record_id) prevents a second send on retry or resume.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from brain.schema import Progress, Question, Rule, RunPlan, RunReport


@dataclass
class RunHooks:
    on_progress: Callable[[Progress], Awaitable[None]]
    on_question: Callable[[Question], Awaitable[None]]
    # (question_id, record_id): a parked question was resolved without the user (rule, re-check)
    on_question_cleared: Callable[[str, str], Awaitable[None]] | None = None


class Run:  # implemented by T0010 in executor/run.py; this stub keeps imports stable
    def __init__(self, plan: RunPlan, hooks: RunHooks) -> None:
        from executor.run import RunImpl

        self._impl = RunImpl(plan, hooks)

    async def execute(self) -> RunReport:
        return await self._impl.execute()

    def pause(self) -> None:
        self._impl.pause()

    def resume(self) -> None:
        self._impl.resume()

    def cancel(self) -> None:
        self._impl.cancel()

    def answer(self, question_id: str, option_id: str) -> None:
        self._impl.answer(question_id, option_id)

    def add_rule(self, node_id: str, rule: Rule) -> None:
        self._impl.add_rule(node_id, rule)
