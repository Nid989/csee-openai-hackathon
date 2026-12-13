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
    w, sent = _watch()
    key = next(k for k in w.M.wfs if not w.runnable(k))  # the bank: no agent, no demo app for the generic runner
    asyncio.run(w._offer(key))
    offer = sent[-1]
    assert offer["choices"] == ["learn", "not_now", "never"]  # no Accept, no steer field
    assert "can't do this one yet" in offer["message"] and "Shall I" not in offer["message"]
    sent.clear()

    asyncio.run(w.choice({"suggestionId": offer["suggestionId"], "choice": "learn"}))
    assert [m["type"] for m in sent] == ["watch:state"]  # the card closes, the list does not reopen
    assert w.run is None and w.offer is None and key in w.answered


def _feed_form(live, t, doc, bundle, url, screen, fields):
    """One round by hand: the document, then the form, then its fields (no decision model)."""
    for e in [dict(kind="window", bundle="com.apple.Preview", title=doc, url=None),
              dict(kind="window", bundle=bundle, title="", url=url),
              dict(kind="ax_tree", heading="", labels=list(live.M.screens[screen]["labels"])),
              *[dict(kind="ax_value", label=f["label"], shape=f["shape"], value=None) for f in fields]]:
        t += 3
        live.feed({**e, "t": t})
    live.flush()
    return t


def test_after_x_another_workflow_that_becomes_definitive_is_offered():
    from brain import workflow_model as wm
    w, sent = _watch()
    w.live = wm.Live(w.M, seq_gate=True)  # no decision model in tests
    M = w.M
    inv = M.wfs["invoice_to_erp"]["fields"]["erp_invoice_new"][:4]
    t = _feed_form(w.live, 0, "INV-1001.pdf", "com.google.Chrome", "http://127.0.0.1:8792/invoices/new", "erp_invoice_new", inv)
    asyncio.run(w._react())
    assert sent[-1]["type"] == "pet:suggest" and sent[-1]["workflowKey"] == "invoice_to_erp"
    asyncio.run(w.choice({"suggestionId": sent[-1]["suggestionId"], "choice": "not_now"}))

    bank = M.screens["bank_transfer_new"]
    _feed_form(w.live, t, "INV-1002.pdf", bank["bundle"], f"https://{bank['host']}/transfers/new", "bank_transfer_new",
               M.wfs["pay_invoice_bank"]["fields"]["bank_transfer_new"])
    sent.clear()
    asyncio.run(w._react())
    offers = [m for m in sent if m["type"] == "pet:suggest"]
    assert [m["workflowKey"] for m in offers] == ["pay_invoice_bank"]


def test_x_after_a_round_by_hand_keeps_the_list_open():
    """HR: the outreach is offered after the first Connect by hand (finished). X must not be undone by the fresh session."""
    import time
    w, sent = _watch()
    key = "hr_linkedin_outreach"
    w.live.finished.add(key)
    w.live.p.update({key: 0.97})
    asyncio.run(w._offer(key))
    asyncio.run(w.choice({"suggestionId": sent[-1]["suggestionId"], "choice": "not_now"}))
    assert sent[-1]["type"] == "pet:candidates" and sent[-1]["open"] and sent[-1]["candidates"]
    sent.clear()
    w.reset_at = time.time() - 1  # the 4 s after the finish have passed
    for _ in range(2):  # two looks: a reset in the first would empty the list in the second
        asyncio.run(w._react())
    assert not [m for m in sent if m["type"] == "pet:candidates" and not m["candidates"]]
    assert w.declined == key


def test_the_list_after_x_keeps_the_odds_of_the_moment_of_the_x():
    w, sent = _watch()
    keys = ["invoice_to_erp", *[k for k in w.M.wfs if k != "invoice_to_erp"][:2]]
    w.live.p.update({keys[0]: 0.90, keys[1]: 0.06, keys[2]: 0.04})
    asyncio.run(w._offer(keys[0]))
    asyncio.run(w.choice({"suggestionId": sent[-1]["suggestionId"], "choice": "not_now"}))
    assert [c["p"] for c in sent[-1]["candidates"]] == [0.06, 0.04]  # not the 0 % of the fresh session
    sent.clear()
    asyncio.run(w._candidates())  # the next look: same list, same odds, nothing new to send
    assert sent == []


