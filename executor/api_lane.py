# ruff: noqa: E501
"""API lane: the first lane. Uses an app's own API when a registered adapter knows the app and domain.

    lane = ApiLane([MockSiteAdapter(), ExcelApiAdapter(excel_driver.book)])

An adapter says `handles(node, ctx)`, then `act` (returns None = not applicable, the next adapter / lane
runs), `observe` and `verify`. Verification goes through the adapter that acted, so an API send is
judged against the API's own state, never against a DOM the API did not touch.

Adapters here:
  MockSiteAdapter   demo/site.py (network.demo): the Send click -> POST /api/send, verified with GET /api/state.
                    NEEDS (not in demo/site.py today, so search/profile steps stay on the selector lane):
                      GET /api/search?q=<name>   -> {"results": [{"id","name","company","headline","location"}]}
                      GET /api/profile/<id>      -> {"id","name","company","headline","location"}
  ExcelApiAdapter   Excel's scripting API (AppleScript, executor/excel.py): write_field by header name.
                    Not applicable when Excel is not running or the workbook is not open there.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from typing import Protocol

from brain.schema import Check, SopNode
from executor.drivers import StepCtx, StepError, infer_app_class
from executor.drivers import StepResult as ActResult
from executor.excel import AppleScriptBackend, ExcelBook, ExcelError
from executor.rules import norm, resolve_slot, subst

Http = Callable[[str, str, dict | None], Awaitable[dict]]  # (method, url, json body) -> json dict


class ApiAdapter(Protocol):
    name: str

    def handles(self, node: SopNode, ctx: StepCtx) -> bool: ...
    async def observe(self, node: SopNode, ctx: StepCtx) -> dict: ...
    async def act(self, node: SopNode, ctx: StepCtx) -> ActResult | None: ...
    async def verify(self, check: Check, node: SopNode, ctx: StepCtx, pre: dict) -> bool: ...


class ApiLane:
    name = "api"

    def __init__(self, adapters: list[ApiAdapter]) -> None:
        self.adapters = list(adapters)
        self._acted: ApiAdapter | None = None

    def _first(self, node: SopNode, ctx: StepCtx) -> ApiAdapter | None:
        return next((a for a in self.adapters if a.handles(node, ctx)), None)

    async def observe(self, node: SopNode, ctx: StepCtx) -> dict:
        adapter = self._first(node, ctx)
        return {} if adapter is None else await adapter.observe(node, ctx)

    async def act(self, node: SopNode, ctx: StepCtx) -> ActResult | None:
        self._acted = None
        for adapter in self.adapters:
            if not adapter.handles(node, ctx):
                continue
            res = await adapter.act(node, ctx)
            if res is not None:
                self._acted = adapter
                return res
        return None

    async def verify(self, check: Check, node: SopNode, ctx: StepCtx, pre: dict) -> bool:
        adapter = self._acted or self._first(node, ctx)
        return False if adapter is None else await adapter.verify(check, node, ctx, pre)


# ------------------------------------------------------------------ mock site (demo/site.py)

async def _http_json(method: str, url: str, body: dict | None = None, timeout: float = 3.0) -> dict:
    def call() -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:  # the site answers errors in JSON too
            try:
                out = json.loads(e.read() or b"{}")
            except ValueError:
                out = {}
            out.setdefault("ok", False)
            out["status"] = e.code
            return out

    return await asyncio.to_thread(call)


def _host(url: str | None) -> str:
    m = re.match(r"(?:https?://)?([^/]+)", url or "")
    return m.group(1).lower() if m else ""


class MockSiteAdapter:
    name = "mock-site"

    def __init__(self, base_url: str | None = None, http: Http | None = None,
                 domains: tuple[str, ...] = ("network.demo",)) -> None:
        self.base_url = (base_url or f"http://127.0.0.1:{os.environ.get('DEMO_SITE_PORT', '8790')}").rstrip("/")
        self.http = http or _http_json
        self.known = {_host(self.base_url), *domains}

    # -- which nodes
    def _on_site(self, node: SopNode, ctx: StepCtx) -> bool:
        hosts = [_host(node.domain), _host(ctx.start_url)]
        return any(h and h in self.known for h in hosts)

    @staticmethod
    def _is_send_click(node: SopNode) -> bool:
        t = node.target
        if node.verb not in ("click", "submit") or t is None:
            return False
        return (t.hints or {}).get("testid") == "send-button" or (t.role == "button" and norm(t.label) == "send")

    @staticmethod
    def _text(ctx: StepCtx) -> str:
        return (ctx.message_text or ctx.plan.drafts.get(ctx.record.id, "") or "").strip()

    def handles(self, node: SopNode, ctx: StepCtx) -> bool:
        return (infer_app_class(node) == "browser" and self._is_send_click(node) and bool(ctx.selected)
                and bool(self._text(ctx)) and self._on_site(node, ctx))

    # -- observe / act / verify (all against GET /api/state and POST /api/send)
    async def _messages(self, ctx: StepCtx) -> list[dict]:
        state = await self.http("GET", f"{self.base_url}/api/state", None)
        return (state.get("conversations") or {}).get(ctx.selected or "", [])

    async def observe(self, node: SopNode, ctx: StepCtx) -> dict:
        try:
            return {"sent": len(await self._messages(ctx))}
        except Exception:
            return {}

    async def act(self, node: SopNode, ctx: StepCtx) -> ActResult | None:
        body = {"profile_id": ctx.selected, "text": self._text(ctx)}
        try:
            resp = await self.http("POST", f"{self.base_url}/api/send", body)
        except OSError as e:  # unreachable = nothing sent; a timeout may have been delivered
            raise StepError(f"site API unreachable: {e}", dispatched="timed out" in str(e).lower()) from e
        if not resp.get("ok"):
            return ActResult(False, f"site refused the message ({resp.get('status', '?')})", via=self.name)
        return ActResult(True, f"POST /api/send {ctx.selected}", via=self.name)

    async def verify(self, check: Check, node: SopNode, ctx: StepCtx, pre: dict) -> bool:
        """What the API can see: the message is in the conversation. Anything about the DOM is not its to judge."""
        hints = (check.target.hints or {}) if check.target else {}
        is_delivery = check.kind == "state_changed" or (check.kind == "target_visible" and hints.get("testid") == "msg-sent")
        if not is_delivery:
            return False
        msgs = await self._messages(ctx)
        text = norm(self._text(ctx))
        grew = len(msgs) > pre.get("sent", -1)
        return grew and any(norm(m.get("text")) == text for m in msgs)


# ------------------------------------------------------------------ Excel (AppleScript)

class ExcelApiAdapter:
    name = "excel-applescript"

    def __init__(self, book_getter: Callable[[StepCtx], ExcelBook],
                 available: Callable[[str], Awaitable[bool]] | None = None) -> None:
        self._book = book_getter
        self._available = available or AppleScriptBackend.available

    def handles(self, node: SopNode, ctx: StepCtx) -> bool:
        return infer_app_class(node) == "spreadsheet" and node.verb == "write_field"

    async def observe(self, node: SopNode, ctx: StepCtx) -> dict:
        return {}

    async def act(self, node: SopNode, ctx: StepCtx) -> ActResult | None:
        header = node.field or ((node.target.hints or {}).get("field") if node.target else None)
        if not header:
            raise StepError("write_field has no field name")
        value = resolve_slot(node.slot, ctx.record, ctx.plan.drafts)
        if norm(value) == "sent" and not ctx.verified:
            return ActResult(False, "refused: Sent is written only after the delivery is verified", via=self.name)
        book = self._book(ctx)
        if not await self._available(book.workbook):
            return None  # Excel is not running / workbook not open: the selector lane (openpyxl) takes over
        try:
            await book.write_field(ctx.record.id, header, value, ctx.record.row, ctx.record.fields.get("Name"))
        except ExcelError as e:
            raise StepError(f"Excel write failed: {e}", dispatched=True) from e
        return ActResult(True, f"{header} = {value}", via=self.name)

    async def verify(self, check: Check, node: SopNode, ctx: StepCtx, pre: dict) -> bool:
        if check.kind != "field_equals" or not check.field:
            return False
        try:
            have = await self._book(ctx).read_cell(ctx.record.id, check.field, ctx.record.row)
        except ExcelError:
            return False
        return norm(have) == norm(subst(check.value, ctx.record, ctx.selected))


__all__ = ["ApiAdapter", "ApiLane", "ExcelApiAdapter", "MockSiteAdapter"]
