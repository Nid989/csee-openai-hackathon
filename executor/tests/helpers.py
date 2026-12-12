# ruff: noqa: E501
"""Shared test fixtures: a typed outreach SOP, plans over demo leads, hooks that record, a fake page."""

from __future__ import annotations

from pathlib import Path

from brain.schema import Check, Progress, Question, Rule, RunPlan, Sop, SopNode, Subgoal, ValueRef
from demo import data, site
from executor.drivers import Cand, ExcelDriver, StepCtx, StepResult
from executor.excel import ExcelBook
from executor.rules import norm
from sensor.schema import SourceRecord, Target


def t(role: str, testid: str | None = None, label: str | None = None) -> Target:
    return Target(role=role, label=label, hints={"testid": testid} if testid else None, via="dom")


def bind(header: str, transform: str | None = None) -> ValueRef:
    return ValueRef(kind="binding", source=f"Leads!header={header}", transform=transform)


def outreach_sop(rules: list[Rule] | None = None) -> Sop:
    nodes = [
        SopNode(id="n1", goal="Read the name", type="EXECUTE", app_class="spreadsheet", verb="read_field",
                field="Name", slot=bind("Name")),
        SopNode(id="n2", goal="Type the name in search", type="EXECUTE", app_class="browser", verb="input",
                target=t("textfield", "search-input", "Search people"), slot=bind("Name")),
        SopNode(id="n3", goal="Search", type="EXECUTE", app_class="browser", verb="submit",
                target=t("button", "search-submit", "Search"),
                expect=[Check(kind="target_visible", target=t("other", "results"))]),
        SopNode(id="n4", goal="Pick the right profile", type="DECIDE", app_class="browser",
                rules=rules or [], candidates_from={"item_selector": 'a[data-testid^="result-"]'}),
        SopNode(id="n5", goal="Open the profile", type="EXECUTE", app_class="browser", verb="click",
                target=t("link", "result-p-recorded-by-human"),
                expect=[Check(kind="target_visible", target=t("other", "profile-name"))]),
        SopNode(id="n6", goal="Open Message", type="EXECUTE", app_class="browser", verb="click",
                target=t("button", "message-button", "Message"),
                expect=[Check(kind="target_visible", target=t("textfield", "message-input"))]),
        SopNode(id="n7", goal="Write the message", type="GENERATE", app_class="browser", verb="input",
                target=t("textfield", "message-input"), slot=ValueRef(kind="generated")),
        SopNode(id="n8", goal="Send", type="EXECUTE", app_class="browser", verb="click", risk="irreversible",
                target=t("button", "send-button", "Send"),
                expect=[Check(kind="target_visible", target=t("other", "msg-sent"))]),
        SopNode(id="n9", goal="Mark Sent", type="EXECUTE", app_class="spreadsheet", verb="write_field",
                field="Status", slot=ValueRef(kind="constant", source="Sent")),
    ]
    return Sop(id="outreach", version=1, name="Outreach", when_to_use="", not_for="", trigger_apps=[],
               trigger_prefix=[], required_columns=["Name", "Company"], params=[],
               subgoals=[Subgoal(name="Message a lead", nodes=nodes)],
               message_template="Hi {first_name}, quick hello.")


def records(*ids: str, headers: list[str] | None = None) -> list[SourceRecord]:
    out = []
    for i, (lid, name, company, role) in enumerate(data.LEADS, start=1):
        if lid in ids:
            fields = {"LeadID": lid, "Name": name, "Company": company, "Role": role, "Status": ""}
            out.append(SourceRecord(id=lid, row=i + 1, fields=fields, status=None))
    return sorted(out, key=lambda r: ids.index(r.id))


def make_plan(*ids: str, run_id: str = "run-1", rules: list[Rule] | None = None) -> RunPlan:
    recs = records(*ids)
    drafts = {r.id: f"Hi {r.fields['Name'].split()[0]}, quick hello." for r in recs}
    return RunPlan(run_id=run_id, origin="discover", sop=outreach_sop(rules), records=recs, drafts=drafts,
                   source_id="excel:leads.xlsx!Leads")


class Recorder:
    def __init__(self) -> None:
        self.progress: list[Progress] = []
        self.questions: list[Question] = []
        self.on_q = None  # optional callback(question)

    async def on_progress(self, p: Progress) -> None:
        self.progress.append(p)

    async def on_question(self, q: Question) -> None:
        self.questions.append(q)
        if self.on_q:
            self.on_q(q)


def workbook_copy(tmp_path: Path, clean: bool = True) -> Path:
    data.build(clean=clean, out_dir=tmp_path)  # never touch the shipped demo workbook
    return tmp_path / "leads.xlsx"


def excel_driver(path: Path) -> ExcelDriver:
    return ExcelDriver(ExcelBook("excel:leads.xlsx!Leads", path=path, prefer_excel=False))


class FakeBrowser:
    """A page driver over the mock site's data: same interface as BrowserDriver, no browser."""

    name = "cdp"

    def __init__(self, verify_ok: bool = True) -> None:
        self.sent: list[tuple[str, str]] = []  # (profile_id, text)
        self.typed = ""
        self.results: list[dict] = []
        self.profile: str | None = None
        self.dialog = False
        self.verify_ok = verify_ok
        self.steps: list[str] = []
        self.closed = False

    def can_handle(self, app_class, node):
        return (app_class or "browser") == "browser" and node.verb not in ("read_field", "write_field")

    async def execute(self, node, ctx: StepCtx) -> StepResult:
        tid = ((node.target.hints or {}).get("testid") if node.target else None) or ""
        self.steps.append(f"{node.id}:{tid}")
        await ctx.announce((100.0, 200.0))
        if tid == "search-input":
            self.typed = ctx.value_for(node)
        elif tid == "search-submit":
            self.results = site.search(self.typed)
        elif tid.startswith("result-"):
            self.profile = ctx.selected
        elif tid == "message-button":
            self.dialog = True
        elif tid == "message-input":
            ctx.message_text = ctx.value_for(node)
            self.pending_text = ctx.message_text
        elif tid == "send-button":
            self.sent.append((self.profile or "", self.pending_text))
        return StepResult(True, via=self.name, screen_point=(100.0, 200.0))

    async def verify(self, check, ctx) -> bool:
        return True

    async def collect_candidates(self, node, ctx):
        return [Cand(id=p["id"], fields={"name": p["name"], "company": p["company"],
                                         "headline": p["headline"], "location": p["location"]})
                for p in self.results]

    async def open_candidate(self, cand, ctx):
        self.profile = cand.id
        return StepResult(True, via=self.name)

    async def sent_count(self) -> int:
        return len(self.sent)

    async def current_url(self):
        return f"http://fake/profile/{self.profile}"

    async def verify_delivery(self, ctx, text, conversation, visible_only=True, timeout=None, sent_before=0):
        if not self.verify_ok:
            return False
        return any(p == conversation and norm(m) == norm(text or m) for p, m in self.sent)

    async def reconcile(self, ctx, entry) -> bool:
        return any(p == entry.get("target") and norm(m) == norm(entry.get("text") or m)
                   for p, m in self.sent)

    async def close(self) -> None:
        self.closed = True

