# ruff: noqa: E501
"""RunImpl over a fake page and a real (openpyxl) workbook: parking, rules, ledger, pause/cancel."""

import asyncio

from openpyxl import load_workbook

from brain.schema import Rule
from executor.ledger import Ledger
from executor.run import RunImpl
from executor.tests.helpers import (
    FakeBrowser,
    Recorder,
    excel_driver,
    make_plan,
    workbook_copy,
)

COMPANY_RULE = Rule(id="r-company", field="company", op="equals", value_from="lead.company", added_by="user")


def status_by_id(path):
    ws = load_workbook(path)["Leads"]
    return {r[0]: r[4] for r in ws.iter_rows(min_row=2, values_only=True)}


def build(tmp_path, *ids, browser=None, run_id="run-1", ledger=None, **kw):
    xlsx = workbook_copy(tmp_path)
    rec = Recorder()
    browser = browser or FakeBrowser()
    run = RunImpl(make_plan(*ids, run_id=run_id), rec, drivers=[browser, excel_driver(xlsx)],
                  ledger=ledger or Ledger(tmp_path / "ledger.json"), pace=0, **kw)
    return run, rec, browser, xlsx


def test_clean_leads_are_sent_verified_and_marked(tmp_path):
    run, rec, browser, xlsx = build(tmp_path, "L004", "L005")
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L004", "L005"] and not report.failed_ids
    assert [m for _, m in browser.sent] == ["Hi Priya, quick hello.", "Hi Tom, quick hello."]
    st = status_by_id(xlsx)
    assert st["L004"] == "Sent" and st["L005"] == "Sent" and st["L003"] in (None, "")
    assert report.seconds_saved_estimate > 0 and "2 of 2" in report.summary
    assert any(p.verified and p.record_id == "L004" for p in rec.progress)
    assert all(p.screen_point == (100.0, 200.0) for p in rec.progress if p.label.startswith("Click"))


def test_namesake_is_parked_and_the_run_continues(tmp_path):
    run, rec, browser, xlsx = build(tmp_path, "L003", "L004", "L005")
    answers = {}

    def on_q(q):  # the user answers only after the other rows were messaged
        answers["q"] = q

    rec.on_q = on_q

    async def go():
        task = asyncio.create_task(run.execute())
        for _ in range(200):  # wait until the other leads are done and Jan is parked
            await asyncio.sleep(0.02)
            if len(browser.sent) == 2 and "q" in answers:
                break
        assert [p for p, _ in browser.sent] == ["p-priya-nair", "p-tom-becker"]
        assert status_by_id(xlsx)["L003"] in (None, "")  # nothing written for the parked row
        q = answers["q"]
        assert q.blocking is False and q.reason == "several_matches" and q.record_id == "L003"
        assert {o["id"] for o in q.options} == {"p-jan-weber-kestrel", "p-jan-weber-brightwave"}
        best = next(o for o in q.options if o["id"] == "p-jan-weber-brightwave")
        assert "company matches" in best["matched"] and q.suggested_option_id == best["id"]
        run.answer(q.id, "p-jan-weber-brightwave")
        return await task

    report = asyncio.run(go())
    assert report.verified_ids == ["L003", "L004", "L005"] and report.questions_asked == 1
    assert ("p-jan-weber-brightwave", "Hi Jan, quick hello.") in browser.sent
    assert all(p != "p-jan-weber-kestrel" for p, _ in browser.sent)  # never the wrong namesake
    assert status_by_id(xlsx)["L003"] == "Sent"


def test_learned_rule_resolves_the_second_namesake(tmp_path):
    run, rec, browser, _xlsx = build(tmp_path, "L003", "L004", "L006")

    def on_q(q):  # user answers Jan and ticks "remember": answer + learned rule
        run.answer(q.id, "p-jan-weber-brightwave")
        run.add_rule(q.node_id, COMPANY_RULE)

    rec.on_q = on_q
    report = asyncio.run(run.execute())
    assert sorted(report.verified_ids) == ["L003", "L004", "L006"]
    assert report.questions_asked == 1 and report.rules_used == 1
    assert ("p-lena-fischer-lumen", "Hi Lena, quick hello.") in browser.sent
    assert any(p.record_id == "L006" and p.note == "used your rule" for p in rec.progress)