def test_no_recogniser_offer_while_the_server_shows_its_own_card():
    w, sent = _watch()
    w.other_busy = lambda: True
    w.live.offered = (1.0, "invoice_to_erp")
    asyncio.run(w._react())
    assert not [m for m in sent if m["type"] == "pet:suggest"] and w.offer is None


def test_a_dropped_card_does_not_keep_recognition_quiet():
    w, _sent = _watch()
    asyncio.run(w._offer("invoice_to_erp"))
    w.forget_offer()  # the pet reconnected: its card is gone
    assert w.offer is None and w.sent_cands == ()
    w.off = True
    w.reset_offers()  # demo restart: "never" is forgotten too
    assert not w.off and not w.answered


def test_stop_while_the_agent_starts_does_not_crash_and_stops_it():
    w, _sent = _watch()
    w.run = {"id": "starting"}
    assert asyncio.run(w.cancel_run("cancel")) is True
    assert w.run["cancel"] is True


def test_after_the_agent_the_pet_goes_back_to_watching(monkeypatch):
    from brain import recipe_live, workflow_watch
    w, sent = _watch()

    async def takeover(self):
        await self.send({"type": "run:done", "runId": "rc-run-x"})
    monkeypatch.setattr(recipe_live.RecipeWatch, "_run", takeover)
    monkeypatch.setattr(workflow_watch, "DONE_HOLD_S", 0)
    asyncio.run(w._run())
    assert [m["type"] for m in sent] == ["run:done", "watch:state"]


def test_no_invoice_offer_or_guess_once_every_invoice_is_booked(monkeypatch):
    """The loop after a run: the person stays in the ERP, recognition sees the invoice workflow again, but nothing is left to book."""
    from brain import workflow_watch
    w, _sent = _watch()
    monkeypatch.setattr(workflow_watch, "invoices_left", lambda: 0)
    assert asyncio.run(w._nothing_left("invoice_to_erp")) is True
    assert asyncio.run(w._nothing_left("hr_linkedin_outreach")) is False
    w.left_at = 0.0
    monkeypatch.setattr(workflow_watch, "invoices_left", lambda: 2)  # new PDFs in the folder: offered again
    assert asyncio.run(w._nothing_left("invoice_to_erp")) is False
    w.left_at = 0.0
    monkeypatch.setattr(workflow_watch, "invoices_left", lambda: None)  # ERP not reachable: no reason to hold back
    assert asyncio.run(w._nothing_left("invoice_to_erp")) is False


def test_agent_click_points_move_the_pets_marble(monkeypatch):
    """The agents print x, y (screen points) per action; the pet gets them as screen fractions in run:progress."""
    import sys

    from brain.recipe_live import RecipeWatch
    w, sent = _watch()
    monkeypatch.setattr(RecipeWatch, "screen", staticmethod(lambda: (1000.0, 500.0)))
    script = 'print(\'@@ {"label": "Click Save", "row": "R1", "done": 0, "total": 1, "x": 250, "y": 400}\'); print(\'@@ {"end": true, "results": []}\')'
    w.takeover_module, w.takeover_steps = None, [{"id": "s1", "label": "Save"}]
    real = asyncio.create_subprocess_exec

    async def fake_exec(*_a, **kw):
        return await real(sys.executable, "-c", script, **kw)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(RecipeWatch._run(w))
    prog = [m for m in sent if m["type"] == "run:progress"][-1]
    assert sent[0]["type"] == "run:progress" and sent[0]["steps"] and sent[0]["done"] == 0  # at once: the pet glows before the first action
    assert prog["target"] == {"fx": 0.25, "fy": 0.8}
    assert sent[-1]["type"] == "run:done"
