"""Simulated executor with the executor.api.Run interface. No clicks, no Excel writes.

Used by the tests and, with PET_FAKE_EXECUTOR=1, to drive the real brain + pet without Chrome.
Namesakes (PET_SIM_NAMESAKES, default "Jan Weber,Lena Fischer") park with a question; a learned
rule on their company resolves later namesakes ("used your rule").
"""

import asyncio
import os
import time

from brain.schema import Progress, Question, Rule, RunPlan, RunReport

W, H = 1512, 982
STEPS = [("Copy name", (0.12, 0.30)), ("Message", (0.80, 0.68)), ("Send", (0.96, 0.74))]


class SimRun:
    def __init__(
        self,
        plan: RunPlan,
        hooks,
        step_s: float = 0.35,
        park_wait_s: float = 20.0,
        rule_wait_s: float = 3.0,
    ) -> None:
        self.plan, self.hooks = plan, hooks
        self.step_s, self.park_wait_s, self.rule_wait_s = step_s, park_wait_s, rule_wait_s
        names = os.getenv("PET_SIM_NAMESAKES", "Jan Weber,Lena Fischer")
        self.namesakes = {n.strip().lower() for n in names.split(",") if n.strip()}
        self.rules: list[Rule] = []
        self.open: dict[str, Question] = {}
        self.answered = asyncio.Event()
        self.running = asyncio.Event()
        self.running.set()
        self.cancelled = False
        self.report = RunReport(
            run_id=plan.run_id,
            origin=plan.origin,
            skill_id=plan.sop.id,
            started=int(time.time() * 1000),
            finished=0,
        )
        self.queue = list(plan.records)
        self.decide_id = next(
            (n.id for sg in plan.sop.subgoals for n in sg.nodes if n.type == "DECIDE"), "decide"
        )

    # ---- control (same as executor.api.Run) ----
    def pause(self) -> None:
        self.running.clear()

    def resume(self) -> None:
        self.running.set()

    def cancel(self) -> None:
        self.cancelled = True
        self.running.set()
        self.answered.set()

    def answer(self, question_id: str, option_id: str) -> None:
        q = self.open.pop(question_id, None)
        if not q:
            return
        rec = next(r for r in self.plan.records if r.id == q.record_id)
        if option_id == "skip":
            self.report.skipped_ids.append(rec.id)
        elif option_id in {o["id"] for o in q.options}:
            self.queue.insert(0, rec)
        else:
            self.report.handed_back_ids.append(rec.id)
        self.answered.set()

    def add_rule(self, node_id: str, rule: Rule) -> None:
        self.rules.append(rule)
        self.answered.set()

    # ---- run ----
    def _name(self, rec) -> str:
        return rec.fields.get("Name", rec.id)

    async def _wait(self, cond, timeout: float) -> None:
        end = time.monotonic() + timeout
        while not cond() and not self.cancelled and time.monotonic() < end:
            self.answered.clear()
            try:
                await asyncio.wait_for(self.answered.wait(), max(0.01, end - time.monotonic()))
            except TimeoutError:
                break

    async def _do(self, rec, note: str | None) -> None:
        for i, (label, (fx, fy)) in enumerate(STEPS):
            await self.running.wait()
            if self.cancelled:
                return
            await asyncio.sleep(self.step_s)
            last = i == len(STEPS) - 1
            await self.hooks.on_progress(
                Progress(
                    run_id=self.plan.run_id,
                    record_id=rec.id,
                    name=self._name(rec),
                    node_id=f"n{i + 1}",
                    label=label,
                    screen_point=(fx * W, fy * H),
                    note=note if i == 0 else None,
                    verified=last,
                )
            )
        self.report.verified_ids.append(rec.id)
        self.report.results.append(
            {"record_id": rec.id, "node_id": "send", "ok": True, "via": "sim"}
        )

    async def execute(self) -> RunReport:
        asked: set[str] = set()
        while self.queue and not self.cancelled:
            rec = self.queue.pop(0)
            namesake = self._name(rec).lower() in self.namesakes and rec.id not in asked
            if namesake and self.open:
                # a namesake behind an open question waits for the answer and a rule decision
                await self._wait(lambda: not self.open, self.park_wait_s)
                await self._wait(lambda: bool(self.rules), self.rule_wait_s)
            if namesake and any(r.field == "company" for r in self.rules):
                self.report.rules_used += 1
                await self._do(rec, "used your rule")
                continue
            if namesake:
                asked.add(rec.id)
                company = rec.fields.get("Company", "")
                q = Question(
                    id=f"q-{rec.id}",
                    run_id=self.plan.run_id,
                    record_id=rec.id,
                    node_id=self.decide_id,
                    reason="several_matches",
                    text=f"Which {self._name(rec)}?",
                    options=[
                        {
                            "id": f"{rec.id}-p1",
                            "title": f"{self._name(rec)} · {company}",
                            "detail": "",
                            "matched": ["name matches", "company matches"],
                            "missed": [],
                        },
                        {
                            "id": f"{rec.id}-p2",
                            "title": f"{self._name(rec)} · Freelance",
                            "detail": "",
                            "matched": ["name matches"],
                            "missed": ["company"],
                        },
                    ],
                    suggested_option_id=None,
                    blocking=False,
                )
                self.open[q.id] = q
                self.report.questions_asked += 1
                await self.hooks.on_question(q)
                continue
            await self._do(rec, None)
        # rows still parked: wait for the presenter, then hand them back
        await self._wait(lambda: not self.open, self.park_wait_s)
        while self.queue and not self.cancelled:
            await self._do(self.queue.pop(0), None)
        done = set(self.report.verified_ids + self.report.skipped_ids + self.report.handed_back_ids)
        for q in list(self.open.values()):
            self.report.handed_back_ids.append(q.record_id)
            done.add(q.record_id)
        for rec in self.plan.records:
            if rec.id not in done and rec.id not in self.report.handed_back_ids:
                self.report.skipped_ids.append(rec.id)
        self.report.finished = int(time.time() * 1000)
        self.report.seconds_saved_estimate = 90 * len(self.report.verified_ids)
        return self.report
