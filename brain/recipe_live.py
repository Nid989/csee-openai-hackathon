# ruff: noqa: E501  (T0032 first cut; wrap later)
"""Recipe mode, live (T0032): recognise the stored invoice workflow while the human works, offer to take over,
and on yes run the scripted takeover (executor/prototype_scripted_invoices.py --events).

Pattern recognition only, no learning: the workflow is the stored recipe (recipes/invoice-to-erp.json); this
module only decides *whether the human is doing it now, and on which invoice*.

Every POLL_S while watching it reads the ERP's new-bill form (CDP) and Preview's front document, scores each
unbooked invoice (points from recipes/forecaster.json, weighted by each field's `distinct`), and offers when the
best invoice reaches the threshold, clearly ahead of the runner-up, at a pause (form unchanged for PAUSE_S).

Wire: brain -> pet `pet:suggest` (suggestionId "rc-..."), then `run:progress` per step, `run:done` at the end.
      pet -> brain `pet:choice` (accept / not_now / never), `run:cancel` / `run:pause` / `cua:stop` stop the run.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ERP = os.getenv("DEMO_ERP_ORIGIN", "http://127.0.0.1:8792")
CDP = os.getenv("PET_CDP_URL", "http://127.0.0.1:9222")
FORECASTER = json.loads((ROOT / "recipes" / "forecaster.json").read_text()) if (ROOT / "recipes" / "forecaster.json").exists() else {}
POINTS = {"form_open": 2, "open_doc": 2, "value": 3, "typing_prefix": 1} | {
    k: v for k, v in (FORECASTER.get("points") or {}).items() if k in ("form_open", "open_doc", "typing_prefix")}
DISTINCT = {"high": 1.0, "medium": 0.7, "low": 0.3, "none": 0.0} | (FORECASTER.get("distinct_weight") or {})
THRESHOLD = float((FORECASTER.get("offer") or {}).get("threshold", 9))
MARGIN = 3.0  # no close rival
PAUSE_S = 1.5  # the form did not change for this long: a natural pause
POLL_S = 0.7
MUTE_S = 600  # "Not now"
WORKFLOW = "Invoices → ERP"
STEPS = [{"id": "open", "label": "Open the PDF", "app": "sheet"}, {"id": "fill", "label": "Fill the bill", "app": "browser"},
         {"id": "book", "label": "Book", "app": "browser"}, {"id": "check", "label": "Check it", "app": "browser"}]


TAKEOVER = os.getenv("PET_TAKEOVER", "cua")  # cua: the CUA agent follows the SOP; scripted: the hardcoded script


def step_id(label: str) -> str:
    return "open" if label.startswith("Open") else "fill" if label.startswith("Fill") else "book" if label == "Book" else "check"

# form field -> (invoice field, distinct)
FIELDS = {
    "erp-vendor": ("supplier", "medium"),
    "erp-invoice-no": ("invoice_number", "high"),
    "erp-date": ("invoice_date", "low"),
    "erp-due": ("due_date", "low"),
    "erp-net": ("net", "medium"),
    "erp-tax-rate": ("tax_rate", "none"),
    "erp-vat": ("tax_amount", "medium"),
    "erp-total": ("total", "high"),
}
MONEY = {"erp-net", "erp-vat", "erp-total"}

READ_FORM = """ids => location.pathname.startsWith('/invoices/new') ? Object.fromEntries([...ids.map(id => {
    const el = document.querySelector(`[data-testid=${id}]`);
    if (!el) return [id, ''];
    if (id === 'erp-vendor') return [id, el.value ? el.selectedOptions[0].textContent.trim() : ''];
    return [id, el.value];
}), ['__focus', document.activeElement?.dataset?.testid || ''],
    ['__booked', !!document.querySelector('[data-testid=erp-booked]')]]) : null"""
TEXT_PREFIX = {"erp-invoice-no"}  # prefix points on text fields only: money and dates are digit strings


def log(msg: str) -> None:
    print(f"[recipe] {msg}", flush=True)


def items() -> list[dict]:
    """The invoices (item source), with the values the form must end up with."""
    from executor.prototype_scripted_invoices import FOLDER, targets
    from sensor.pdf import PdfSource
    out = []
    for r in PdfSource(f"pdf:{FOLDER}").snapshot().records:
        want = targets(r)
        if want:
            out.append({"id": r.id, "want": want})
    return out


def booked_numbers() -> set[str]:
    with urllib.request.urlopen(ERP + "/api/invoices", timeout=2) as r:
        d = json.load(r)
    return {str(x.get("invoice_no", "")).lower() for x in d.get("invoices", d)}


def preview_doc() -> str:
    out = subprocess.run(["osascript", "-e", 'tell application "Preview" to get name of front document'],
                         capture_output=True, text=True, timeout=3)
    return out.stdout.strip()


def money(s: str) -> Decimal | None:
    s = re.sub(r"[^\d.,]", "", s or "")
    if not s:
        return None
    dec = max(s.rfind("."), s.rfind(","))
    if dec >= 0 and len(s) - dec - 1 == 2:
        s = re.sub(r"[.,]", "", s[:dec]) + "." + s[dec + 1:]
    else:
        s = re.sub(r"[.,]", "", s)
    return Decimal(s)


def field_state(fid: str, have: str, want: str) -> str:
    if not have:
        return "empty"
    if (money(have) == money(want)) if fid in MONEY else have.strip().lower() == want.strip().lower():
        return "done"
    if fid not in ("erp-vendor", "erp-tax-rate", "erp-date", "erp-due") and want.lower().startswith(have.lower()):
        return "typing"
    return "wrong"


def score(form: dict | None, doc: str, item: dict, others: list[dict] = ()) -> tuple[float, dict[str, str]] | None:
    """Points for 'the human is doing this invoice now'; None if the form says it is another invoice
    (a key or total equal to another invoice's full value, not a prefix of this one's)."""
    s, st = 0.0, {}
    if doc.endswith(item["id"] + ".pdf"):
        s += POINTS["open_doc"]
    if form is None:
        return s, st
    s += POINTS["form_open"]
    for fid, (_concept, distinct) in FIELDS.items():
        st[fid] = field_state(fid, form.get(fid, ""), item["want"][fid])
        if st[fid] == "done":
            s += POINTS["value"] * DISTINCT[distinct]
        elif st[fid] == "typing":
            s += POINTS["typing_prefix"] if fid in TEXT_PREFIX and len(form.get(fid, "")) >= 4 else 0
        elif st[fid] == "wrong" and FIELDS[fid][1] == "high":
            have = form.get(fid, "")
            if any(field_state(fid, have, o["want"][fid]) == "done" for o in others if o is not item):
                return None  # the key or the total is another invoice's full value
    return s, st


class RecipeWatch:
    def __init__(self, send: Callable[[dict], Awaitable[None]], agent_active: Callable[[bool], None] = lambda _on: None) -> None:
        self.send, self.agent_active = send, agent_active
        self.task: asyncio.Task | None = None
        self.run: dict | None = None
        self.offer: dict | None = None
        self.muted_until = 0.0
        self.off = False  # "never" for this session
        self.last_form: str = ""
        self.since = time.monotonic()
        self.muted_items: dict[str, float] = {}  # "Not now": quiet for that invoice
        self.bar_add = 0.0  # ... and a higher bar for the others
        self._last_item = ""
        self.armed = False  # a fresh (empty) bill form was seen while watching: only then do values count
        self.last_seen = ""
        self.takeover_module: str | None = None  # T0034: another agent than the invoice one (workflow_watch sets it per offer)
        self.takeover_steps: list[dict] | None = None
        self.takeover_steer: str | None = None  # the person's words from the offer's steer field (workflow_watch), env PET_STEER for the agent
        self.takeover_env: dict[str, str] = {}  # extra env for the agent (workflow_watch: PET_TASK for the generic runner)
        self.other_busy: Callable[[], bool] = lambda: False  # the server's own offer or run is open: no second card over it

    # ---- watching ----

    def start(self) -> None:
        if self.task is None or self.task.done():
            self.off, self.offer, self.muted_until, self.armed = False, None, 0.0, False
            self.muted_items, self.bar_add = {}, 0.0
            self.task = asyncio.create_task(self._loop())
            self.task.add_done_callback(lambda t: t.cancelled() or not t.exception() or log(f"recognition stopped: {t.exception()!r}"))
            log("watching for the invoice workflow")

    def forget_offer(self) -> None:
        """The pet dropped the card (reconnect, demo restart): an offer nobody can answer must not keep recognition quiet."""
        self.offer = None

    def reset_offers(self) -> None:
        """Demo restart: forget the open offer, "never" and the mutes of this session."""
        self.forget_offer()
        self.off, self.muted_until, self.muted_items, self.bar_add = False, 0.0, {}, 0.0

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            self.task = None
        await self.cancel_run("watching stopped")

    async def _loop(self) -> None:
        from playwright.async_api import async_playwright
        all_items = await asyncio.to_thread(items)
        async with async_playwright() as pw:
            browser = None
            while True:
                await asyncio.sleep(POLL_S)
                if self.run or self.offer or self.off or time.monotonic() < self.muted_until or self.other_busy():
                    continue
                try:
                    if browser is None or not browser.is_connected():
                        browser = await pw.chromium.connect_over_cdp(CDP)
                    pages = [p for c in browser.contexts for p in c.pages if p.url.startswith(ERP)]
                    form = None
                    for p in pages:
                        form = await p.evaluate(READ_FORM, list(FIELDS))
                        if form is not None:
                            break
                    doc = await asyncio.to_thread(preview_doc)
                    done = await asyncio.to_thread(booked_numbers)
                except Exception as err:  # Chrome or the ERP not up yet: try again
                    log(f"cannot read the screen yet: {err!r:.120}")
                    browser = None
                    await asyncio.sleep(3)
                    continue
                focus = form.pop("__focus", "") if form else ""
                if form and form.pop("__booked", False):
                    form = None  # "Gebucht als ...": a booked bill is not a fresh one
                    self.armed = False
                if form is not None and not any(form.values()) and not self.armed:
                    self.armed = True
                    log("sees an empty 'Neue Rechnung' form: following what you enter")
                elif form is None and self.armed:
                    self.armed = False  # left the form: the next one must start empty again
                if not self.armed:
                    form = None  # a form filled before we watched (or by us) is never evidence
                key = json.dumps(form, sort_keys=True)
                if key != self.last_form:
                    self.last_form, self.since = key, time.monotonic()
                open_items = [i for i in all_items if i["want"]["erp-invoice-no"].lower() not in done]
                now = time.monotonic()
                ranked = sorted(((sc, i) for i in open_items
                                 if self.muted_items.get(i["id"], 0) < now and (sc := score(form, doc, i, open_items)) is not None),
                                key=lambda x: -x[0][0])
                if not ranked:
                    continue
                (best, st), item = ranked[0]
                second = ranked[1][0][0] if len(ranked) > 1 else 0.0
                paused = time.monotonic() - self.since >= PAUSE_S
                seen = f"{item['id']} {best:.1f}/{THRESHOLD:g}"
                if best > 0 and seen != self.last_seen:  # what it recognises, each time that changes
                    self.last_seen = seen
                    marks = " ".join(f"{k.removeprefix('erp-')}{'✓' if v == 'done' else '…' if v == 'typing' else '·'}" for k, v in st.items())
                    log(f"sees: invoice {item['id']} score {best:.1f} of {THRESHOLD:g} (next best {second:.1f})"
                        f"{' · PDF open' if doc.endswith(item['id'] + '.pdf') else ''}{' · ' + marks if marks else ''}")
                # a natural pause: unchanged for PAUSE_S and the focused field is empty or complete, never half typed
                settled = st.get(focus, "empty") in ("empty", "done") if focus in FIELDS else True
                if best >= THRESHOLD + self.bar_add and best - second >= MARGIN and paused and settled:
                    await self._suggest(item, st, len(open_items))

    async def _suggest(self, item: dict, st: dict[str, str], n_open: int) -> None:
        left = sum(1 for v in st.values() if v != "done")
        others = n_open - 1
        msg = f"You're entering invoice {item['id']}. Shall I finish it ({left} fields left)"
        msg += f" and book the other {others}?" if others else "?"
        self.offer = {"id": f"rc-{uuid.uuid4().hex[:8]}", "item": item["id"]}
        log(f"offer: {item['id']} fields {st} -> {msg}")
        await self.send({
            "type": "pet:suggest", "suggestionId": self.offer["id"], "origin": "recall", "skillId": "invoice-to-erp",
            "sopReady": True, "message": msg, "eligibleCount": n_open, "traceId": None,
            "choices": ["accept", "not_now", "never"], "workflowName": WORKFLOW, "workflowKey": "invoice-to-erp",
            "steps": [{"label": x["label"], "app": x["app"]} for x in STEPS],
        })

    # ---- T0035: the notch's "maybe" list: search the stored processes, pick one ----

    def search_items(self) -> list:
        """The stored workflows (recipes/workflows) as search items."""
        from brain.search import Item, app_of
        out = []
        for f in sorted((ROOT / "recipes" / "workflows").glob("*.json")):
            try:
                w = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            if w.get("status", "live") != "live":
                continue
            apps = sorted(w.get("apps", []), key=lambda a: a.get("role") != "source")
            labels = [x.get("label", "") for fs in w.get("fields", {}).values() for x in fs]
            steps = [s.get("label", "") for s in w.get("steps", [])]
            about = " · ".join([w.get("kind", ""), *[a.get("what", "") for a in apps], *steps, *labels])
            out.append(Item(w["id"], w.get("name", w["id"]), about, list(dict.fromkeys(app_of(f"{a.get('app', '')} {a.get('what', '')}") for a in apps))))
        return out

    async def search(self, msg: dict) -> None:
        from brain.search import search
        query = str(msg.get("query", ""))[:200]
        hits = await asyncio.to_thread(search, query, self.search_items(), os.getenv("PET_SEARCH_MODEL", "1") != "0")
        log(f"search {query!r}: " + (", ".join(f"{h['key']} {h['p']:.0%}" for h in hits) or "nothing"))
        await self.send({"type": "search:result", "query": msg.get("query", ""), "hits": hits})

    async def other(self, msg: dict) -> None:
        """The "Other" field: this recogniser only searches (PET_RECOGNISER=model plans and runs new tasks)."""
        await self.search({"query": msg.get("text", "")})

    async def pick(self, msg: dict) -> None:
        """Only the workflow model (PET_RECOGNISER=model) can offer a stored workflow on request."""
        log(f"pick {msg.get('key')!r}: this recogniser cannot offer it (PET_RECOGNISER=model can)")

    # ---- the human's answer ----

    def owns(self, suggestion_id: str | None) -> bool:
        return bool(suggestion_id) and str(suggestion_id).startswith("rc-")

    async def choice(self, msg: dict) -> None:
        if not self.offer or msg.get("suggestionId") != self.offer["id"]:
            return
        choice, self._last_item, self.offer = msg.get("choice"), self.offer["item"], None
        log(f"choice: {choice}")
        if choice == "not_now":  # quiet for this invoice; the others need 2 points more this session
            self.muted_items[self._last_item] = time.monotonic() + MUTE_S
            self.bar_add += 2
            await self.send({"type": "watch:state", "watching": True})
        elif choice == "never":
            self.off = True
            await self.send({"type": "watch:state", "watching": True})
        elif choice == "accept":
            self.run = {"id": "starting"}  # no second offer while it starts
            self.run_task = asyncio.create_task(self._run())  # never block the pet's socket: Stop must get through

    # ---- the takeover ----

    async def _run(self) -> None:
        run_id = f"rc-run-{uuid.uuid4().hex[:6]}"
        module = self.takeover_module or ("executor.prototype_scripted_invoices" if TAKEOVER == "scripted" else "executor.prototype_cua_invoices")
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-u", "-m", module, "--events", cwd=str(ROOT),
                env={**os.environ, "PET_STEER": self.takeover_steer or "", **self.takeover_env},
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, limit=1 << 22)
        except Exception as err:
            log(f"takeover {run_id} could not start: {err!r}")
            self.run = None
            await self.send({"type": "run:done", "runId": run_id, "verified": 0, "failed": 0, "skipped": 0, "handedBack": 0, "canSave": False})
            return
        stop_now = bool(self.run and self.run.get("cancel"))  # Stop came while it was starting
        self.run = {"id": run_id, "proc": proc, "steps_sent": False}
        if stop_now:
            self._stop(proc)
        self.agent_active(True)
        log(f"takeover {run_id} started (pid {proc.pid})")
        # at once, not at the agent's first action (seconds later): the pet switches to working, glow and step list on
        self.run["steps_sent"] = True
        await self.send({"type": "run:progress", "runId": run_id, "rowId": "", "done": 0, "total": 0, "label": "Starting · ",
                         "parked": 0, "steps": self.takeover_steps or STEPS})
        last: dict = {}
        try:
            assert proc.stdout
            async for raw in proc.stdout:
                line = raw.decode(errors="replace").rstrip()
                if not line.startswith("@@ "):
                    log("  " + line)
                    continue
                try:
                    ev = json.loads(line[3:])
                except ValueError:
                    log("  (unreadable event) " + line[:200])
                    continue
                last = ev
                if ev.get("end"):
                    break
                frame = {"type": "run:progress", "runId": run_id, "rowId": ev.get("row"), "done": ev.get("done", 0),
                         "total": ev.get("total", 0), "label": f"{ev.get('label', '')} · {ev.get('row', '')}", "parked": 0,
                         "stepId": ev.get("step") or step_id(ev.get("label", ""))}
                if ev.get("x") is not None and ev.get("y") is not None:  # where the agent clicks (screen points): the pet's marble goes there
                    w, h = self.screen()
                    frame["target"] = {"fx": round(min(1.0, max(0.0, ev["x"] / w)), 4), "fy": round(min(1.0, max(0.0, ev["y"] / h)), 4)}
                if not self.run["steps_sent"]:
                    self.run["steps_sent"] = True
                    frame["steps"] = self.takeover_steps or STEPS
                await self.send(frame)
            await proc.wait()
        finally:
            if proc.returncode is None:  # the loop broke off (e.g. a line over the limit): never leave the agent unsupervised
                proc.terminate()
            self.agent_active(False)
            results = last.get("results") or []
            booked = sum(1 for r in results if r["result"].startswith(("booked", "continued: booked", "already booked", "contacted", "done")))
            skipped = sum(1 for r in results if "skipped" in r["result"] or "asked" in r["result"])
            await self.send({"type": "run:done", "runId": run_id, "verified": booked,
                             "failed": len(results) - booked - skipped, "skipped": skipped, "handedBack": 0, "canSave": False})
            log(f"takeover {run_id} ended: {results or 'stopped'}")
            self.run = None
            self.last_form, self.since, self.armed, self.last_seen = "", time.monotonic(), False, ""

    async def cancel_run(self, why: str) -> bool:
        run = self.run
        if not run:
            return False
        log(f"{why}: stopping takeover {run['id']}")
        proc = run.get("proc")
        if proc is None:  # still starting: _run stops it as soon as it exists
            run["cancel"] = True
            return True
        self._stop(proc)
        return True

    @staticmethod
    def screen() -> tuple[float, float]:
        from brain.server import screen_size
        return screen_size()

    @staticmethod
    def _stop(proc) -> None:
        if proc.returncode is None:
            proc.send_signal(signal.SIGINT)  # the runner stops between actions and reports what is booked
            asyncio.get_running_loop().call_later(8, lambda: proc.returncode is None and proc.terminate())