def test_skip_and_self_hand_the_record_back(tmp_path):
    for choice in ("skip", "self"):
        (tmp_path / choice).mkdir()
        run, rec, browser, _xlsx = build(tmp_path / choice, "L003", "L004", run_id=f"r-{choice}")
        rec.on_q = lambda q, run=run, choice=choice: run.answer(q.id, choice)
        report = asyncio.run(run.execute())
        assert report.handed_back_ids == ["L003"] and report.verified_ids == ["L004"]
        assert not any(p == "p-jan-weber-kestrel" for p, _ in browser.sent)


def test_unanswered_question_is_handed_back_never_guessed(tmp_path):
    run, _rec, browser, xlsx = build(tmp_path, "L003", "L004", park_timeout=0.2)
    report = asyncio.run(run.execute())
    assert report.handed_back_ids == ["L003"] and report.verified_ids == ["L004"]
    assert not any("jan-weber" in p for p, _ in browser.sent)
    assert status_by_id(xlsx)["L003"] in (None, "")


def test_missing_profile_parks_with_no_match(tmp_path):
    run, rec, browser, _xlsx = build(tmp_path, "L004", park_timeout=0.1)
    run.plan.records[0].fields["Name"] = "Nobody Here"
    report = asyncio.run(run.execute())
    assert rec.questions[0].reason == "no_match" and report.handed_back_ids == ["L004"]
    assert browser.sent == []


def test_status_is_never_written_when_delivery_is_not_verified(tmp_path):
    run, _rec, _browser, xlsx = build(tmp_path, "L004", browser=FakeBrowser(verify_ok=False))
    report = asyncio.run(run.execute())
    assert report.unknown_ids == ["L004"] and not report.verified_ids
    assert status_by_id(xlsx)["L004"] in (None, "")
    assert run.ledger.get("run-1", "L004")["state"] == "unknown"


def test_retry_with_the_same_run_id_does_not_send_twice(tmp_path):
    led = Ledger(tmp_path / "ledger.json")
    run1, _, b1, xlsx = build(tmp_path, "L004", ledger=led)
    asyncio.run(run1.execute())
    run2 = RunImpl(make_plan("L004", run_id="run-1"), Recorder(), drivers=[b2 := FakeBrowser(), excel_driver(xlsx)],
                   ledger=Ledger(tmp_path / "ledger.json"), pace=0)
    report = asyncio.run(run2.execute())
    assert len(b1.sent) == 1 and b2.sent == [] and b2.steps == []
    assert report.verified_ids == ["L004"]


def test_pending_ledger_entry_is_reconciled_not_resent(tmp_path):
    led = Ledger(tmp_path / "ledger.json")
    led.mark("run-1", "L004", "pending", target="p-priya-nair", text="Hi Priya, quick hello.")
    browser = FakeBrowser()
    run, _rec, _, xlsx = build(tmp_path, "L004", browser=browser, ledger=led)
    report = asyncio.run(run.execute())
    assert report.unknown_ids == ["L004"] and browser.sent == []  # message not found: hand to the user
    # ...but if the conversation shows it, the record is confirmed and only the Status is written
    browser2 = FakeBrowser()
    browser2.sent.append(("p-priya-nair", "Hi Priya, quick hello."))
    run2 = RunImpl(make_plan("L004"), Recorder(), drivers=[browser2, excel_driver(xlsx)],
                   ledger=Ledger(tmp_path / "ledger.json"), pace=0)
    led2 = run2.ledger
    led2.mark("run-1", "L004", "pending", target="p-priya-nair", text="Hi Priya, quick hello.")
    report2 = asyncio.run(run2.execute())
    assert report2.verified_ids == ["L004"] and len(browser2.sent) == 1
    assert status_by_id(xlsx)["L004"] == "Sent"


