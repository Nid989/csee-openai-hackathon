# ruff: noqa: E501  (as workflow_watch.py)
"""The "Other" field (T0034): words become a stored workflow (maybe steered) or a new task for the generic CUA runner."""

import asyncio
import json

from brain import workflow_other
from brain.search import Item

STORED = [
    Item("invoice_to_erp", "Supplier invoice into the ERP", "pdf erp invoice booking", ["pdf", "browser"]),
    Item("hr_linkedin_outreach", "LinkedIn outreach from the applicant sheet", "sheet people connect", ["sheet", "browser"]),
]


def _watch():
    from brain.workflow_watch import WorkflowWatch
    sent = []

    async def send(m):
        sent.append(m)
    return WorkflowWatch(send), sent


def _routed(monkeypatch, **out):
    monkeypatch.setattr(workflow_other, "_route_model", lambda text, shown, stored: workflow_other._Routed(**out))


def test_route_keeps_only_what_can_run(monkeypatch):
    _routed(monkeypatch, kind="existing", key="made_up")
    assert workflow_other.route("book the invoice", [], STORED)["key"] == "invoice_to_erp"  # unknown key: the plain search decides
    _routed(monkeypatch, kind="new", name="Check a bank", target="", steps=["Open the bank"])
    assert workflow_other.route("pay it at the bank", [], STORED)["kind"] == "none"  # no demo app: nothing runs
    _routed(monkeypatch, kind="new", name="Note Jonas", target="hr", steps=[f"step {i}" for i in range(12)])
    out = workflow_other.route("note Jonas as interviewed", [], STORED)
    assert out["kind"] == "new" and out["target"] == "hr" and len(out["steps"]) == workflow_other.MAX_STEPS


def test_route_without_a_model_uses_the_search():
    assert workflow_other.route("invoice erp", [], STORED, use_model=False) == {"kind": "existing", "key": "invoice_to_erp", "steer": ""}
    assert workflow_other.route("water the plants", [], STORED, use_model=False)["kind"] == "none"


def test_words_about_a_shown_option_offer_it_steered(monkeypatch):
    from brain import workflow_steer
    w, sent = _watch()
    _routed(monkeypatch, kind="existing", key="invoice_to_erp", steer="only the Nordlicht invoice")
    monkeypatch.setattr(workflow_steer, "_steer_model", lambda name, steps, said: workflow_steer._Steered(steps=[*steps[:2], "Book only Nordlicht"], note="Only Nordlicht"))

    async def go():
        await w.other({"text": "the first one, but only Nordlicht"})
        await w.other_task
        await w.steer_task
    asyncio.run(go())
    offers = [m for m in sent if m["type"] == "pet:suggest"]
    assert [o["workflowKey"] for o in offers] == ["invoice_to_erp", "invoice_to_erp"]
    assert offers[-1]["steps"][-1]["label"] == "Book only Nordlicht" and "steer" in offers[-1]["choices"]


def test_a_new_task_is_offered_and_runs_on_the_generic_runner(monkeypatch):
    w, sent = _watch()
    _routed(monkeypatch, kind="new", name="Check INV-77031", target="erp", steps=["Open the invoice list", "Find INV-77031", "Read the status"])

    async def go():
        await w.other({"text": "is INV-77031 booked?"})
        await w.other_task
    asyncio.run(go())
    offer = sent[-1]
    assert offer["type"] == "pet:suggest" and offer["workflowKey"] == "new" and offer["workflowName"] == "New: Check INV-77031"
    assert offer["choices"][0] == "accept" and [s["app"] for s in offer["steps"]] == ["pdf", "browser", "browser"]

    started = []

    async def fake_run():
        started.append((w.takeover_module, w.takeover_steps, json.loads(w.takeover_env["PET_TASK"])))
    monkeypatch.setattr(w, "_run", fake_run)

    async def accept():
        await w.choice({"suggestionId": offer["suggestionId"], "choice": "accept"})
        await w.run_task
    asyncio.run(accept())
    module, steps, task = started[0]
    assert module == "executor.cua_task" and [s["id"] for s in steps] == ["s1", "s2", "s3"]
    assert task == {"name": "Check INV-77031", "target": "erp", "steps": ["Open the invoice list", "Find INV-77031", "Read the status"], "said": ["is INV-77031 booked?"]}


def test_nothing_that_runs_here_says_so_in_the_list(monkeypatch):
    w, sent = _watch()
    _routed(monkeypatch, kind="none", reason="no bank here")

    async def go():
        await w.other({"text": "pay the invoice at the bank"})
        await w.other_task
    asyncio.run(go())
    assert sent == [{"type": "search:result", "query": "pay the invoice at the bank", "hits": []}]


def test_stored_workflows_in_a_demo_app_run_on_the_generic_runner():
    w, _sent = _watch()
    assert w.runnable("invoice_to_erp") and w.runnable("hr_invite_interview") and w.runnable("check_invoice_booked")
    assert w._target("hr_invite_interview") == "hr" and w._target("check_invoice_booked") == "erp"
    assert not w.runnable("pay_invoice_bank")  # the bank is no demo app: still "I can't do this one yet"


def test_the_agent_keeps_its_own_module_and_no_task_env(monkeypatch):
    w, sent = _watch()
    asyncio.run(w._offer("hr_linkedin_outreach"))
    started = []

    async def fake_run():
        started.append((w.takeover_module, dict(w.takeover_env)))
    monkeypatch.setattr(w, "_run", fake_run)

    async def accept():
        await w.choice({"suggestionId": sent[-1]["suggestionId"], "choice": "accept"})
        await w.run_task
    asyncio.run(accept())
    assert started == [("executor.prototype_cua_hr_outreach", {})]
