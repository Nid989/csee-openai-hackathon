# ruff: noqa: E501
"""Lane framework for routine rule 6: every step goes API -> selector -> vision, observe -> act -> verify.

A lane is a way to do ONE step. `executor/step_loop.py::run_step` walks the lanes in order:

    class Lane(Protocol):
        name: str
        async def observe(node, ctx) -> dict                 # pre/post state, {} when it cannot look
        async def act(node, ctx) -> drivers.StepResult|None  # None = "not applicable", try the next lane
        async def verify(check, node, ctx, pre) -> bool      # judged through THIS lane

Here: the Lane protocol, shared page helpers, `SelectorLane` (thin wrapper over the existing
BrowserDriver / ExcelDriver), `default_lanes(...)` and `make_recovery(...)`, which plugs the lanes behind
the vision fallback into `RunImpl(recovery=...)` without touching run.py.
"""

from __future__ import annotations

import asyncio
import inspect
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from brain.schema import Check, SopNode
from executor.drivers import (
    BrowserDriver,
    DriverUnavailable,
    ExcelDriver,
    StepCtx,
    infer_app_class,
)
from executor.drivers import StepResult as ActResult
from executor.excel import ExcelBook


class Lane(Protocol):
    name: str

    async def observe(self, node: SopNode, ctx: StepCtx) -> dict: ...
    async def act(self, node: SopNode, ctx: StepCtx) -> ActResult | None: ...
    async def verify(self, check: Check, node: SopNode, ctx: StepCtx, pre: dict) -> bool: ...


# ------------------------------------------------------------------ shared page helpers

# One cheap fingerprint of "what the page shows": visible text, element count, form values.
_SIGNATURE_JS = """() => {
  const b = document.body; if (!b) return '';
  const vals = [...document.querySelectorAll('input,textarea,select')].map(e => e.value).join(',');
  const s = b.innerText + '|' + document.querySelectorAll('*').length + '|' + vals;
  let h = 0; for (let i = 0; i < s.length; i++) { h = (h * 31 + s.charCodeAt(i)) | 0; }
  return h + ':' + s.length;
}"""
_DIMS_JS = "() => ({oh: outerHeight, ih: innerHeight, ow: outerWidth, iw: innerWidth, sx: screenX, sy: screenY})"


async def maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


async def page_state(page) -> dict:
    return {"url": page.url, "dom": str(await page.evaluate(_SIGNATURE_JS))}


async def read_value(loc) -> str:
    is_field = await loc.evaluate("e => ['INPUT','TEXTAREA'].includes(e.tagName)")
    return await loc.input_value() if is_field else await loc.inner_text()


def state_changed(pre: dict, post: dict) -> bool:
    """No baseline (a lane could not look) counts as changed, like BrowserDriver's state_changed."""
    if not pre or not post:
        return True
    return any(pre.get(k) != post.get(k) for k in ("url", "dom", "field_value", "target_visible", "shot"))


async def wait_state_changed(observe: Callable[[], Awaitable[dict]], pre: dict, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if state_changed(pre, await observe()):
            return True
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.1)


async def page_screen_point(page, x: float, y: float) -> tuple[float, float] | None:
    """Viewport (CSS px) -> global screen points, for the marble (same maths as BrowserDriver.screen_point)."""
    try:
        d = await page.evaluate(_DIMS_JS)
        return (round(d["sx"] + max(d["ow"] - d["iw"], 0) / 2 + x, 1),
                round(d["sy"] + max(d["oh"] - d["ih"], 0) + y, 1))
    except Exception:
        return None


# ------------------------------------------------------------------ selector lane

class SelectorLane:
    """Playwright / AppleScript-Excel through the existing drivers: testid -> selector -> role + label."""

    name = "selector"

    def __init__(self, browser: BrowserDriver | None = None, excel: ExcelDriver | None = None,
                 settle: float = 1.5) -> None:
        self.browser, self.excel, self.settle = browser, excel, settle

    def _driver(self, node: SopNode):
        app = infer_app_class(node)
        return next((d for d in (self.browser, self.excel) if d is not None and d.can_handle(app, node)), None)

    async def observe(self, node: SopNode, ctx: StepCtx) -> dict:
        drv = self._driver(node)
        if drv is None or drv is self.excel:
            return {}
        try:
            page = await drv.page(ctx)
            state = await page_state(page)
            if node.target is not None:
                loc = await drv.locate(node.target, ctx, timeout=0.05)
                state["target_visible"] = loc is not None
                if loc is not None:
                    state["field_value"] = await read_value(loc)
            return state
        except Exception:  # also DriverUnavailable: observing must never break the step
            return {}

    async def act(self, node: SopNode, ctx: StepCtx) -> ActResult | None:
        drv = self._driver(node)
        return None if drv is None else await drv.execute(node, ctx)

    async def verify(self, check: Check, node: SopNode, ctx: StepCtx, pre: dict) -> bool:
        drv = self._driver(node)
        if drv is None:
            return False
        if check.kind == "state_changed" and drv is self.browser:
            return await wait_state_changed(lambda: self.observe(node, ctx), pre, self.settle)
        return await drv.verify(check, ctx)


# ------------------------------------------------------------------ wiring

def default_lanes(page_getter: Callable[..., Any] | None, excel: ExcelDriver | ExcelBook | None = None, *,
                  browser: BrowserDriver | None = None, site_url: str | None = None, **vision_kw) -> list[Lane]:
    """[ApiLane, SelectorLane, VisionLane].

    page_getter: `async () -> playwright Page` (sync works too); pass `browser_driver.page` and the selector
    lane reuses that same driver (and so the same page). excel: the ExcelDriver (or an ExcelBook) the run uses.
    """
    from executor.api_lane import ApiLane, ExcelApiAdapter, MockSiteAdapter
    from executor.vision_lane import VisionLane

    owner = getattr(page_getter, "__self__", None)
    if browser is None:
        browser = owner if isinstance(owner, BrowserDriver) else BrowserDriver()
    if page_getter is None:
        page_getter = browser.page
    excel_driver = excel if isinstance(excel, ExcelDriver) else ExcelDriver(excel)
    api = ApiLane([MockSiteAdapter(site_url), ExcelApiAdapter(excel_driver.book)])
    return [api, SelectorLane(browser, excel_driver), VisionLane(page_getter, **vision_kw)]


async def _deny(_node: SopNode, _ctx: StepCtx) -> bool:
    return False


def make_recovery(lanes: list[Lane], *, confirm=None, cancel: asyncio.Event | None = None, after: str = "selector"):
    """`RunImpl(recovery=...)`: async (node, ctx, error) -> bool. Runs the lanes AFTER `after` (the driver
    the run already tried), i.e. the vision fallback, through the full observe -> act -> verify loop.

    RunImpl only calls recovery for non-irreversible steps; if one reaches here anyway, `confirm` decides
    (default: deny, the record is handed back). Returns True only when the step acted and verified.
    """
    from executor.step_loop import run_step

    names = [lane.name for lane in lanes]
    fallback = lanes[names.index(after) + 1:] if after in names else list(lanes)

    async def recovery(node: SopNode, ctx: StepCtx, error: str = "") -> bool:
        res = await run_step(node, ctx, fallback, confirm or _deny, cancel)
        return res.ok

    return recovery


__all__ = ["ActResult", "DriverUnavailable", "Lane", "SelectorLane", "default_lanes", "make_recovery"]