def test_verified_but_status_missing_is_completed_on_resume(tmp_path):
    led = Ledger(tmp_path / "ledger.json")
    led.mark("run-1", "L004", "verified", target="p-priya-nair", text="x")
    run, _rec, browser, xlsx = build(tmp_path, "L004", ledger=led)
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L004"] and browser.sent == [] and browser.steps == []
    assert status_by_id(xlsx)["L004"] == "Sent"


def test_cancel_counts_the_rest_as_skipped(tmp_path):
    run, rec, browser, xlsx = build(tmp_path, "L004", "L005", "L007")
    first = {"n": 0}
    orig = rec.on_progress

    async def on_progress(p):
        await orig(p)
        if p.verified:
            first["n"] += 1
            run.cancel()

    rec.on_progress = on_progress
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L004"] and report.skipped_ids == ["L005", "L007"]
    assert len(browser.sent) == 1 and status_by_id(xlsx)["L004"] == "Sent"


def test_pause_halts_between_steps_and_resume_continues(tmp_path):
    run, _rec, browser, _xlsx = build(tmp_path, "L004")

    async def go():
        run.pause()
        task = asyncio.create_task(run.execute())
        await asyncio.sleep(0.15)
        assert browser.steps == [] and not task.done()
        run.resume()
        return await task

    report = asyncio.run(go())
    assert report.verified_ids == ["L004"]


def test_empty_company_does_not_block_a_unique_profile(tmp_path):
    run, _rec, _browser, _xlsx = build(tmp_path, "L008")
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L008"]


def test_an_answer_resumes_the_parked_record_before_the_remaining_rows(tmp_path):
    run, rec, browser, _xlsx = build(tmp_path, "L003", "L004", "L005")
    rec.on_q = lambda q: run.answer(q.id, "p-jan-weber-brightwave")
    report = asyncio.run(run.execute())
    assert [p for p, _ in browser.sent] == ["p-jan-weber-brightwave", "p-priya-nair", "p-tom-becker"]
    assert sorted(report.verified_ids) == ["L003", "L004", "L005"]


def test_a_rule_added_after_parking_resolves_the_parked_record(tmp_path):
    run, rec, browser, _xlsx = build(tmp_path, "L006", "L004", "L005")

    def on_q(q):  # no answer; the user only approves a rule a moment later
        asyncio.get_running_loop().call_later(0.05, run.add_rule, q.node_id, COMPANY_RULE)

    cleared = []

    async def on_cleared(qid, rid):
        cleared.append((qid, rid))

    rec.on_q = on_q
    rec.on_question_cleared = on_cleared
    report = asyncio.run(run.execute())
    assert sorted(report.verified_ids) == ["L004", "L005", "L006"] and report.questions_asked == 1
    assert cleared == [(rec.questions[0].id, "L006")]  # the pet drops the card: nobody answered it
    assert ("p-lena-fischer-lumen", "Hi Lena, quick hello.") in browser.sent


def test_irreversible_send_needs_the_preflight_approval(tmp_path):
    """Rule 8: a record without an approved draft is handed back at the send, never sent."""
    run, _rec, browser, xlsx = build(tmp_path, "L004", "L005")
    del run.plan.drafts["L005"]  # approved only L004 in the preflight
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L004"] and report.handed_back_ids == ["L005"]
    assert len(browser.sent) == 1
    assert status_by_id(xlsx)["L005"] in (None, "")


