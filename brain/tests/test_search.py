# ruff: noqa: E501  (T0035 first cut, as workflow_watch.py)
"""T0035: the notch's maybe list: search the stored processes, the guesses while unsure, a pick."""

import asyncio
import time

from brain import search as search_mod
from brain.recipe_live import RecipeWatch
from brain.search import Item, search

ITEMS = [
    Item("invoice_to_erp", "Invoice into the ERP", "main · documents PDF · Open the invoice PDF · Fill the fields · Supplier", ["pdf", "browser"]),
    Item("lead_to_crm", "Lead into the CRM", "CRM demo · Excel leads · Full name · Email · Company", ["sheet", "browser"]),
    Item("hr_update_status", "Update an applicant's status", "HR · applicant tracker · Status", ["sheet", "browser"]),
]


def test_words_find_the_process_without_a_model():
    hits = search("put the invoices into the ERP", ITEMS, use_model=False)
    assert hits[0]["key"] == "invoice_to_erp"
    assert hits[0]["apps"] == ["pdf", "browser"]
    assert all(h["key"] != "hr_update_status" for h in hits)


def test_nothing_matches_and_empty_query():
    assert search("bake a cake", ITEMS, use_model=False) == []
    assert search("   ", ITEMS) == []


def test_a_failing_model_falls_back_to_words(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("no key")
    monkeypatch.setattr(search_mod, "_rank_model", boom)
    assert search("new lead in the crm", ITEMS)[0]["key"] == "lead_to_crm"


def test_model_scores_unknown_keys_dropped(monkeypatch):
    monkeypatch.setattr(search_mod, "_rank_model", lambda q, items: {"lead_to_crm": 0.9, "made_up": 1.0, "invoice_to_erp": 0.1})
    assert [h["key"] for h in search("anything", ITEMS)] == ["lead_to_crm"]


def test_stored_workflows_become_search_items():
    items = {i.key: i for i in RecipeWatch(lambda _m: None).search_items()}
    assert "invoice_to_erp" in items and "hr_linkedin_outreach" in items
    assert items["hr_linkedin_outreach"].apps[0] == "sheet"
    assert "lead_to_crm" not in items  # status "wip": not recognised, not searchable


def _watch():
    from brain.workflow_watch import WorkflowWatch
    sent = []

    async def send(m):
        sent.append(m)
    return WorkflowWatch(send), sent


def test_guesses_are_sent_once_and_cleared_by_a_pick(monkeypatch):
    w, sent = _watch()
    keys = list(w.M.wfs)[:3]
    monkeypatch.setattr(w, "_stage", lambda: ("candidates", ""))
    monkeypatch.setattr(w.live, "candidates", lambda: keys)
    w.live.p.update({keys[0]: 0.5, keys[1]: 0.2, keys[2]: 0.11})

    asyncio.run(w._candidates())
    asyncio.run(w._candidates())  # unchanged: not sent again
    assert [m["type"] for m in sent] == ["pet:candidates"]
    assert [c["key"] for c in sent[0]["candidates"]] == keys[:2]  # top 2 (+ the search, "Other"); 3 from 12.12 (@nidhirbhavsar), back to 2 on 13.12 (@Duysburg)
    assert sent[0]["candidates"][0]["p"] == 0.5

    w.muted_until = time.monotonic() + 60  # a pick is an explicit ask: muted or not
    asyncio.run(w.pick({"key": keys[1], "from": "candidate"}))
    assert [m["type"] for m in sent[1:]] == ["pet:candidates", "pet:suggest"]
    assert sent[1]["candidates"] == [] and sent[2]["workflowKey"] == keys[1]

    asyncio.run(w.pick({"key": "nope", "from": "search"}))  # busy with an offer, and not stored: nothing
    assert len(sent) == 3
