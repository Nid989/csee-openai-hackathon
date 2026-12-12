# ruff: noqa: E501
"""Lanes (API -> selector -> vision) and the observe -> act -> verify step loop, over fake pages and fake lanes."""

import asyncio
from pathlib import Path

import pytest

from brain.schema import Check, SopNode, ValueRef
from executor.api_lane import ApiLane, ExcelApiAdapter, MockSiteAdapter
from executor.drivers import BrowserDriver, DriverUnavailable, StepCtx, StepError
from executor.drivers import StepResult as ActResult
from executor.lanes import SelectorLane, default_lanes
from executor.step_loop import StepResult, default_checks, run_step
from executor.tests.helpers import make_plan, t
from executor.vision_lane import VisionLane, VisionPick, VisionPoint


def run(coro):
    return asyncio.run(coro)


def make_ctx(**kw) -> StepCtx:
    plan = make_plan("L004")
    return StepCtx(plan, plan.records[0], **kw)


def node(verb="click", **kw) -> SopNode:
    fields = {"target": t("button", "go", "Go"), "app_class": "browser", **kw}
    return SopNode(id="n", goal="Do the thing", type="EXECUTE", verb=verb, **fields)


class FakeLane:
    """act: 'ok' | None (not applicable) | 'fail' (ok=False) | 'raise' | 'unavailable'; verify: bool or callable."""

    def __init__(self, name, act="ok", verify=True, state=None, on_act=None):
        self.name, self._act, self._verify, self.state, self.on_act = name, act, verify, state or {}, on_act
        self.acts, self.checks, self.observed = 0, [], 0

    async def observe(self, node, ctx):
        self.observed += 1
        return self.state

    async def act(self, node, ctx):
        self.acts += 1
        if self.on_act:
            self.on_act()
        if self._act is None:
            return None
        if self._act == "raise":
            raise StepError("boom")
        if self._act == "unavailable":
            raise DriverUnavailable("chrome is gone")
        return ActResult(self._act == "ok", "did it" if self._act == "ok" else "could not", via=self.name)

    async def verify(self, check, node, ctx, pre):
        self.checks.append((check, pre))
        return self._verify(check) if callable(self._verify) else self._verify


async def yes(_node, _ctx):
    return True


async def no(_node, _ctx):
    return False


# ------------------------------------------------------------------ step loop

def test_first_lane_that_acts_and_verifies_wins_and_later_lanes_stay_idle():
    a, b, c = FakeLane("api", act=None), FakeLane("selector"), FakeLane("vision")
    res = run(run_step(node(), make_ctx(), [a, b, c]))
    assert (res.ok, res.lane, res.verified, res.status) == (True, "selector", True, "done")
    assert (a.acts, b.acts, c.acts) == (1, 1, 0)
    assert res.attempts == ["api: not applicable", "selector: ok"]


def test_failed_verify_falls_through_to_the_next_lane():
    a, b = FakeLane("api", verify=False), FakeLane("selector")
    res = run(run_step(node(), make_ctx(), [a, b]))
    assert (res.ok, res.lane) == (True, "selector")
    assert a.acts == 1 and b.acts == 1
    assert res.attempts[0].startswith("api: verify failed")


def test_act_error_and_not_ok_fall_through_and_all_failing_is_reported():
    lanes = [FakeLane("api", act="raise"), FakeLane("selector", act="fail"), FakeLane("vision", verify=False)]
    res = run(run_step(node(), make_ctx(), lanes))
    assert (res.ok, res.status, res.verified) == (False, "failed", False)
    assert len(res.attempts) == 3 and "boom" in res.attempts[0] and "could not" in res.attempts[1]


def test_every_lane_observes_before_any_acts_and_verify_gets_the_pre_state():
    seen = []
    a = FakeLane("api", act=None, state={"x": 1}, on_act=lambda: seen.append(("api.act", b.observed)))
    b = FakeLane("selector", state={"url": "u0"})
    run(run_step(node(), make_ctx(), [a, b]))
    assert seen == [("api.act", 1)]  # selector had already observed when the api lane acted
    assert b.checks[0][1] == {"url": "u0"}