def test_selector_miss_is_recovered_by_a_later_lane_and_reported(tmp_path):
    """Rule 6: when the selector lane cannot find the Message button, the vision lane acts; Progress
    says so ("via vision") and the record is still verified."""
    from executor.drivers import StepError
    from executor.drivers import StepResult as Act
    from executor.lanes import SelectorLane

    browser = FakeBrowser()
    real_execute = browser.execute

    async def altered(node, ctx):  # L007-like: no message-button testid on this profile
        if ((node.target.hints or {}) if node.target else {}).get("testid") == "message-button":
            raise StepError("target not found: message-button")
        return await real_execute(node, ctx)

    browser.execute = altered

    class Vision:
        name = "vision"
        acts = 0

        async def observe(self, node, ctx):
            return {}

        async def act(self, node, ctx):
            if node.verb not in ("click", "submit", "input", "paste"):
                return None
            Vision.acts += 1
            await ctx.announce((300.0, 400.0))
            browser.dialog = True
            return Act(True, 'vision (model-text): button "Start a chat"', via="vision")

        async def verify(self, check, node, ctx, pre):
            return True

    excel = excel_driver(workbook_copy(tmp_path))
    run, rec, _b, _x = build(tmp_path, "L004", browser=browser,
                             lanes=[SelectorLane(browser, excel), Vision()])
    report = asyncio.run(run.execute())
    assert report.verified_ids == ["L004"] and Vision.acts == 1
    assert any(p.note == "via vision" and p.node_id == "n6" for p in rec.progress)
    assert any(r["via"] == "vision" and r["node_id"] == "n6" for r in report.results)


def test_unexpected_dialog_parks_the_row_with_its_own_reason_and_nothing_is_sent(tmp_path):
    """A failed verify + the popup check saying yes: the row is parked (unexpected_screen), never clicked on."""
    from executor.drivers import StepResult as Act
    from executor.lanes import SelectorLane

    browser = FakeBrowser()

    class Blocked(SelectorLane):
        async def verify(self, check, node, ctx, pre):
            return node.id != "n6"  # after "Open Message" the expected composer never shows

        async def detect_popup(self, node, ctx):
            return "an unexpected dialog seems to block the page (p=0.95)"

    excel = excel_driver(workbook_copy(tmp_path))
    run, rec, _b, xlsx = build(tmp_path, "L004", browser=browser, park_timeout=0.2,
                               lanes=[Blocked(browser, excel)])
    report = asyncio.run(run.execute())
    q = rec.questions[0]
    assert q.reason == "unexpected_screen" and q.record_id == "L004" and q.node_id == "n6" and q.options == []
    assert browser.sent == [] and report.handed_back_ids == ["L004"] and status_by_id(xlsx)["L004"] in (None, "")
    assert Act  # (import kept local to this test)


def test_profile_suggestion_comes_from_decide_and_the_user_still_confirms(tmp_path, monkeypatch):
    from ai.decisions import Answer

    calls = []

    def decide(text, questions, images):
        calls.append((text, questions[0].choices))
        return {"profile": Answer(type="choice", name="profile", choice="p-jan-weber-kestrel", confidence=0.8)}

    import executor.run as run_mod

    real = run_mod.question_options
    monkeypatch.setattr(run_mod, "question_options", lambda d, rec: (real(d, rec)[0], None))  # no evidence winner
    run, rec, browser, _x = build(tmp_path, "L003", park_timeout=0.2, decide=decide)
    asyncio.run(run.execute())
    q = rec.questions[0]
    assert q.suggested_option_id == "p-jan-weber-kestrel" and browser.sent == []  # suggested, not sent
    assert len(calls) == 1 and "<untrusted>" in calls[0][0] and calls[0][1][-1] == "none"


