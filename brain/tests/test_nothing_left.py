"""After a run the person stays in the ERP: with every invoice booked,
the invoice workflow is not offered again (workflow_watch)."""

import asyncio

from brain import workflow_watch


def _watch():
    sent = []

    async def send(m):
        sent.append(m)

    return workflow_watch.WorkflowWatch(send), sent


def _definitive(w, key):
    w.live.offered = ("offer", key)  # the shape _react reads: (stage, workflow)
    w.live.p[key] = 0.97


def test_no_offer_when_every_invoice_is_booked(monkeypatch):
    monkeypatch.setattr(workflow_watch, "invoices_left", lambda: 0)
    w, sent = _watch()
    _definitive(w, "invoice_to_erp")
    asyncio.run(w._react())
    assert w.offer is None and not [m for m in sent if m["type"] == "pet:suggest"]


def test_offer_while_an_invoice_is_open(monkeypatch):
    monkeypatch.setattr(workflow_watch, "invoices_left", lambda: 2)
    w, _sent = _watch()
    _definitive(w, "invoice_to_erp")
    asyncio.run(w._react())
    assert w.offer and w.offer["item"] == "invoice_to_erp"


def test_other_workflows_never_ask_the_erp(monkeypatch):
    def boom():
        raise AssertionError("asked the ERP for a workflow that is not the invoice one")

    monkeypatch.setattr(workflow_watch, "invoices_left", boom)
    w, _sent = _watch()
    assert asyncio.run(w._nothing_left("hr_linkedin_outreach")) is False


def test_erp_down_does_not_block_the_offer(monkeypatch):
    # the ERP cannot be asked: offer as before
    monkeypatch.setattr(workflow_watch, "invoices_left", lambda: None)
    w, _sent = _watch()
    assert asyncio.run(w._nothing_left("invoice_to_erp")) is False