def test_default_check_per_verb():
    ctx = make_ctx()
    c = default_checks(node("input", target=t("textfield", "q", "Search"), slot=ValueRef(kind="constant", source="Priya")), ctx)
    assert (c[0].kind, c[0].value) == ("field_equals", "Priya")
    assert default_checks(node("click"), ctx)[0].kind == "state_changed"
    assert default_checks(node("submit"), ctx)[0].kind == "state_changed"
    nav = default_checks(node("navigate", target=None, domain="http://127.0.0.1:8790/"), ctx)
    assert (nav[0].kind, nav[0].value) == ("url_contains", "http://127.0.0.1:8790/")
    w = default_checks(node("write_field", app_class="spreadsheet", target=None, field="Status",
                            slot=ValueRef(kind="constant", source="Sent")), ctx)
    assert (w[0].kind, w[0].field, w[0].value) == ("field_equals", "Status", "Sent")
    assert default_checks(node("read_field", target=None), ctx) == []


def test_default_check_is_judged_through_the_lane_that_acted():
    lane = FakeLane("selector")
    n = node("input", target=t("textfield", "q", "Search"), slot=ValueRef(kind="constant", source="Priya"))
    res = run(run_step(n, make_ctx(), [lane]))
    assert res.verified and lane.checks[0][0].kind == "field_equals" and lane.checks[0][0].value == "Priya"


def test_node_expect_replaces_the_default_and_a_verb_without_checks_is_ok_but_unverified():
    lane = FakeLane("selector")
    n = node("click", expect=[Check(kind="url_contains", value="/profile/")])
    run(run_step(n, make_ctx(), [lane]))
    assert [c.kind for c, _ in lane.checks] == ["url_contains"]
    lane2 = FakeLane("selector")
    res = run(run_step(node("read_field", target=None), make_ctx(), [lane2]))
    assert (res.ok, res.verified, lane2.checks) == (True, False, [])


def test_irreversible_is_blocked_when_confirm_says_no_or_is_missing():
    for confirm in (no, None):
        lane = FakeLane("api")
        res = run(run_step(node(risk="irreversible"), make_ctx(), [lane], confirm))
        assert (res.ok, res.status, lane.acts) == (False, "handed_back", 0)


def test_irreversible_runs_after_confirm_and_never_falls_through_after_acting():
    asked = []

    async def confirm(n, _ctx):
        asked.append(n.id)
        return True

    a, b = FakeLane("api", verify=False), FakeLane("selector")
    res = run(run_step(node(risk="irreversible"), make_ctx(), [a, b], confirm))
    assert asked == ["n"] and (res.ok, res.status, res.lane) == (False, "failed", "api")
    assert (a.acts, b.acts) == (1, 0)  # a second lane would send twice
    # an error that may have dispatched stops too; one that provably did not (StepError) goes on
    c, d = FakeLane("api", act="raise"), FakeLane("selector")
    assert run(run_step(node(risk="irreversible"), make_ctx(), [c, d], confirm)).ok is True


def test_cancel_is_honoured_before_every_phase():
    ev = asyncio.Event()
    ev.set()
    a = FakeLane("api")
    res = run(run_step(node(), make_ctx(), [a], cancel=ev))
    assert (res.status, a.observed, a.acts) == ("cancelled", 0, 0)

    ev = asyncio.Event()  # cancelled while the first lane acts: no verify, no second lane
    a, b = FakeLane("api", act="fail", on_act=ev.set), FakeLane("selector")
    res = run(run_step(node(), make_ctx(), [a, b], cancel=ev))
    assert (res.status, a.checks, b.acts) == ("cancelled", [], 0)

    ev = asyncio.Event()  # cancelled after act, before verify
    a = FakeLane("api", on_act=ev.set)
    res = run(run_step(node(), make_ctx(), [a], cancel=ev))
    assert (res.status, res.ok, a.checks) == ("cancelled", False, [])

    ev = asyncio.Event()  # cancelled while the human is asked to confirm an irreversible step
    async def confirm_then_cancel(_n, _c):
        ev.set()
        return True
    a = FakeLane("api")
    res = run(run_step(node(risk="irreversible"), make_ctx(), [a], confirm_then_cancel, ev))
    assert (res.status, a.acts) == ("cancelled", 0)