def test_profile_suggestion_ignores_doubt_none_and_failures():
    from ai.decisions import Answer
    from executor.suggest import suggest_profile
    from executor.tests.helpers import records

    rec = records("L003")[0]
    opts = [{"id": "a", "title": "Jan Weber · X"}, {"id": "b", "title": "Jan Weber · Y"}]

    def ans(**kw):
        return lambda text, qs, imgs: {"profile": Answer(type=kw.pop("type", "choice"), name="profile", **kw)}

    def boom(*_a):
        raise RuntimeError("down")

    assert asyncio.run(suggest_profile(ans(choice="b", confidence=0.9), rec, opts)) == "b"
    for bad in (ans(choice="b", confidence=0.5), ans(choice="none", confidence=0.9),
                ans(choice="zzz", confidence=0.9), ans(type="refusal"), boom, None):
        assert asyncio.run(suggest_profile(bad, rec, opts)) is None
    assert asyncio.run(suggest_profile(ans(choice="a", confidence=0.9), rec, opts[:1])) is None  # one option: no call


def test_options_less_park_accepts_skip_and_self(tmp_path):
    """missing_input / unexpected_screen questions have no options: "skip" and "self" still hand the
    row back (no timeout needed) and nothing is sent."""
    from executor.lanes import SelectorLane

    for choice in ("skip", "self"):
        d = tmp_path / choice
        d.mkdir()
        browser = FakeBrowser()

        class Blocked(SelectorLane):
            async def verify(self, check, node, ctx, pre):
                return node.id != "n6"

            async def detect_popup(self, node, ctx):
                return "an unexpected dialog"

        excel = excel_driver(workbook_copy(d))
        run, rec, _b, xlsx = build(d, "L004", browser=browser, park_timeout=None,
                                   lanes=[Blocked(browser, excel)])
        rec.on_q = lambda q, run=run, choice=choice: run.answer(q.id, choice)
        report = asyncio.run(asyncio.wait_for(run.execute(), 5))
        assert rec.questions[0].options == [] and report.handed_back_ids == ["L004"]
        assert browser.sent == [] and status_by_id(xlsx)["L004"] in (None, "")


def test_park_timeout_comes_from_env(tmp_path, monkeypatch):
    from executor.run import park_timeout_from_env

    monkeypatch.delenv("PET_PARK_TIMEOUT_S", raising=False)
    assert park_timeout_from_env() == 30.0
    monkeypatch.setenv("PET_PARK_TIMEOUT_S", "0.1")
    run, _rec, _b, _x = build(tmp_path, "L004")
    assert run.park_timeout == 0.1
    monkeypatch.setenv("PET_PARK_TIMEOUT_S", "0")
    assert park_timeout_from_env() is None


def test_a_record_sent_by_an_earlier_run_is_never_sent_again(tmp_path):
    """Run 1 delivered L004 but its Status write failed; run 2 (new run_id, same sheet) skips it."""
    led = Ledger(tmp_path / "ledger.json")
    run1, _, b1, xlsx = build(tmp_path, "L004", ledger=led, run_id="run-a")
    asyncio.run(run1.execute())
    assert len(b1.sent) == 1
    from openpyxl import load_workbook
    wb = load_workbook(xlsx)
    for row in wb["Leads"].iter_rows(min_row=2):
        if row[0].value == "L004":
            row[4].value = None  # as if the Status write never landed
    wb.save(xlsx)
    run2 = RunImpl(make_plan("L004", run_id="run-b"), Recorder(), drivers=[b2 := FakeBrowser(), excel_driver(xlsx)],
                   ledger=Ledger(tmp_path / "ledger.json"), pace=0)
    report = asyncio.run(run2.execute())
    assert b2.sent == [] and report.skipped_ids == ["L004"]
    assert any("earlier run" in (r.get("note") or "") for r in report.results)


def test_an_unconfirmed_send_of_an_earlier_run_is_checked_never_resent(tmp_path):
    """SPEC A5: the earlier run crashed after the click (pending) and the new run has a new run_id."""
    for delivered in (False, True):
        path = tmp_path / str(delivered)
        path.mkdir()
        led = Ledger(path / "ledger.json")
        led.mark("run-a", "L004", "pending", target="p-priya-nair", text="Hi Priya, quick hello.",
                 source=make_plan("L004").source_id, record="L004")
        browser = FakeBrowser()
        if delivered:
            browser.sent.append(("p-priya-nair", "Hi Priya, quick hello."))
        run, _rec, _, xlsx = build(path, "L004", browser=browser, ledger=led, run_id="run-b")
        report = asyncio.run(run.execute())
        assert len(browser.sent) == int(delivered) and browser.steps == []  # nothing new was sent
        assert (report.verified_ids if delivered else report.unknown_ids) == ["L004"]
        assert status_by_id(xlsx)["L004"] == ("Sent" if delivered else None)


