# ruff: noqa: E501  (T0032 first cut; wrap later)
"""Recipe mode with the workflow model (T0032): watch real work, print the probabilities, offer through the pet.

Switch it on with PET_RECOGNISER=model (the default stays brain/recipe_live.py's item scorer):

    PET_RECOGNISER=model demo/start_invoice_demo.sh

It reads the frontmost app (Quartz), Preview's front document (AppleScript) and the front Chrome page over CDP
(URL, title, heading, field labels and values, button clicks), feeds brain/workflow_model.py and

  - prints every observation with the probabilities of the stored workflows (recipes/workflows/*.json),
  - prints the candidates once a stored workflow is likely, and the definitive one at 95 %,
  - sends ONE `pet:suggest` when a workflow is definitive and its steps happened in order.
  - T0035: before that, while it is unsure, sends `pet:candidates` (the notch shows a marble xN and, on hover,
    the list). `pet:pick` from that list (or its search) offers that workflow at once.
  - X on the offer (not_now) goes straight back to that list, open: the two best other workflows and the search
    ("Other"). Recognition starts again from zero (the loop, `_again`): the declined workflow can be recognised and
    offered again when the person starts it again. The same happens after an agent run. Open apps are left alone.
  - The offer has a steer field: the typed words adjust its steps (`brain/workflow_steer.py`) and the pet gets
    a new offer with them; accept hands the words and the adjusted steps to the agent (env PET_STEER).

"Accept" starts the agent for the workflows in AGENTS (invoice, HR outreach). The others are offered without
Accept or steer field: "I can't do this one yet", choice "learn" (Show me once). The person does it by hand while
Assist me watches, and the Routines review can save it as a User Routine.

Env: PET_DECIDE=0 turns the decision model off (gpt-6-luna, asked once per unknown document or screen).
     WATCH_FRONT_FILE: a JSON file {"bundle", "title"} read instead of asking macOS (scripted checks only).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

from brain import workflow_model as wm
from brain.recipe_live import CDP, ROOT, RecipeWatch

POLL_S, SETTLE_S = 0.5, 1.2
CHROME, PREVIEW, EXCEL = "com.google.Chrome", "com.apple.Preview", "com.microsoft.Excel"
DOC_DIRS = [Path(os.getenv("INVOICES_DIR", Path.home() / "Desktop" / "Invoices")), ROOT / "demo" / "invoices"]
FRONT_FILE = os.getenv("WATCH_FRONT_FILE")

READ_PAGE = """() => {
  // clicks are kept in sessionStorage: a page that reloads right after the click (recruit.demo) must not lose it
  const take = () => { try { const c = JSON.parse(sessionStorage.getItem('__wf_clicks') || '[]'); sessionStorage.removeItem('__wf_clicks'); return c; } catch (e) { return []; } };
  if (!window.__wf) {
    window.__wf = true;
    document.addEventListener('click', e => {
      const b = e.target.closest('button,[role=button],input[type=submit]');
      if (!b) return;
      try { sessionStorage.setItem('__wf_clicks', JSON.stringify([...JSON.parse(sessionStorage.getItem('__wf_clicks') || '[]'), (b.innerText || b.value || '').trim().slice(0, 60)])); } catch (e) {}
    }, true);
  }
  const lab = el => {
    const l = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
    let t = '';
    if (l) t = [...l.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' ').trim() || l.innerText.trim();
    return t || el.getAttribute('aria-label') || el.placeholder || el.name || '';
  };
  const els = [...document.querySelectorAll('input:not([type=hidden]):not([type=file]):not([type=submit]),select,textarea')].filter(e => e.offsetParent !== null);
  const n = {};
  const fields = els.map(e => ({
    label: lab(e),
    key: (l => l + '#' + (n[l] = (n[l] || 0) + 1))(lab(e)),  // two fields may share a label (two "Applicant" pickers on the calendar)
    value: e.tagName === 'SELECT' ? ((e.selectedOptions[0] && e.value !== '') ? e.selectedOptions[0].text : '') : e.value,
    kind: e.tagName === 'SELECT' ? 'choice' : (e.type === 'date' ? 'date' : 'text'),
    focus: document.activeElement === e,
  }));
  return {url: location.href.split('?')[0], title: document.title, visible: document.visibilityState === 'visible', focused: document.hasFocus(),
          heading: (document.querySelector('h1') || {}).innerText || '', fields, clicks: take()};
}"""


def say(msg: str = "") -> None:
    print(f"[wf] {msg}" if msg else "", flush=True)


def front_app() -> tuple[str, str]:
    if FRONT_FILE:
        try:
            d = json.loads(Path(FRONT_FILE).read_text())
            return d.get("bundle", ""), d.get("title", "")
        except (OSError, ValueError):
            return "", ""
    import Quartz
    from AppKit import NSRunningApplication
    wins = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
    for w in wins or []:
        if w.get("kCGWindowLayer") == 0:
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(w["kCGWindowOwnerPID"])
            return (app.bundleIdentifier() if app else "") or "", w.get("kCGWindowOwnerName", "")
    return "", ""


def front_window_title() -> str:
    """The title of the front window. For Chrome that is the title of the tab the person is on: with several tabs
    open, the pages themselves cannot tell (over CDP every tab reports itself visible and focused)."""
    if FRONT_FILE:
        return ""
    import Quartz
    wins = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID)
    title = next((w.get("kCGWindowName") or "" for w in wins or [] if w.get("kCGWindowLayer") == 0), "")
    return title or chrome_front_title()


def chrome_front_title() -> str:
    """Without Screen Recording permission macOS hides every window title (empty above). Chrome itself still says which
    tab its front window shows; without this the brain stayed on the first site it saw (read recruit.demo while the
    person typed in the ERP)."""
    script = 'if application "Google Chrome" is running then tell application "Google Chrome" to get title of active tab of front window'
    try:
        return subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:
        return ""


def can_read_window_titles() -> bool:
    try:
        import Quartz
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        return True  # cannot tell: no warning


def preview_doc() -> str:
    if FRONT_FILE:
        return front_app()[1]
    out = subprocess.run(["osascript", "-e", 'tell application "Preview" to get name of front document'], capture_output=True, text=True, timeout=3)
    return out.stdout.strip()


def excel_doc() -> str:
    if FRONT_FILE:
        return front_app()[1]
    out = subprocess.run(["osascript", "-e", 'tell application "Microsoft Excel" to get name of active workbook'], capture_output=True, text=True, timeout=3)
    return out.stdout.strip()


def doc_text(name: str) -> str | None:
    """First page of the open document, for the decision model's "what kind of document is this?"."""
    for d in DOC_DIRS:
        f = d / name
        if f.exists() and f.suffix.lower() == ".pdf":
            try:
                from pypdf import PdfReader
                return " · ".join((PdfReader(f).pages[0].extract_text() or "").split("\n"))[:700] or None
            except Exception:  # an unreadable PDF: no question is asked
                return None
    return None