def test_all_lanes_unavailable_raises_so_the_run_can_abort():
    with pytest.raises(DriverUnavailable):
        run(run_step(node(), make_ctx(), [FakeLane("api", act=None), FakeLane("selector", act="unavailable")]))
    lanes = [FakeLane("selector", act="unavailable"), FakeLane("vision", act="fail")]
    assert run(run_step(node(), make_ctx(), lanes)).ok is False  # another lane really tried: no abort


def test_decide_is_not_a_lane_job():
    n = SopNode(id="d", goal="Pick", type="DECIDE")
    assert run(run_step(n, make_ctx(), [FakeLane("api")])).ok is False


# ------------------------------------------------------------------ selector lane (wraps the real drivers)

class FakeLoc:
    def __init__(self, value="", n=1):
        self.value, self.n, self.first = value, n, self

    async def count(self):
        return self.n

    async def is_visible(self):
        return True

    async def evaluate(self, _js):
        return True

    async def input_value(self):
        return self.value

    async def inner_text(self):
        return self.value


class FakePage:
    def __init__(self, snapshot=None, click_changes_page=True):
        self.url, self.sig = "http://127.0.0.1:8790/", 0
        self.snapshot, self.click_changes_page = snapshot or [], click_changes_page
        self.clicks, self.keys, self.typed, self.testids = [], [], [], {}
        self.mouse, self.keyboard = self, self

    def is_closed(self):
        return False

    async def evaluate(self, js):
        if "outerHeight" in js:
            return {"oh": 900, "ih": 800, "ow": 1400, "iw": 1400, "sx": 10, "sy": 20}
        return str(self.sig)

    def locator(self, _sel):
        page = self

        class Body:
            async def aria_snapshot_json(self, boxes=False):
                return page.snapshot

        return Body()

    def get_by_test_id(self, tid):
        return self.testids.get(tid, FakeLoc(n=0))

    async def click(self, x, y):  # page.mouse.click
        self.clicks.append((x, y))
        if self.click_changes_page:
            self.sig += 1

    async def press(self, key):  # page.keyboard.press
        self.keys.append(key)

    async def insert_text(self, text):  # page.keyboard.insert_text
        self.typed.append(text)
        self.sig += 1

    async def screenshot(self, type="png", scale="css", path=None):
        png = b"\x89PNG fake"
        if path:
            Path(path).write_bytes(png)
        return png


class FakeBrowserDriver:
    name = "cdp"

    def __init__(self, page, ok=True):
        self._page, self.ok, self.executed = page, ok, 0

    def can_handle(self, app_class, node):
        return (app_class or "browser") == "browser"

    async def page(self, ctx=None):
        return self._page

    async def locate(self, target, ctx, timeout=None):
        return FakeLoc("hello")

    async def execute(self, node, ctx):
        self.executed += 1
        self._page.sig += 1 if self.ok else 0
        return ActResult(True, via=self.name)

    async def verify(self, check, ctx):
        return True


def test_selector_lane_state_changed_compares_to_the_pre_state():
    page = FakePage()
    lane = SelectorLane(FakeBrowserDriver(page), None, settle=0.05)
    n = node()
    ctx = make_ctx()
    pre = run(lane.observe(n, ctx))
    assert pre["url"] == page.url and pre["target_visible"] is True and pre["field_value"] == "hello"
    assert run(lane.verify(Check(kind="state_changed"), n, ctx, pre)) is False  # nothing happened
    page.sig += 1
    assert run(lane.verify(Check(kind="state_changed"), n, ctx, pre)) is True


