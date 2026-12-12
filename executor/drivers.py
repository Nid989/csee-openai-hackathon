# ruff: noqa: E501
"""ExecutorDriver registry (PLAN §5): each driver says what it can handle, executes a SopNode and
verifies a Check. Ranked: Structured browser (Playwright over CDP) and Structured Excel (AppleScript,
openpyxl fallback). OS-AX and Vision tiers plug in the same way (P1/P2, not built here).

Target resolution in the browser: hints.testid, then hints.selector, then role + label.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from brain.schema import Check, RunPlan, SopNode
from executor.excel import ExcelBook, ExcelError
from executor.rules import Cand, norm, render_template, resolve_slot, subst
from sensor.schema import SourceRecord, Target

CDP_URL = "http://127.0.0.1:9222"
SHEET_VERBS = {"read_field", "write_field"}
ROLE_MAP = {"textfield": "textbox", "button": "button", "link": "link", "listitem": "listitem",
            "tab": "tab", "cell": "cell", "checkbox": "checkbox"}


class DriverUnavailable(Exception):
    """The tool itself is not reachable (Chrome not on 9222, Excel gone): abort, do not retry per row."""


class StepError(Exception):
    """A step failed. `dispatched` is False when nothing reached the app (safe to retry)."""

    def __init__(self, msg: str, dispatched: bool = False) -> None:
        super().__init__(msg)
        self.dispatched = dispatched


@dataclass
class StepResult:
    ok: bool
    note: str | None = None
    via: str = ""
    screen_point: tuple[float, float] | None = None


async def _no_announce(_point: tuple[float, float] | None) -> None:
    return None


@dataclass
class StepCtx:
    plan: RunPlan
    record: SourceRecord
    start_url: str | None = None
    selected: str | None = None  # chosen candidate id, set by DECIDE
    candidates: list[Cand] = field(default_factory=list)
    verified: bool = False
    message_text: str | None = None  # text typed from a generated slot (what we expect to see sent)
    browser_started: bool = False
    announce: Callable[[tuple[float, float] | None], Awaitable[None]] = _no_announce

    def value_for(self, node: SopNode) -> str:
        """What an input/paste step types. GENERATE falls back to the draft, then the SOP template."""
        slot = node.slot
        if node.type == "GENERATE" and (slot is None or slot.kind in ("generated", "unknown")):
            text = self.plan.drafts.get(self.record.id, "").strip()
            return text or render_template(self.plan.sop.message_template, self.record)
        return resolve_slot(slot, self.record, self.plan.drafts)


class Driver(Protocol):
    name: str

    def can_handle(self, app_class: str | None, node: SopNode) -> bool: ...
    async def execute(self, node: SopNode, ctx: StepCtx) -> StepResult: ...
    async def verify(self, check: Check, ctx: StepCtx) -> bool: ...
    async def close(self) -> None: ...


def infer_app_class(node: SopNode) -> str:
    if node.app_class:
        return node.app_class
    if node.verb in SHEET_VERBS or (node.target and node.target.via == "app"):
        return "spreadsheet"
    return "browser"


# ------------------------------------------------------------------ browser

_CANDIDATES_JS = """els => els.map(e => ({
  testid: e.getAttribute('data-testid') || '', href: e.getAttribute('href') || '', text: e.innerText || '',
  fields: Object.fromEntries([...e.querySelectorAll('[data-field]')]
            .map(x => [x.getAttribute('data-field'), (x.innerText || '').trim()]))
}))"""

_SENT_JS = """els => els.map(e => ({text: (e.innerText || e.textContent || '').trim(),
  conversation: e.getAttribute('data-conversation') || '', visible: !!(e.offsetWidth || e.offsetHeight)}))"""


_SENT_SEL = '[data-testid="msg-sent"], [data-testid="post-item"]'  # message or post (T0018)


class BrowserDriver:
    name = "cdp"

    def __init__(self, cdp_url: str = CDP_URL, timeout: float = 6.0) -> None:
        self.cdp_url = cdp_url
        self.timeout = timeout
        self._pw = None
        self._browser = None
        self._page = None
        self._cdp = None

    def can_handle(self, app_class: str | None, node: SopNode) -> bool:
        return (app_class or infer_app_class(node)) == "browser" and node.verb not in SHEET_VERBS

    # -- connection
    async def page(self, ctx: StepCtx | None = None):
        if self._page is not None and not self._page.is_closed():
            return self._page
        from playwright.async_api import async_playwright

        if self._pw is None:
            self._pw = await async_playwright().start()
        try:
            if self._browser is None or not self._browser.is_connected():
                self._browser = await self._pw.chromium.connect_over_cdp(self.cdp_url)
        except Exception as e:
            raise DriverUnavailable(f"Chrome is not reachable on {self.cdp_url} (run demo/chrome.sh): {e}") from e
        pages = [p for c in self._browser.contexts for p in c.pages]
        host = self._host(ctx)
        page = next((p for p in pages if host and host in p.url), None) or (pages[0] if pages else None)
        if page is None:
            ctxs = self._browser.contexts
            page = await (ctxs[0] if ctxs else await self._browser.new_context()).new_page()
        self._page, self._cdp = page, None
        return page

    @staticmethod
    def _host(ctx: StepCtx | None) -> str | None:
        if ctx and ctx.start_url:
            m = re.match(r"https?://([^/]+)", ctx.start_url)
            return m.group(1) if m else None
        return None

    async def close(self) -> None:
        if self._pw is not None:
            with contextlib.suppress(Exception):
                await self._pw.stop()
        self._pw = self._browser = self._page = self._cdp = None

    # -- target resolution: testid, then selector, then role + label
    def _alternatives(self, page, target: Target, ctx: StepCtx) -> list:
        hints = target.hints or {}
        out = []
        testid = subst(hints.get("testid"), ctx.record, ctx.selected)
        if testid and ctx.selected and testid.startswith("result-"):
            testid = f"result-{ctx.selected}"  # a recorded click on one result means "the chosen one"
        if testid:
            out.append(page.get_by_test_id(testid))
        selector = subst(hints.get("selector"), ctx.record, ctx.selected)
        if selector:
            out.append(page.locator(selector))
        label = subst(target.label, ctx.record, ctx.selected)
        if label:
            role = ROLE_MAP.get(target.role)
            if role:
                out.append(page.get_by_role(role, name=label, exact=True))
            out.append(page.get_by_text(label, exact=True))
        return out

    async def locate(self, target: Target | None, ctx: StepCtx, timeout: float | None = None):
        if target is None:
            return None
        page = await self.page(ctx)
        alts = self._alternatives(page, target, ctx)
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            for loc in alts:
                try:
                    if await loc.count() and await loc.first.is_visible():
                        return loc.first
                except Exception:
                    continue
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(0.12)

    async def screen_point(self, loc) -> tuple[float, float] | None:
        """Global screen coordinates of the element centre: Chrome window position (CDP
        Browser.getWindowForTarget) + the element box + the browser chrome offset."""
        try:
            page = await self.page()
            box = await loc.bounding_box()
            if not box:
                return None
            dims = await page.evaluate(
                "() => ({oh: outerHeight, ih: innerHeight, ow: outerWidth, iw: innerWidth, sx: screenX, sy: screenY})"
            )
            left, top = dims["sx"], dims["sy"]
            try:
                if self._cdp is None:
                    self._cdp = await page.context.new_cdp_session(page)
                b = (await self._cdp.send("Browser.getWindowForTarget"))["bounds"]
                left, top = b.get("left", left), b.get("top", top)
            except Exception:
                pass
            x = left + max(dims["ow"] - dims["iw"], 0) / 2 + box["x"] + box["width"] / 2
            y = top + max(dims["oh"] - dims["ih"], 0) + box["y"] + box["height"] / 2
            return (round(x, 1), round(y, 1))
        except Exception:
            return None

    # -- execution
    @staticmethod
    def nav_url(node: SopNode, ctx: StepCtx) -> str | None:
        hints = (node.target.hints if node.target else None) or {}
        for cand in (hints.get("url"), node.slot.source if node.slot and node.slot.kind == "constant" else None,
                     node.target.label if node.target else None):
            if cand and re.match(r"https?://", cand):
                return subst(cand, ctx.record, ctx.selected)
        if node.domain:
            return node.domain if node.domain.startswith("http") else f"http://{node.domain}/"
        return ctx.start_url

    async def execute(self, node: SopNode, ctx: StepCtx) -> StepResult:
        verb = node.verb
        page = await self.page(ctx)
        if verb == "navigate":
            url = self.nav_url(node, ctx)
            if not url:
                raise StepError("navigate step has no URL")
            await page.goto(url, wait_until="load", timeout=int(self.timeout * 1000))
            ctx.browser_started = True
            return StepResult(True, via=self.name)
        if verb == "focus_app" or verb == "read_field":
            return StepResult(True, via=self.name)  # never raise the window: it would steal focus
        if verb == "wait" and node.target is None:
            await asyncio.sleep(0.5)
            return StepResult(True, via=self.name)

        loc = await self.locate(node.target, ctx, timeout=1.2 if not ctx.browser_started else None)
        if loc is None and not ctx.browser_started and ctx.start_url:
            await page.goto(ctx.start_url, wait_until="load", timeout=int(self.timeout * 1000))
            loc = await self.locate(node.target, ctx)
        ctx.browser_started = True
        if verb == "wait":
            if loc is None:
                raise StepError(f"never appeared: {self._describe(node.target)}")
            return StepResult(True, via=self.name)
        if loc is None:
            if verb in ("submit",) and node.target is None:
                await page.keyboard.press("Enter")
                return StepResult(True, via=self.name)
            raise StepError(f"target not found: {self._describe(node.target)}")
        point = await self.screen_point(loc)
        await ctx.announce(point)
        if verb == "submit" and node.target is not None and node.target.role not in ("button", "link"):
            # a submit recorded on the form, whether the person pressed Enter or clicked a button:
            # submit the form itself (any site), else a real Enter in the element
            if await loc.evaluate("e => e.tagName") == "FORM":
                await loc.evaluate("f => f.requestSubmit()")
            else:
                await loc.press("Enter", timeout=int(self.timeout * 1000))
        elif verb in ("click", "submit", None):
            await loc.click(timeout=int(self.timeout * 1000))
        elif verb in ("input", "paste"):
            value = ctx.value_for(node)
            await loc.fill(value, timeout=int(self.timeout * 1000))
            if node.type == "GENERATE" or (node.slot and node.slot.kind == "generated"):
                ctx.message_text = value
        else:
            raise StepError(f"browser driver cannot do {verb}")
        return StepResult(True, via=self.name, screen_point=point)

    @staticmethod
    def _describe(target: Target | None) -> str:
        if target is None:
            return "(no target)"
        h = target.hints or {}
        return f"{h.get('testid') or h.get('selector') or ''} {target.role} {target.label or ''}".strip()

    # -- DECIDE support
    async def collect_candidates(self, node: SopNode, ctx: StepCtx) -> list[Cand]:
        page = await self.page(ctx)
        cf = node.candidates_from or {}
        sel = cf.get("item_selector") or 'a[data-testid^="result-"]'
        try:
            await page.wait_for_selector(f"{sel}, [data-testid='no-results']", timeout=int(self.timeout * 1000))
        except Exception:
            return []
        items = await page.eval_on_selector_all(sel, _CANDIDATES_JS)
        out = []
        for it in items:
            cid = it["testid"].removeprefix("result-") if it["testid"].startswith("result-") else it["href"].rsplit("/", 1)[-1]
            fields = dict(it["fields"])
            if not fields:
                lines = [ln.strip() for ln in it["text"].splitlines() if ln.strip()]
                fields = {"name": lines[0] if lines else ""}
            out.append(Cand(id=cid, fields=fields))
        ctx.candidates = out
        return out

    async def open_candidate(self, cand: Cand, ctx: StepCtx) -> StepResult:
        loc = await self.locate(Target(role="link", hints={"testid": f"result-{cand.id}"}, via="dom"), ctx)
        if loc is None:
            raise StepError(f"result {cand.id} disappeared")
        point = await self.screen_point(loc)
        await ctx.announce(point)
        await loc.click(timeout=int(self.timeout * 1000))
        return StepResult(True, via=self.name, screen_point=point)

    # -- verification
    async def verify(self, check: Check, ctx: StepCtx) -> bool:
        page = await self.page(ctx)
        deadline = time.monotonic() + self.timeout
        want = subst(check.value, ctx.record, ctx.selected)
        while True:
            if check.kind == "url_contains":
                if want and want in page.url:
                    return True
            elif check.kind == "target_visible":
                if await self.locate(check.target, ctx, timeout=0.1) is not None:
                    return True
            elif check.kind == "field_equals":
                loc = await self.locate(check.target, ctx, timeout=0.1)
                if loc is not None:
                    have = await loc.input_value() if await loc.evaluate(
                        "e => ['INPUT','TEXTAREA'].includes(e.tagName)") else await loc.inner_text()
                    if norm(have) == norm(want):
                        return True
            else:  # state_changed: no baseline is kept, so only require a settled, live page
                return not page.is_closed()
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(0.15)

    async def sent_count(self) -> int:
        page = await self.page()
        return len(await page.eval_on_selector_all(_SENT_SEL, _SENT_JS))

    async def verify_delivery(self, ctx: StepCtx, text: str | None, conversation: str | None,
                              visible_only: bool = True, timeout: float | None = None,
                              sent_before: int = 0) -> bool:
        """The outgoing message is in the conversation DOM (data-testid=msg-sent), for the right person,
        or a published post is in the feed (data-testid=post-item, T0018)."""
        page = await self.page(ctx)
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            try:
                items = await page.eval_on_selector_all(_SENT_SEL, _SENT_JS)
            except Exception:  # T0018: the feed reloads after "Post"; look again
                items = []
            for it in items:
                if visible_only and not it["visible"]:
                    continue
                if conversation and it["conversation"] and it["conversation"] != conversation:
                    continue
                if (text is None or norm(it["text"]) == norm(text)) and (
                    text is not None or len(items) > sent_before
                ):
                    return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(0.15)

    async def reconcile(self, ctx: StepCtx, entry: dict) -> bool:
        """A previous attempt left a pending/unknown entry: look at the conversation, never resend."""
        page = await self.page(ctx)
        if entry.get("url") and page.url != entry["url"]:
            await page.goto(entry["url"], wait_until="load", timeout=int(self.timeout * 1000))
        return await self.verify_delivery(ctx, entry.get("text"), entry.get("target"),
                                          visible_only=False, timeout=2.0)

    async def current_url(self) -> str | None:
        return (await self.page()).url


# ------------------------------------------------------------------ excel

class ExcelDriver:
    name = "excel"

    def __init__(self, book: ExcelBook | None = None) -> None:
        self._book = book

    def book(self, ctx: StepCtx) -> ExcelBook:
        if self._book is None:
            self._book = ExcelBook(ctx.plan.source_id)
        return self._book

    def can_handle(self, app_class: str | None, node: SopNode) -> bool:
        return (app_class or infer_app_class(node)) == "spreadsheet" or node.verb in SHEET_VERBS

    async def execute(self, node: SopNode, ctx: StepCtx) -> StepResult:
        if node.verb in ("read_field", "focus_app", "wait", "click", None):
            # selecting a cell is how a human reads it; the approved record already has the value
            return StepResult(True, note="value comes from the approved record", via=self.name)
        if node.verb != "write_field":
            raise StepError(f"excel driver cannot do {node.verb}")
        header = node.field or ((node.target.hints or {}).get("field") if node.target else None)
        if not header:
            raise StepError("write_field has no field name")
        value = resolve_slot(node.slot, ctx.record, ctx.plan.drafts)
        if norm(value) == "sent" and not ctx.verified:
            return StepResult(False, note="refused: Sent is written only after the delivery is verified",
                              via=self.name)
        book = self.book(ctx)
        try:
            await book.write_field(ctx.record.id, header, value, ctx.record.row,
                                   ctx.record.fields.get("Name"))
        except ExcelError as e:
            raise StepError(f"Excel write failed: {e}", dispatched=True) from e
        return StepResult(True, note=f"{header} = {value}", via=book.last_backend or self.name)

    async def verify(self, check: Check, ctx: StepCtx) -> bool:
        if check.kind == "field_equals" and check.field:
            try:
                have = await self.book(ctx).read_cell(ctx.record.id, check.field, ctx.record.row)
            except ExcelError:
                return False
            return norm(have) == norm(subst(check.value, ctx.record, ctx.selected))
        return True

    async def close(self) -> None:
        return None