def test_a_step_no_lane_can_do_parks_the_lead_and_try_again_finishes_it(tmp_path):
    """L007-like page without a Message button and no vision lane: the lead is not dropped as
    "failed". The user is asked; "Try again" (after fixing the page) reruns it, "self" hands it back,
    and no answer hands it back. Nothing is sent before an answer."""
    from executor.drivers import StepError

    def altered_browser(broken):
        browser = FakeBrowser()
        real_execute = browser.execute

        async def execute(node, ctx):
            if broken[0] and ctx.record.id == "L004" and ((node.target.hints or {}) if node.target else {}).get("testid") == "message-button":
                raise StepError("target not found: message-button")
            return await real_execute(node, ctx)

        browser.execute = execute
        return browser

    # Try again: the page is fixed before the answer, the second attempt sends
    broken = [True]
    d = tmp_path / "retry"
    d.mkdir()
    run, rec, browser, xlsx = build(d, "L004", "L005", browser=altered_browser(broken), park_timeout=None)

    def on_q(q):
        assert browser.sent == [] or all("Priya" not in m for _, m in browser.sent)
        broken[0] = False
        run.answer(q.id, "retry")

    rec.on_q = on_q
    report = asyncio.run(asyncio.wait_for(run.execute(), 5))
    q = rec.questions[0]
    assert q.reason == "unexpected_screen" and q.record_id == "L004" and q.node_id == "n6"
    assert [o["id"] for o in q.options] == ["retry"] and "Priya Nair" in q.text
    assert not report.failed_ids and sorted(report.verified_ids) == ["L004", "L005"]
    assert status_by_id(xlsx)["L004"] == "Sent"

    # no answer: handed back, never sent, the other lead still goes out
    d = tmp_path / "timeout"
    d.mkdir()
    run, rec, browser, xlsx = build(d, "L004", "L005", browser=altered_browser([True]), park_timeout=0.2)
    report = asyncio.run(run.execute())
    assert report.handed_back_ids == ["L004"] and report.verified_ids == ["L005"] and not report.failed_ids
    assert all("Priya" not in m for _, m in browser.sent) and status_by_id(xlsx)["L004"] in (None, "")


def test_a_step_after_a_verified_send_that_misses_never_parks_the_delivered_lead(tmp_path):
    """A stray click recorded after Send (e.g. a dialog the human clicked) cannot be found on the
    next page: the message is already delivered, so the lead is verified and marked Sent, not parked."""
    from brain.schema import SopNode
    from executor.drivers import StepError
    from executor.tests.helpers import t

    browser = FakeBrowser()
    real_execute = browser.execute

    async def execute(node, ctx):
        if node.id == "n8b":
            raise StepError("target not found: stray-dialog")
        return await real_execute(node, ctx)

    browser.execute = execute
    run, rec, _b, xlsx = build(tmp_path, "L004", "L005", browser=browser, park_timeout=0.2)
    stray = SopNode(id="n8b", goal="Click the dialog", type="EXECUTE", app_class="browser", verb="click",
                    target=t("other", "stray-dialog"))
    run.nodes.insert(next(k for k, n in enumerate(run.nodes) if n.id == "n8") + 1, stray)
    report = asyncio.run(run.execute())
    assert rec.questions == [] and not report.handed_back_ids and not report.failed_ids
    assert report.verified_ids == ["L004", "L005"]
    st = status_by_id(xlsx)
    assert st["L004"] == "Sent" and st["L005"] == "Sent"
