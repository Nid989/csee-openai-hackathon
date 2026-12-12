# ruff: noqa: E501  (as workflow_watch.py)
"""X on an offer goes back to the open list; the steer field adjusts the offer's steps (workflow_watch)."""

import asyncio

from brain import workflow_steer


def _watch():
    from brain.workflow_watch import WorkflowWatch
    sent = []

    async def send(m):
        sent.append(m)
    return WorkflowWatch(send), sent


def test_not_now_opens_the_list_of_the_two_best_others_and_mutes_nothing():
    w, sent = _watch()
    keys = ["invoice_to_erp", *[k for k in w.M.wfs if k != "invoice_to_erp"][:2]]  # the first one has an agent
    w.live.p.update({keys[0]: 0.97, keys[1]: 0.02, keys[2]: 0.01})
    asyncio.run(w._offer(keys[0]))
    sid = sent[-1]["suggestionId"]
    assert "steer" in sent[-1]["choices"]
    sent.clear()

    asyncio.run(w.choice({"suggestionId": sid, "choice": "not_now"}))
    assert [m["type"] for m in sent] == ["watch:state", "pet:candidates"]
    assert sent[1]["open"] is True
    assert [c["key"] for c in sent[1]["candidates"]] == keys[1:3]  # the declined one is out, low odds or not
    assert w.muted_until == 0.0 and not w.off and w.offer is None


def test_steer_sends_the_adjusted_offer_and_the_agent_gets_the_words(monkeypatch):
    w, sent = _watch()
    key = "hr_linkedin_outreach"
    asyncio.run(w._offer(key))
    sid = sent[-1]["suggestionId"]
    monkeypatch.setattr(workflow_steer, "_steer_model", lambda name, steps, said: workflow_steer._Steered(steps=[*steps[:2], "Stop after two people"], note="Only the first two"))

    async def steer_then_wait():
        await w.choice({"suggestionId": sid, "choice": "steer", "editedText": "only the first two"})
        await w.steer_task
    asyncio.run(steer_then_wait())

    new = sent[-1]
    assert new["type"] == "pet:suggest" and new["suggestionId"] != sid
    assert new["steps"][-1]["label"] == "Stop after two people" and "Only the first two" in new["message"]

    async def no_run():
        return None
    monkeypatch.setattr(w, "_run", no_run)
    asyncio.run(w.choice({"suggestionId": sid, "choice": "accept"}))  # the old card's id no longer counts
    assert w.run is None
    asyncio.run(w.choice({"suggestionId": new["suggestionId"], "choice": "accept"}))
    assert "only the first two" in w.takeover_steer and "Stop after two people" in w.takeover_steer
    assert w.takeover_steps[-1]["label"] == "Stop after two people"


def test_steer_without_a_model_keeps_the_steps():
    def boom(*_a):
        raise RuntimeError("no key")
    orig, workflow_steer._steer_model = workflow_steer._steer_model, boom
    try:
        assert workflow_steer.steer("X", ["a", "b"], ["skip b"]) == {"steps": ["a", "b"], "note": "skip b"}
    finally:
        workflow_steer._steer_model = orig


def test_a_workflow_without_an_agent_is_offered_as_show_me_once():
    from brain.workflow_watch import AGENTS
    w, sent = _watch()
    key = next(k for k in w.M.wfs if k not in AGENTS)
    asyncio.run(w._offer(key))
    offer = sent[-1]
    assert offer["choices"] == ["learn", "not_now", "never"]  # no Accept, no steer field
    assert "can't do this one yet" in offer["message"] and "Shall I" not in offer["message"]
    sent.clear()

    asyncio.run(w.choice({"suggestionId": offer["suggestionId"], "choice": "learn"}))
    assert [m["type"] for m in sent] == ["watch:state"]  # the card closes, the list does not reopen
    assert w.run is None and w.offer is None and key in w.answered