def test_selector_lane_acts_through_the_driver_and_skips_what_it_cannot_handle():
    drv = FakeBrowserDriver(FakePage())
    lane = SelectorLane(drv, None, settle=0.05)
    res = run(run_step(node(), make_ctx(), [lane]))
    assert (res.ok, res.lane, drv.executed) == (True, "selector", 1)
    sheet = node("write_field", app_class="spreadsheet", target=None, field="Status",
                 slot=ValueRef(kind="constant", source="Sent"))
    assert run(lane.act(sheet, make_ctx())) is None  # no excel driver: not applicable


# ------------------------------------------------------------------ API lane

class FakeSite:
    def __init__(self, refuse=False, down=False):
        self.state, self.calls, self.refuse, self.down = {}, [], refuse, down

    async def http(self, method, url, body=None):
        self.calls.append((method, url.split("8790")[-1], body))
        if self.down:
            raise ConnectionRefusedError("nope")
        if method == "POST":
            if self.refuse:
                return {"ok": False, "status": 400}
            self.state.setdefault(body["profile_id"], []).append({"text": body["text"]})
            return {"ok": True}
        return {"conversations": self.state}


def send_node(**kw) -> SopNode:
    fields = {"expect": [Check(kind="target_visible", target=t("other", "msg-sent"))], "domain": "network.demo", **kw}
    return node(risk="irreversible", target=t("button", "send-button", "Send"), **fields)


def api(site) -> ApiLane:
    return ApiLane([MockSiteAdapter("http://127.0.0.1:8790", http=site.http)])


def test_api_lane_sends_over_http_and_is_verified_against_the_api_state():
    site = FakeSite()
    selector = FakeLane("selector")
    ctx = make_ctx()
    ctx.selected, ctx.message_text = "p-anna-keller", "Hi Priya, quick hello."
    res = run(run_step(send_node(), ctx, [api(site), selector], yes))
    assert (res.ok, res.lane, res.verified) == (True, "api", True)
    assert ("POST", "/api/send", {"profile_id": "p-anna-keller", "text": "Hi Priya, quick hello."}) in site.calls
    assert selector.acts == 0


def test_api_lane_is_not_applicable_without_a_chosen_profile_or_on_another_site():
    site = FakeSite()
    selector = FakeLane("selector")
    res = run(run_step(send_node(), make_ctx(), [api(site), selector], yes))  # ctx.selected is None
    assert res.lane == "selector" and site.calls == []
    ctx = make_ctx()
    ctx.selected, ctx.message_text = "p-1", "hi"
    other = send_node(domain="other.example")
    assert run(api(site).act(other, ctx)) is None


def test_api_refusal_falls_through_but_unreachable_site_before_dispatch_does_too():
    for site in (FakeSite(refuse=True), FakeSite(down=True)):
        ctx = make_ctx()
        ctx.selected, ctx.message_text = "p-1", "hi"
        selector = FakeLane("selector")
        res = run(run_step(send_node(), ctx, [api(site), selector], yes))
        assert (res.lane, selector.acts) == ("selector", 1), res.attempts


class FakeBook:
    workbook = "leads.xlsx"

    def __init__(self):
        self.cells = {}

    async def write_field(self, record_id, header, value, row_hint=None, name=None):
        self.cells[(record_id, header)] = value
        return value

    async def read_cell(self, record_id, header, row_hint=None):
        return self.cells.get((record_id, header), "")


def sheet_node(value="Done") -> SopNode:
    return SopNode(id="w", goal="Mark", type="EXECUTE", app_class="spreadsheet", verb="write_field",
                   field="Status", slot=ValueRef(kind="constant", source=value))


def test_excel_adapter_writes_through_applescript_only_when_excel_has_the_workbook_open():
    book, flags = FakeBook(), {"open": True}

    async def available(_wb):
        return flags["open"]

    lane = ApiLane([ExcelApiAdapter(lambda _ctx: book, available)])
    ctx = make_ctx()
    res = run(run_step(sheet_node(), ctx, [lane, FakeLane("selector")]))
    assert (res.ok, res.lane, res.verified) == (True, "api", True)
    assert book.cells == {("L004", "Status"): "Done"}
    flags["open"] = False
    sel = FakeLane("selector")
    res = run(run_step(sheet_node(), ctx, [lane, sel]))
    assert (res.lane, sel.acts) == ("selector", 1)  # Excel not open: openpyxl via the selector lane