class SafeDecider:
    """The decision model, but a failed call (no key, timeout) never stops the watching."""

    def __init__(self, M: wm.Model) -> None:
        self.inner = wm.RealDecider(M)

    def doc(self, e: dict, M: wm.Model) -> dict:
        try:
            dist = self.inner.doc(e, M)
            say(f"   asked the decision model: what kind of document is '{e.get('title')}'? -> " + ", ".join(f"{k} {v:.0%}" for k, v in sorted(dist.items(), key=lambda x: -x[1])[:2]))
            return dist
        except Exception as err:
            say(f"   decision model failed (document): {err!r:.120}")
            return {}

    def screen(self, e: dict, tree: dict, M: wm.Model) -> tuple[dict, dict]:
        try:
            dist, lmap = self.inner.screen(e, tree, M)
            say("   asked the decision model: which stored screen is this? -> " + ", ".join(f"{k} {v:.0%}" for k, v in sorted(dist.items(), key=lambda x: -x[1])[:2]))
            return dist, lmap
        except Exception as err:
            say(f"   decision model failed (screen): {err!r:.120}")
            return {"none": 1.0}, {}


# workflows with an agent: the module recipe_live's takeover starts (None = its invoice agent). Each follows its SOP with the same CUA graph.
AGAIN_QUIET_S = 15  # after an answer or a run: no new offer for this long
DONE_HOLD_S = 6  # the result card stays this long after a run
AGENTS: dict[str, str | None] = {"invoice_to_erp": None, "hr_linkedin_outreach": "executor.prototype_cua_hr_outreach"}
GENERIC = "executor.cua_task"  # T0034 "Other": any step list in the ERP or on recruit.demo (generic CUA runner)
HOSTS = {"127.0.0.1:8792": "erp", "127.0.0.1:8793": "hr"}  # where the generic runner can act
AFTER_ONE_BY_HAND = {"hr_linkedin_outreach"}  # offered only after the first Connect by hand, even when a typed message already makes it certain
INVOICE_W = "invoice_to_erp"  # offered only while an invoice PDF is not booked yet (after a run the person often stays in the ERP)