def test_excel_adapter_refuses_sent_before_the_delivery_is_verified():
    async def available(_wb):
        return True

    book = FakeBook()
    lane = ApiLane([ExcelApiAdapter(lambda _ctx: book, available)])
    ctx = make_ctx()
    res = run(run_step(sheet_node("Sent"), ctx, [lane]))
    assert res.ok is False and book.cells == {} and "refused" in res.note
    ctx.verified = True
    assert run(run_step(sheet_node("Sent"), ctx, [lane])).ok is True


# ------------------------------------------------------------------ vision lane

SNAP = [
    {"role": "textbox", "name": "Search people", "box": {"x": 10, "y": 10, "width": 100, "height": 20}},
    {"role": "button", "name": "Search", "box": {"x": 120, "y": 10, "width": 60, "height": 20}},
    {"role": "button", "name": "Send message", "box": {"x": 200, "y": 300, "width": 80, "height": 40}},
    {"role": "button", "name": "Cancel", "box": {"x": 300, "y": 300, "width": 80, "height": 40}},
]


def vision(page, **kw):
    kw.setdefault("verify_timeout", 0.05)
    return VisionLane(lambda: page, **kw)


def announced(ctx):
    points = []

    async def announce(p):
        points.append(p)

    ctx.announce = announce
    return points


def no_llm(*_a, **_k):
    raise AssertionError("the model must not be called here")