def invoices_left() -> int | None:
    """Invoice PDFs in the folder that the ERP has not booked yet; None when the ERP cannot be asked."""
    from brain.recipe_live import booked_numbers, items
    try:
        done = booked_numbers()
        return sum(1 for i in items() if i["want"]["erp-invoice-no"].lower() not in done)
    except Exception:
        return None


class WorkflowWatch(RecipeWatch):
    def __init__(self, send, agent_active=lambda _on: None) -> None:
        super().__init__(send, agent_active)
        spec = wm.load_spec(ROOT / "recipes")
        bg_file = ROOT / "recipes" / "background.json"  # rates measured once from a real recording (numbers only)
        bg = json.loads(bg_file.read_text()) if bg_file.exists() else wm.BG_DEFAULT
        self.M = wm.Model(wm.open_db(bg, spec))
        self.decide = os.getenv("PET_DECIDE", "1") != "0"
        self.items = {i.key: i for i in self.search_items()}  # T0035: name and apps per workflow, for the pet
        self.sent_cands: tuple = ()  # T0035: what the pet shows now, so an unchanged list is not sent again
        self.left, self.left_at, self.left_said = None, 0.0, False  # invoices_left(), asked at most every 3 s; the log says it once
        self._fresh()
        say(f"{len(self.M.wfs)} stored workflows: " + ", ".join(self.M.wfs))
        say(f"background rates: {'measured' if bg.get('measured') else 'defaults'} · decision model: {'on' if self.decide else 'off'} · "
            f"candidates from {self.M.par['show_at']:.0%}, definitive at {self.M.par['offer_at']:.0%} · accept starts an agent for: {', '.join(AGENTS)}")
        if not FRONT_FILE and not can_read_window_titles():
            say("no Screen Recording permission for this terminal: window titles are hidden, the front Chrome tab is asked from Chrome instead "
                "(System Settings → Privacy & Security → Screen Recording)")

    def _fresh(self) -> None:
        self.live = wm.Live(self.M, seq_gate=True, decider=SafeDecider(self.M) if self.decide else None)
        self.live.after_finish = AFTER_ONE_BY_HAND
        self.t0 = time.time()
        self.key: tuple | None = None
        self.base: dict[str, dict[str, str]] = {}   # url -> {label: value} as last seen
        self.pending: dict[tuple, tuple] = {}       # (url, label) -> (value, kind, since)
        self.page_sig: dict[str, tuple[str, float]] = {}  # url -> (what the page showed, when that last changed)
        self.printed = 0
        self.stage = "quiet"
        self.answered: set[str] = set()             # workflows the human already answered an offer for, this session
        self.declined: str | None = None            # X on this offer: the list shows the two best others until the next offer
        self.declined_keys: list[str] = []
        self.declined_p: dict[str, float] = {}      # their odds at the X: the fresh session starts at 0 for every workflow
        self.reset_at = 0.0

    def forget_offer(self) -> None:
        super().forget_offer()
        self.sent_cands = ()  # the pet lost its list too: send it again

    def reset_offers(self) -> None:
        super().reset_offers()
        self._fresh()

    # ---- one look at the screen (runs in a thread: Quartz, AppleScript and the decision model may block) ----

    def _feed(self, **e) -> None:
        e["t"] = time.time() - self.t0
        self.live.feed(e)

    def _tick(self, pages: list[dict]) -> None:
        bundle, app = front_app()
        page = None
        if bundle == CHROME:
            page = self._front_page(pages)
            key = (bundle, page["title"], page["url"]) if page else (bundle, app, None)
        elif bundle == PREVIEW:
            key = (bundle, preview_doc() or app, None)
        elif bundle == EXCEL:
            key = (bundle, excel_doc() or app, None)
        else:
            key = (bundle, app, None)
        if key != self.key:
            self.key = key
            self._feed(kind="window", bundle=key[0], title=key[1], url=key[2], doc_text=doc_text(key[1]) if bundle == PREVIEW else None)
            if page and page["fields"]:
                self._feed(kind="ax_tree", heading=page["heading"], labels=[f["label"] for f in page["fields"]])
                self.base.setdefault(page["url"], {f["key"]: f["value"] for f in page["fields"]})  # what was there before we watched is no evidence
            else:
                self.live.flush()
        if page:
            self._fields(page)
            for label in page["clicks"]:
                self._feed(kind="ax_click", label=label)

    def _front_page(self, pages: list[dict]) -> dict | None:
        """The Chrome page the person is on: the focused one, else the visible one that changed last (several windows)."""
        now = time.time()
        for p in pages:
            sig = json.dumps([p["title"], p["fields"], p["clicks"]], sort_keys=True)
            if self.page_sig.get(p["url"], ("", 0.0))[0] != sig:
                self.page_sig[p["url"]] = (sig, now)
        visible = [p for p in pages if p["visible"]]
        title = front_window_title()
        named = [p for p in visible if title and p["title"] == title]  # the tab in front, by the window's title
        if named:
            front = sorted(named, key=lambda p: -self.page_sig[p["url"]][1])[0]
            self.front_tab = front["url"].split("/")[2] if "//" in front["url"] else front["url"]
            return front
        # no tab has the window's title right now (the page is loading, or its title just changed): stay on the tab
        # the person was on, by its site. Falling back to "the first tab" made the ERP flicker in during HR work.
        same = [p for p in visible if getattr(self, "front_tab", None) and f"//{self.front_tab}/" in p["url"] + "/"]
        if same:
            return sorted(same, key=lambda p: -self.page_sig[p["url"]][1])[0]
        focused = [p for p in visible if p["focused"]]
        return (focused or sorted(visible, key=lambda p: -self.page_sig[p["url"]][1]) or [None])[0]

    def _fields(self, page: dict) -> None:
        url, now = page["url"], time.time()
        base = self.base.setdefault(url, {f["key"]: f["value"] for f in page["fields"]})
        changed = [f for f in page["fields"] if f["value"] != base.get(f["key"], "")]
        if len(changed) > 1 and not any((url, f["key"]) in self.pending for f in changed):
            # several fields changed at once: one pick filled the others (the supplier fills the bank details). Count the pick only.
            lead = next((f for f in changed if f["focus"]), None) or next((f for f in changed if f["kind"] == "choice"), changed[0])
            for f in changed:
                if f is not lead:
                    base[f["key"]] = f["value"]
            changed = [lead]
        for f in changed:
            k = (url, f["key"])
            if not f["value"]:
                base[f["key"]] = ""
                self.pending.pop(k, None)
                continue
            old = self.pending.get(k)
            if old is None or old[0] != f["value"]:
                old = self.pending[k] = (f["value"], f["kind"], now)
            if f["kind"] != "text" or not f["focus"] or now - old[2] >= SETTLE_S:  # typed text counts once the person pauses or leaves the field
                self._feed(kind="ax_value", label=f["label"], shape=f["kind"] if f["kind"] != "text" else wm.shape(f["value"]), value=None)
                base[f["key"]] = f["value"]
                self.pending.pop(k, None)

    # ---- what the terminal shows ----

    def _print(self) -> None:
        lv, M = self.live, self.M
        for t, what, ranked, p_none, p_other in lv.trace[self.printed:]:
            say()
            say(f"{t:6.1f}s  {what}")
            for p, w in ranked:
                if p >= 0.01:
                    n = round(p * 24)
                    say(f"         {M.wfs[w]['name'][:42]:42} {'█' * n}{'░' * (24 - n)} {p:4.0%}")
            say(f"         (form work that is not stored {p_other:.0%} · nothing {p_none:.0%})")
        self.printed = len(lv.trace)
        stage, detail = self._stage()
        if (stage, detail) != self.stage:
            self.stage = (stage, detail)
            if stage != "quiet":
                say(f"   >>> {stage.upper()}: {detail}")

    def _stage(self) -> tuple[str, str]:
        lv, M = self.live, self.M
        ranked = sorted(((lv.p[w], w) for w in M.wfs), reverse=True)
        top_p, top = ranked[0]
        if top_p >= M.par["offer_at"]:
            hold = "the document has not been opened" if "source" not in lv.seen[top] else "no field filled yet" if lv.ready[top] < 1 else ""
            return "definitive", f"{M.wfs[top]['name']} ({top_p:.0%}) · {lv.pet_line(top)} · " + (f"offer held: {hold}" if hold else "would offer now")
        if sum(p for p, _ in ranked) >= M.par["show_at"]:
            return "candidates", "  |  ".join(f"{M.wfs[w]['name']} {lv.p[w]:.0%}" for w in lv.candidates())
        return "quiet", ""

    # ---- the loop ----

    async def _loop(self) -> None:
        from playwright.async_api import async_playwright
        self._fresh()
        async with async_playwright() as pw:
            browser = None
            while True:
                await asyncio.sleep(POLL_S)
                if self.run:  # the agent is working: its clicks are not the person's
                    continue
                pages = []
                try:
                    if browser is None or not browser.is_connected():
                        browser = await pw.chromium.connect_over_cdp(CDP)
                    for ctx in browser.contexts:
                        for p in ctx.pages:
                            if p.url.startswith("http"):
                                pages.append(await p.evaluate(READ_PAGE))
                except Exception as err:  # Chrome not up yet, or a page navigated while we read it
                    if "navigat" not in repr(err) and "context" not in repr(err):
                        say(f"cannot read Chrome yet: {err!r:.120}")
                        browser = None
                        await asyncio.sleep(3)
                    continue
                try:
                    await asyncio.to_thread(self._tick, pages)
                except Exception as err:
                    say(f"could not read the screen: {err!r:.160}")
                    continue
                try:
                    self._print()
                    await self._react()
                except Exception as err:  # one bad look must not end recognition for the session
                    say(f"could not react to the screen: {err!r:.160}")

    async def _react(self) -> None:
        """After each look: update the list, offer a definitive workflow, start fresh after a workflow finished by hand."""
        lv = self.live
        await self._candidates()
        if lv.offered and lv.offered[1] not in self.answered and not (self.run or self.offer or self.off or time.monotonic() < self.muted_until or self.other_busy()):
            if await self._nothing_left(lv.offered[1]):
                if not self.left_said:
                    self.left_said = True
                    say("   every invoice is booked: no offer")
            else:
                await self._offer(lv.offered[1])
        if lv.finished and not self.reset_at:
            self.reset_at = time.time() + 4
        # not while the list after X is open: a fresh session would empty it at once (HR: X right after the first Connect)
        if self.reset_at and time.time() >= self.reset_at and not self.offer and not self.declined:
            say("   the workflow was finished by hand: starting a fresh session")
            self._fresh()

    async def _nothing_left(self, w: str) -> bool:
        """The invoice workflow with every invoice booked: nothing to offer. Any other workflow: False."""
        if w != INVOICE_W:
            return False
        if time.monotonic() - self.left_at > 3:
            self.left, self.left_at = await asyncio.to_thread(invoices_left), time.monotonic()
            self.left_said = self.left_said and self.left == 0
        return self.left == 0

    async def _candidates(self, open_list: bool = False) -> None:
        """T0035: the likely workflows while it is not sure (stage 'candidates'), at most 2 (+ the search, "Other"); [] clears them.
        After X on an offer: the two best workflows not answered yet, whatever their odds, so the list is never empty."""
        lv, M = self.live, self.M
        quiet = self.run or self.offer or self.off or time.monotonic() < self.muted_until or self.other_busy()
        if quiet:
            keys = []
        elif self.declined:
            keys = [w for w in self.declined_keys if w not in self.answered]  # fixed at the X: recognition itself started again from zero
        else:
            keys = lv.candidates()[:2] if self._stage()[0] == "candidates" else []  # top 2 with their odds, until the offer (@Duysburg 2026-12-13)
            if INVOICE_W in keys and await self._nothing_left(INVOICE_W):  # nothing left to book: not a guess worth showing
                keys = [w for w in keys if w != INVOICE_W]
        p = self.declined_p if self.declined else lv.p
        sig = tuple((w, round(p[w] * 20)) for w in keys)  # 5 % steps: small wobbles are not news
        if sig == self.sent_cands and not open_list:
            return
        open_list = open_list or bool(keys)  # the list shows itself whenever it changes (5 % steps), not only on hover
        self.sent_cands = sig
        await self.send({"type": "pet:candidates", "open": open_list, "candidates": [
            {"key": w, "name": M.wfs[w]["name"], "p": round(p[w], 2), "apps": self.items[w].apps if w in self.items else ["browser"]} for w in keys]})

    async def pick(self, msg: dict) -> None:
        """T0035: the user picked a workflow in the maybe list or its search: offer it now, even if muted."""
        w = msg.get("key")
        if w not in self.M.wfs or self.run or self.offer or self.other_busy():
            say(f"   >>> PICK {w!r} ignored" + (" (not a stored workflow)" if w not in self.M.wfs else " (busy)"))
            return
        say(f"   >>> PICKED from the {msg.get('from', 'list')}: {self.M.wfs[w]['name']}")
        self.answered.discard(w)
        self.muted_until = 0.0
        await self._offer(w)

    async def other(self, msg: dict) -> None:
        """T0034: the "Other" field. Never blocks the pet's socket: the model call runs in its own task."""
        self.other_task = asyncio.create_task(self._other(str(msg.get("text") or "").strip()[:300]))

    async def _other(self, text: str) -> None:
        """The person's words become a stored workflow (maybe changed by the words) or a new task for the generic runner."""
        from brain.workflow_other import route
        busy = lambda: self.run or self.offer or self.other_busy()  # noqa: E731
        if not text or busy():
            say(f"   >>> OTHER «{text[:80]}» ignored" + (" (busy)" if text else ""))
            return
        shown = [{"key": k, "name": self.M.wfs[k]["name"]} for k, _b in self.sent_cands if k in self.M.wfs]
        out = await asyncio.to_thread(route, text, shown, list(self.items.values()), os.getenv("PET_SEARCH_MODEL", "1") != "0")
        say(f"   >>> OTHER «{text[:80]}» -> {out}")
        if busy():  # an offer or a run came meanwhile
            return
        if out["kind"] == "existing":
            self.answered.discard(out["key"])
            self.muted_until = 0.0
            await self._offer(out["key"])
            if out["steer"] and self.runnable(out["key"]):
                self.steer_task = asyncio.create_task(self._steer(self.offer["id"], out["steer"]))
        elif out["kind"] == "new":
            self.declined = None
            self.offer = {"id": f"rc-{uuid.uuid4().hex[:8]}", "item": "new", "steps": out["steps"], "said": [text],
                          "new": {"name": out["name"], "target": out["target"]}}
            if self.sent_cands:
                self.sent_cands = ()
                await self.send({"type": "pet:candidates", "candidates": []})
            await self._suggest(f"New task: {out['name']}. I made a plan from your words. Shall I do it?")
        else:  # nothing runs here: the list says so and points to "Show me once"
            await self.send({"type": "search:result", "query": text, "hits": []})

    def _target(self, w: str) -> str | None:
        """erp | hr: the demo app a stored workflow works in, so the generic runner can do it; None: not here (the bank)."""
        return next((HOSTS[h] for sid in self.M.wfs[w]["targets"] if (h := self.M.screens[sid].get("host")) in HOSTS), None)

    def runnable(self, w: str) -> bool:
        """An agent can do it: its own (AGENTS), the generic runner (a stored workflow in a demo app), or a new task."""
        return w == "new" or w in AGENTS or self._target(w) is not None

    def _name(self, w: str) -> str:
        return f"New: {self.offer['new']['name']}" if w == "new" else self.M.wfs[w]["name"]

    def _tiles(self, w: str, labels: list[str]) -> list[dict]:
        """The step tiles of the offer card, each with the app it happens in: the first step where the information is
        read (a PDF, a sheet, a website), the others where it is entered."""
        if w == "new":  # a new task from the "Other" field: read where its app reads, act in the browser
            first = {"erp": "pdf", "hr": "sheet"}[self.offer["new"]["target"]]
            return [{"label": label, "app": first if i == 0 else "browser"} for i, label in enumerate(labels)]
        d = self.M.wfs[w]
        kind = {"com.apple.Preview": "pdf", "com.microsoft.Excel": "sheet"}
        ends = {role: next((kind.get(self.M.screens[sid].get("bundle"), "browser") for sid in d[role + "s"]), "browser") for role in ("source", "target")}
        return [{"label": label, "app": ends["source"] if i == 0 else ends["target"]} for i, label in enumerate(labels)]

    async def _offer(self, w: str) -> None:
        d, lv = self.M.wfs[w], self.live
        self.declined = None
        # set before the first await: the brain's ERP check looks at self.offer meanwhile (one card at a time)
        self.offer = {"id": f"rc-{uuid.uuid4().hex[:8]}", "item": w, "steps": [label for _sid, label, _irr in d["steps"]], "said": []}
        if self.sent_cands:  # T0035: sure now (or picked): the guesses go
            self.sent_cands = ()
            await self.send({"type": "pet:candidates", "candidates": []})
        if not self.runnable(w):  # recognised, but nothing can run it: no "Shall I finish it?" and no Accept
            msg = f"This looks like: {d['name']}. I can't do this one yet."  # the card adds how to show it once
        elif w not in AGENTS:  # the generic runner does it from the stored steps
            msg = f"This looks like: {d['name']}. Shall I do it?"
        elif w in lv.finished:  # the person did one round by hand (one applicant, one invoice): offer the others
            msg = f"This looks like: {d['name']}. You did one by hand. Shall I do the others the same way?"
        else:
            msg = f"This looks like: {d['name']}. {lv.pet_line(w).capitalize()}. Shall I finish it?"
        say(f"   >>> OFFER to the pet: {msg}")
        await self._suggest(msg)

    async def _suggest(self, msg: str) -> None:
        """The offer as the pet shows it: the steps as they stand (adjusted by the steer field, if it was used)."""
        w = self.offer["item"]
        choices = ["accept", "not_now", "never", "steer"] if self.runnable(w) else ["learn", "not_now", "never"]  # no agent: show me once
        await self.send({
            "type": "pet:suggest", "suggestionId": self.offer["id"], "origin": "recall", "skillId": w, "sopReady": True, "message": msg,
            "eligibleCount": 1, "traceId": None, "choices": choices, "workflowName": self._name(w), "workflowKey": w,
            "steps": self._tiles(w, self.offer["steps"]),
        })

    async def _steer(self, offer_id: str, text: str) -> None:
        """The person typed how to change the offer: adjust its steps, then show the offer again with them."""
        from brain.workflow_steer import steer
        o = self.offer
        said = [*o["said"], text]
        out = await asyncio.to_thread(steer, self._name(o["item"]), o["steps"], said)
        if self.offer is not o or o["id"] != offer_id:  # answered or replaced meanwhile
            return
        o.update(id=f"rc-{uuid.uuid4().hex[:8]}", steps=out["steps"], said=said)
        say(f"   >>> STEERED: {out['note']} · " + " → ".join(out["steps"]))
        await self._suggest(f"Adjusted: {out['note']}. Shall I go ahead?")

    async def _run(self) -> None:
        await super()._run()  # the takeover of recipe_live: the CUA agent books the open invoices
        say("   the agent is done")
        self._again()
        await asyncio.sleep(DONE_HOLD_S)  # the pet shows the result, then goes back to watching (as the demo engine does)
        if not (self.offer or self.run):
            await self.send({"type": "watch:state", "watching": True})

    def _again(self, pause: float = AGAIN_QUIET_S) -> None:
        """The loop: an offer was answered or a run ended. Recognition starts from zero for the next workflow; the
        open apps are left as they are. After a run a short pause, so the same card does not come straight back."""
        self._fresh()
        self.muted_until = time.monotonic() + pause if pause else 0.0
        say("   recognition starts again from zero" + (f" (no offer for {pause:.0f} s)" if pause else ""))

    async def choice(self, msg: dict) -> None:
        if not self.offer or msg.get("suggestionId") != self.offer["id"]:
            return
        if msg.get("choice") == "steer":  # the steer field: the offer stays, with adjusted steps
            text = str(msg.get("editedText") or "").strip()[:300]
            if text:
                say(f"   >>> STEER: the person typed «{text[:120]}»")
                self.steer_task = asyncio.create_task(self._steer(self.offer["id"], text))  # never block the pet's socket
            return
        offer, self.offer = self.offer, None
        choice, w = msg.get("choice"), offer["item"]
        self.answered.add(w)
        if choice == "accept" and self.runnable(w):
            say("   >>> ACCEPTED: the agent takes over. Watching pauses until it is done.")
            self.takeover_env = {}
            if w not in AGENTS:  # the generic runner: a stored workflow in a demo app, or a new task from "Other"
                task = offer["new"] if w == "new" else {"name": self.M.wfs[w]["name"], "target": self._target(w)}
                self.takeover_module, self.takeover_steer = GENERIC, None
                self.takeover_steps = [{"id": f"s{i}", "label": label} for i, label in enumerate(offer["steps"], 1)]
                self.takeover_env = {"PET_TASK": json.dumps({**task, "steps": offer["steps"], "said": offer["said"]}, ensure_ascii=False)}
                self.run = {"id": "starting"}
                self.run_task = asyncio.create_task(self._run())
                return
            self.takeover_module = AGENTS[w]
            if not AGENTS[w]:
                self.takeover_steps = None
            elif offer["said"]:  # steered: the adjusted steps (the agent's own step ids no longer line up)
                self.takeover_steps = [{"id": f"steered-{i}", "label": label} for i, label in enumerate(offer["steps"], 1)]
            else:
                self.takeover_steps = [{"id": sid, "label": label} for sid, label, _irr in self.M.wfs[w]["steps"]]
            from brain.workflow_steer import agent_note
            self.takeover_steer = agent_note(offer["said"], offer["steps"]) if offer["said"] else None
            self.run = {"id": "starting"}  # no second offer while it starts
            self.run_task = asyncio.create_task(self._run())  # never block the pet's socket: Stop must get through
            return
        if choice in ("accept", "learn"):  # no agent: the person does it by hand; Assist me keeps watching, Routines can save it
            say("   >>> SHOW ME ONCE: no agent for this workflow. The person does it by hand while the pet watches.")
        elif choice == "never":
            self.off = True
            say("   >>> NEVER: no more offers in this session")
        else:  # X (not now): back to the list, the two best other workflows and the search; recognition starts again from zero
            odds = dict(self.live.p)
            others = [k for _p, k in sorted(((odds[k], k) for k in self.M.wfs), reverse=True) if k != w][:2]
            say("   >>> NOT NOW: back to the list of likely workflows")
            self._again(pause=0)  # the loop: the same workflow can be recognised and offered again when the person starts it again
            self.declined, self.declined_keys = w, others
            self.declined_p = {k: odds[k] for k in others}
        await self.send({"type": "watch:state", "watching": True})
        if self.declined:
            await self._candidates(open_list=True)