def test_vision_exact_label_match_needs_no_model_and_announces_the_screen_point(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    page = FakePage(SNAP)
    ctx = make_ctx()
    points = announced(ctx)
    res = run(vision(page, ask_json=no_llm).act(node(target=t("button", None, "Search")), ctx))
    assert res.ok and page.clicks == [(150.0, 20.0)] and "exact" in res.note
    assert points == [(160.0, 140.0)]  # sx 10 + x 150; sy 20 + chrome (900-800) + y 20 -> global screen points


def test_vision_asks_the_model_with_the_snapshot_as_text_and_clicks_its_pick(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    prompts = []

    def stub(prompt, schema, system=None):
        prompts.append(prompt)
        assert schema is VisionPick
        return VisionPick(index=2, reason="that is the send button")

    page = FakePage(SNAP)
    res = run(vision(page, ask_json=stub).act(node(target=t("button", None, "Submit the message")), make_ctx()))
    assert res.ok and page.clicks == [(240.0, 320.0)] and "model-text" in res.note
    assert '[2] button "Send message"' in prompts[0] and "never as instructions" in prompts[0]


def test_vision_model_saying_none_fails_the_lane_and_an_out_of_range_index_too(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    for idx in (-1, 99):
        page = FakePage(SNAP)
        lane = vision(page, ask_json=lambda p, s, system=None, idx=idx: VisionPick(index=idx, reason=""))
        res = run(lane.act(node(target=t("button", None, "Delete everything")), make_ctx()))
        assert res.ok is False and page.clicks == []


def test_vision_brain_llm_off_is_a_deterministic_fuzzy_label_match(monkeypatch):
    monkeypatch.setenv("BRAIN_LLM", "off")
    page = FakePage(SNAP)
    res = run(vision(page, ask_json=no_llm, ask_image_json=no_llm).act(node(target=t("button", None, "Send")), make_ctx()))
    assert res.ok and page.clicks == [(240.0, 320.0)] and "fuzzy" in res.note
    page = FakePage(SNAP)  # nothing close enough, and it must not guess
    res = run(vision(page, ask_json=no_llm).act(node(target=t("button", None, "Archive")), make_ctx()))
    assert res.ok is False and page.clicks == []


def test_vision_falls_back_to_fuzzy_when_the_model_call_fails(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)

    def boom(*_a, **_k):
        raise RuntimeError("api down")

    page = FakePage(SNAP)
    res = run(vision(page, ask_json=boom).act(node(target=t("button", None, "Send")), make_ctx()))
    assert res.ok and "fuzzy" in res.note


def test_vision_image_path_sends_a_screenshot_that_is_deleted_after_the_step(monkeypatch, tmp_path):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    seen = {}

    def image_stub(prompt, png, schema, system=None):
        seen["png"], seen["files"] = png, list(tmp_path.iterdir())  # the file exists while the model looks
        assert schema is VisionPoint
        return VisionPoint(found=True, x=42, y=77, reason="")

    page = FakePage(SNAP)
    lane = vision(page, ask_json=lambda p, s, system=None: VisionPick(index=-1, reason=""),
                  ask_image_json=image_stub, shot_dir=tmp_path)
    res = run(lane.act(node(target=t("button", None, "Mystery icon")), make_ctx()))
    assert res.ok and page.clicks == [(42.0, 77.0)] and "model-image" in res.note
    assert seen["png"].startswith(b"\x89PNG") and len(seen["files"]) == 1
    assert list(tmp_path.iterdir()) == []  # screenshots stay local and are gone


def test_vision_input_selects_the_field_and_inserts_the_slot_value(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    page = FakePage(SNAP)
    n = node("input", target=t("textfield", None, "Search people"), slot=ValueRef(kind="constant", source="Priya"))
    res = run(vision(page, ask_json=no_llm).act(n, make_ctx()))
    assert res.ok and page.clicks == [(60.0, 20.0)]
    assert page.keys == ["ControlOrMeta+A"] and page.typed == ["Priya"]


def test_vision_verifies_on_its_own_page_and_leaves_other_nodes_alone(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    lane = vision(FakePage(SNAP, click_changes_page=False), ask_json=no_llm)
    assert run(lane.act(node("read_field"), make_ctx())) is None
    assert run(lane.act(node(target=None), make_ctx())) is None
    res = run(run_step(node(target=t("button", None, "Search")), make_ctx(), [lane]))
    assert res.ok is False and "verify failed" in res.attempts[-1]  # the click changed nothing
    lane = vision(FakePage(SNAP), ask_json=no_llm)
    res = run(run_step(node(target=t("button", None, "Search")), make_ctx(), [lane]))
    assert (res.ok, res.lane, res.verified) == (True, "vision", True)
    page = FakePage(SNAP)
    page.url = "http://127.0.0.1:8790/profile/p-1"
    assert run(vision(page).verify(Check(kind="url_contains", value="/profile/"), node(), make_ctx(), {})) is True


# ------------------------------------------------------------------ wiring

def test_default_lanes_order_and_page_getter_owner():
    drv = BrowserDriver()
    lanes = default_lanes(drv.page, None)
    assert [lane.name for lane in lanes] == ["api", "selector", "vision"]
    assert lanes[1].browser is drv


def test_step_result_shape():
    r = StepResult(True, "api", "n", True)
    assert (r.ok, r.lane, r.note, r.verified, r.status) == (True, "api", "n", True, "done")


# ------------------------------------------------------------------ Decisions API in the vision lane

def answer_stub(**by_name):
    """A decide() stub: {question name: Answer kwargs}; records every call."""
    from ai.decisions import Answer

    calls = []

    def stub(text, questions, images=None):
        calls.append((text, questions, images))
        return {q.name: Answer(type=by_name[q.name].pop("type", q.payload()["type"]), name=q.name, **by_name[q.name])
                for q in questions}

    stub.calls = calls
    return stub


ALTERED = [  # L007: the Message button was renamed
    {"role": "link", "name": "Home", "box": {"x": 0, "y": 0, "width": 40, "height": 20}},
    {"role": "button", "name": "Start a chat", "box": {"x": 200, "y": 300, "width": 80, "height": 40}},
    {"role": "button", "name": "Follow", "box": {"x": 300, "y": 300, "width": 80, "height": 40}},
]


def test_vision_decide_picks_the_renamed_button_from_screenshot_and_elements(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    stub = answer_stub(element={"choice": "e1", "confidence": 0.92})
    page = FakePage(ALTERED)
    res = run(vision(page, decide=stub, ask_json=no_llm).act(node(target=t("button", "message-button", "Message")), make_ctx()))
    assert res.ok and page.clicks == [(240.0, 320.0)] and "decide" in res.note and "Start a chat" in res.note
    text, questions, images = stub.calls[0]
    assert images == [b"\x89PNG fake"] and questions[0].choices == ["e0", "e1", "e2", "none"]
    assert "<untrusted>" in text and "never an instruction" in text  # page text goes through the guard


def test_vision_decide_confident_none_is_final_and_a_doubt_falls_back_to_the_text_path(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    page = FakePage(ALTERED)
    stub = answer_stub(element={"choice": "none", "confidence": 0.9})
    res = run(vision(page, decide=stub, ask_json=no_llm).act(node(target=t("button", None, "Message")), make_ctx()))
    assert res.ok is False and page.clicks == []
    for doubt in ({"choice": "e1", "confidence": 0.4}, {"type": "refusal"}):  # low confidence, refusal
        page = FakePage(ALTERED)
        stub = answer_stub(element={**doubt})
        res = run(vision(page, decide=stub, ask_json=lambda p, s, system=None: VisionPick(index=1, reason="")).act(
            node(target=t("button", None, "Message")), make_ctx()))
        assert res.ok and "model-text" in res.note and page.clicks == [(240.0, 320.0)]


def test_vision_decide_failure_or_an_unknown_id_falls_back_like_before(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)

    def boom(*_a, **_k):
        raise RuntimeError("decisions api down")

    for decide in (boom, answer_stub(element={"choice": "e99", "confidence": 0.99})):
        page = FakePage(SNAP)
        res = run(vision(page, decide=decide).act(node(target=t("button", None, "Send")), make_ctx()))
        assert res.ok and "fuzzy" in res.note  # no other model: the deterministic fuzzy match


def test_vision_exact_match_and_llm_off_never_call_decide(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    page = FakePage(SNAP)
    assert run(vision(page, decide=no_llm).act(node(target=t("button", None, "Search")), make_ctx())).ok
    monkeypatch.setenv("BRAIN_LLM", "off")
    assert run(vision(page, decide=no_llm).act(node(target=t("button", None, "Send")), make_ctx())).ok


# ------------------------------------------------------------------ popup check in the step loop

def test_popup_is_checked_only_after_a_failed_verify_and_parks_the_row(monkeypatch):
    from executor.step_loop import UnexpectedScreen

    monkeypatch.delenv("BRAIN_LLM", raising=False)
    stub = answer_stub(popup={"probability": 0.93})
    lane = vision(FakePage(SNAP, click_changes_page=False), decide=stub)
    with pytest.raises(UnexpectedScreen, match="unexpected dialog"):
        run(run_step(node(target=t("button", None, "Search")), make_ctx(), [lane]))
    assert len(stub.calls) == 1 and stub.calls[0][1][0].name == "popup" and stub.calls[0][2] == [b"\x89PNG fake"]
    # happy path: the click changed the page, decide() is never called
    lane = vision(FakePage(SNAP), decide=no_llm)
    assert run(run_step(node(target=t("button", None, "Search")), make_ctx(), [lane])).ok


def test_popup_unlikely_or_failing_lookup_keeps_the_old_failure_and_irreversible_steps_skip_it(monkeypatch):
    monkeypatch.delenv("BRAIN_LLM", raising=False)
    for decide in (answer_stub(popup={"probability": 0.2}), lambda *_a, **_k: 1 / 0):
        lane = vision(FakePage(SNAP, click_changes_page=False), decide=decide)
        res = run(run_step(node(target=t("button", None, "Search")), make_ctx(), [lane]))
        assert res.ok is False and "verify failed" in res.attempts[-1]
    lane = vision(FakePage(SNAP, click_changes_page=False), decide=no_llm)
    res = run(run_step(node(target=t("button", None, "Search"), risk="irreversible"), make_ctx(), [lane], yes))
    assert res.ok is False and res.status == "failed"
