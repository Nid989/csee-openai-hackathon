# ruff: noqa: E501
"""PROTOTYPE, throwaway: book the demo invoices with a hard-coded script, no AI, but driven like a CUA.

Question this answers: does a scripted run (values read from the PDF file, every step fixed) look and work like the
agent on screen: Finder left, ERP right, the real Mac pointer moving to each file and field, values typed one by one?

    uv run python -m executor.prototype_scripted_invoices --reset      # empty the ERP, then book all invoices
    uv run python -m executor.prototype_scripted_invoices --only 04    # one invoice (file prefix)
    uv run python -m executor.prototype_scripted_invoices --reset --start-as-human 03:4+3
        # takeover test: a stand-in "human" opens 03, fills 4 fields and half types the 5th; the script detects
        # the invoice and the fields done, continues from there, books it, then does the rest

Needs: the ERP on :8792 (demo/erp: npm run dev) and the demo Chrome on CDP :9222 (demo/chrome.sh).
Uses its own drawn cursor (cua-driver agent cursor): your mouse and keyboard stay free for other work. Ctrl-C stops.

How: Finder/Preview windows via AppleScript; Finder file rows via cua-driver's accessibility frames; a drawn side cursor
(cua-driver agent cursor) shows where it acts; Finder opens through the row's AX open action; ERP fields located and typed through Playwright (CDP) after a real click on them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import Quartz  # display size only
from playwright.sync_api import sync_playwright

from executor import cua_agent as ca
from sensor.pdf import PdfSource

ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path(os.getenv("INVOICES_DIR", "~/Desktop/Invoices")).expanduser()  # demo/start_invoice_demo.sh fills it
ERP = "http://127.0.0.1:8792"
CDP = "http://127.0.0.1:9222"
TYPE_DELAY_MS = 12  # minimal delay, still readable


# --- the side cursor (cua-driver's agent cursor overlay; the real pointer is never moved) ----------------------

SESSION = "scripted"
EVENTS = {"on": False, "row": "", "done": 0, "total": 0}  # --events: one "@@ {json}" line per step, for the brain
LABEL = {"erp-vendor": "Lieferant", "erp-invoice-no": "Rechnungsnr.", "erp-date": "Rechnungsdatum", "erp-due": "Fälligkeitsdatum",
         "erp-net": "Nettobetrag", "erp-tax-rate": "Steuersatz", "erp-vat": "Steuerbetrag", "erp-total": "Gesamtbetrag", "erp-book": "Rechnung buchen",
         "erp-new": "Neue Rechnung"}


def emit(**kw) -> None:
    if EVENTS["on"]:
        print("@@ " + json.dumps({"row": EVENTS["row"], "done": EVENTS["done"], "total": EVENTS["total"], **kw}, ensure_ascii=False), flush=True)


def glide(x: float, y: float) -> None:
    """Move the drawn agent cursor (screen points). The user's own pointer and keyboard stay free."""
    ca.cua("move_cursor", {"session": SESSION, "x": round(x), "y": round(y)})


def front_app():
    from AppKit import NSWorkspace
    return NSWorkspace.sharedWorkspace().frontmostApplication()


def keep_front(app) -> None:
    """Give the user's app focus back if one of ours (Finder, Preview, Chrome) took it."""
    if app is not None and front_app() != app:
        app.activateWithOptions_(0)


def osa(script: str) -> str:
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True).stdout.strip()


# --- values from the PDF ---------------------------------------------------------------------------------------

def money(s: str) -> Decimal | None:
    s = re.sub(r"[^\d.,]", "", s)  # drops currency signs and every kind of space
    if not s:
        return None
    dec = max(s.rfind("."), s.rfind(","))
    if dec >= 0 and len(s) - dec - 1 == 2:  # the last separator with 2 digits after is the decimal point
        s = re.sub(r"[.,]", "", s[:dec]) + "." + s[dec + 1:]
    else:
        s = re.sub(r"[.,]", "", s)
    return Decimal(s)


def de(d: Decimal) -> str:  # 1038.28 -> 1.038,28
    return f"{d:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def iso(s: str) -> str:
    for f in ("%d %b %Y", "%B %d, %Y", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), f).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unknown date {s!r}")


def compact(iban: str) -> str:
    return re.sub(r"\s", "", iban).upper()


# --- windows ---------------------------------------------------------------------------------------------------

def screen_size() -> tuple[int, int]:
    b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
    return int(b.size.width), int(b.size.height)


def layout(page, w: int, h: int) -> None:
    half, top = w // 2, 33
    osa(f'tell application "Finder" to set w to make new Finder window to (POSIX file "{FOLDER}" as alias)')
    osa('tell application "Finder" to set current view of front Finder window to list view')
    osa(f'tell application "Finder" to set bounds of front Finder window to {{0, {top}, {half}, {h}}}')
    cdp = page.context.new_cdp_session(page)
    win = cdp.send("Browser.getWindowForTarget")["windowId"]
    cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"windowState": "normal"}})
    cdp.send("Browser.setWindowBounds", {"windowId": win, "bounds": {"left": half, "top": top, "width": w - half, "height": h - top}})
    time.sleep(0.6)


def finder_row(name: str) -> tuple[float, float, str, dict]:
    """Screen point and element token of the file's row in the Finder window (accessibility, via cua-driver)."""
    wins = ca.cua("list_windows", {"app": "Finder", "session": "scripted"}).get("windows") or []
    w = next(x for x in wins if x.get("title") == FOLDER.name and x.get("layer") == 0)
    st = ca.cua("get_window_state", {"pid": w["pid"], "window_id": w["window_id"], "session": "scripted", "query": name,
                                     "tree_format": "elements", "include_screenshot": False})
    e = next(e for e in st.get("elements", []) if e.get("role") == "AXCell" and e.get("label") == name)
    f = e["frame"]
    return f["x"] + 40, f["y"] + f["h"] / 2, e["element_token"], {"pid": w["pid"], "window_id": w["window_id"]}


def open_pdf(path: Path, w: int, h: int) -> None:
    user = front_app()
    x, y, token, win = finder_row(path.name)
    emit(label="Open the PDF", x=x, y=y)
    glide(x, y)
    ca.cua("click", {"session": SESSION, **win, "element_token": token, "action": "open"})
    for _ in range(30):  # wait for Preview to show it
        if osa('tell application "Preview" to get name of front document') == path.name:
            break
        time.sleep(0.1)
    osa(f'tell application "Preview" to set bounds of front window to {{0, 33, {w // 2}, {h}}}')
    keep_front(user)


def close_pdf() -> None:
    osa('tell application "Preview" to close every window')


# --- the ERP (page coordinates -> screen points) ---------------------------------------------------------------

def screen_xy(page, testid: str) -> tuple[float, float]:
    el = page.get_by_test_id(testid)
    el.scroll_into_view_if_needed()
    b = el.bounding_box()
    ox, oy = page.evaluate("[window.screenX, window.screenY + window.outerHeight - window.innerHeight]")
    return ox + b["x"] + min(b["width"] / 2, 60), oy + b["y"] + b["height"] / 2


def field(page, testid: str, text: str | None = None, option: str | None = None, date: str | None = None, append: bool = False) -> None:
    x, y = screen_xy(page, testid)
    emit(label=f"Fill {LABEL.get(testid, testid)}", x=x, y=y)
    el = page.get_by_test_id(testid)
    if option is not None:  # a native <select>: point at it, pick without opening the OS menu
        glide(x, y)
        el.select_option(option)
    else:
        glide(x, y)
        el.click()
        if date is not None:
            el.fill(date)
        else:
            if append:  # the human was still typing this value: go to its end and type the rest
                page.keyboard.press("End")
            else:
                el.fill("")
            page.keyboard.type(text or "", delay=TYPE_DELAY_MS)
            page.keyboard.press("Tab")


def api(path: str, method: str = "GET"):
    req = urllib.request.Request(ERP + path, method=method, data=b"" if method == "POST" else None)
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"null")


def booked() -> list[dict]:
    d = api("/api/invoices")
    return d.get("invoices", d) if isinstance(d, dict) else d


def is_booked(rec) -> bool:
    return any(r.get("invoice_no", "").lower() == rec.fields["InvoiceNo"].lower() for r in booked())


def new_form(page) -> None:
    x, y = screen_xy(page, "erp-new")
    glide(x, y)
    page.get_by_test_id("erp-new").click()
    page.wait_for_url("**/invoices/new")
    if page.get_by_test_id("erp-vendor").input_value() or page.get_by_test_id("erp-booked").count():
        page.goto(ERP + "/invoices/new")
    page.get_by_test_id("erp-book").wait_for(state="visible")
    page.wait_for_function("!document.querySelector('[data-testid=erp-book]').disabled")


# --- what the form should hold for an invoice, and what it holds now ----------------------------------------

ORDER = ["erp-vendor", "erp-invoice-no", "erp-date", "erp-due", "erp-net", "erp-tax-rate", "erp-vat", "erp-total"]
KIND = {"erp-vendor": "option", "erp-tax-rate": "option", "erp-date": "date", "erp-due": "date"}


def targets(rec) -> dict[str, str] | None:
    """The value each field must end with (vendor: the supplier's name; resolved to an id while filling)."""
    f = rec.fields
    total, net, vat = money(f["Total"]), money(f["Net"]), money(f["VAT"])
    if total is None or net is None or vat is None:
        return None
    return {"erp-vendor": f["Vendor"], "erp-invoice-no": f["InvoiceNo"], "erp-date": iso(f["Date"]), "erp-due": iso(f["Due"]),
            "erp-net": de(net), "erp-tax-rate": str(round(vat / net * 100)), "erp-vat": de(vat), "erp-total": de(total)}


def read_form(page) -> dict[str, str]:
    if "/invoices/new" not in page.url:
        return {}
    return page.evaluate("""ids => Object.fromEntries(ids.map(id => {
        const el = document.querySelector(`[data-testid=${id}]`);
        if (!el) return [id, ''];
        if (id === 'erp-vendor') return [id, el.value ? el.selectedOptions[0].textContent.trim() : ''];
        return [id, el.value];
    }))""", ORDER)


def same(testid: str, have: str, want: str) -> bool:
    if not have:
        return False
    if testid in ("erp-net", "erp-vat", "erp-total"):
        return money(have) == money(want)
    return have.strip().lower() == want.strip().lower()


def state_of(have: dict[str, str], want: dict[str, str]) -> dict[str, str]:
    """Per field: done (equals the invoice), typing (a prefix of it), empty, or wrong (something else)."""
    out = {}
    for k in ORDER:
        h, w = have.get(k, ""), want[k]
        if same(k, h, w):
            out[k] = "done"
        elif not h:
            out[k] = "empty"
        elif KIND.get(k) is None and w.lower().startswith(h.lower()):
            out[k] = "typing"
        else:
            out[k] = "wrong"
    return out


def detect(page, recs: list) -> tuple[object | None, dict[str, str]]:
    """Which invoice the human is on: values decide (form vs. each unbooked invoice), the open PDF breaks ties."""
    have = read_form(page)
    if not any(have.values()):
        return None, {}
    front = osa('tell application "Preview" to get name of front document')
    best, best_score, best_state = None, 0.0, {}
    for rec in recs:
        want = targets(rec)
        if not want or is_booked(rec):
            continue
        st = state_of(have, want)
        if any(v == "wrong" and k in ("erp-invoice-no", "erp-total") for k, v in st.items()):
            continue  # the key or the total says it is another invoice
        score = sum({"done": 1, "typing": 0.5}.get(v, 0) for v in st.values()) + (0.5 if front.endswith(rec.id + ".pdf") else 0)
        if score > best_score:
            best, best_score, best_state = rec, score, st
    return best, best_state


# --- fill and book --------------------------------------------------------------------------------------------

def book(page, rec, path: Path, state: dict[str, str] | None = None) -> str:
    """state=None: a fresh form. With a state (takeover), fields already done are left alone."""
    f, want = rec.fields, targets(rec)
    if want is None:
        return "skipped: no total on the invoice"
    if is_booked(rec):
        return "already booked"
    if state is None:
        new_form(page)
        state = {k: "empty" for k in ORDER}
    # supplier: the option with the invoice's name; with several, the one whose IBAN matches the invoice
    opts = page.locator("[data-testid=erp-vendor] option").evaluate_all("os => os.map(o => [o.value, o.textContent.trim()])")
    ids = [v for v, t in opts if v and t.lower() == f["Vendor"].lower()]
    if not ids:
        return f"asked: no supplier named {f['Vendor']!r} in the ERP"
    iban_ok = lambda: not f["IBAN"] or compact(page.get_by_test_id("erp-iban").input_value()) == compact(f["IBAN"])  # noqa: E731
    if state["erp-vendor"] == "done" and not iban_ok():
        state["erp-vendor"] = "wrong"  # the human picked the right name but the wrong twin
    if state["erp-vendor"] != "done":
        vendor = None
        for vid in ids:
            field(page, "erp-vendor", option=vid)
            if len(ids) == 1 or iban_ok():
                vendor = vid
                break
        if vendor is None:
            return f"asked: {len(ids)} suppliers named {f['Vendor']!r}, none with IBAN {f['IBAN']}"
    vendor = page.get_by_test_id("erp-vendor").input_value()
    if not iban_ok():
        return f"asked: the ERP's IBAN for {vendor} differs from the invoice's"
    for k in ORDER[1:]:
        s = state[k]
        if s == "done":
            continue
        if KIND.get(k) == "option":
            field(page, k, option=want[k])
        elif KIND.get(k) == "date":
            field(page, k, date=want[k])
        elif s == "typing":
            have = page.get_by_test_id(k).input_value()
            field(page, k, want[k][len(have):], append=True)
        else:
            field(page, k, want[k])
    net, vat, total = money(f["Net"]), money(f["VAT"]), money(f["Total"])
    if net + vat != total:
        return f"asked: net {net} + tax {vat} != total {total}"
    x, y = screen_xy(page, "erp-book")
    emit(label="Book", x=x, y=y)
    glide(x, y)
    page.get_by_test_id("erp-book").click()
    page.locator("[data-testid=erp-booked], [data-testid=erp-error]").first.wait_for(timeout=5000)
    if page.get_by_test_id("erp-error").count():
        return "ERP refused: " + page.get_by_test_id("erp-error").inner_text()
    got = next((r for r in booked() if r.get("invoice_no", "").lower() == f["InvoiceNo"].lower()), None)
    ok = got and got.get("vendor_id") == vendor and Decimal(str(got.get("total"))) == total
    return f"booked {vendor} {de(total)} (verified in the ERP)" if ok else f"unverified: ERP has {got}"


def fake_start(page, rec, path: Path, n: int, w: int, h: int, typing: int) -> None:
    """--start-as-human: stand in for the human: open this PDF and fill the first n fields (no pointer), optionally
    leaving the next field half typed (`typing` characters)."""
    page.goto(ERP + "/invoices/new")
    page.wait_for_function("!document.querySelector('[data-testid=erp-book]').disabled")
    want = targets(rec)
    opts = page.locator("[data-testid=erp-vendor] option").evaluate_all("os => os.map(o => [o.value, o.textContent.trim()])")
    for k in ORDER[:n]:
        el = page.get_by_test_id(k)
        if k == "erp-vendor":
            el.select_option(next(v for v, t in opts if v and t == want[k]))
        elif KIND.get(k) == "option":
            el.select_option(want[k])
        else:
            el.fill(want[k])
    if typing and n < len(ORDER) and KIND.get(ORDER[n]) is None:
        page.get_by_test_id(ORDER[n]).fill(want[ORDER[n]][:typing])
    open_pdf(path, w, h)


def show(state: dict[str, str]) -> str:
    mark = {"done": "✓", "typing": "…", "empty": "·", "wrong": "✗"}
    return " ".join(f"{k.removeprefix('erp-')}{mark[v]}" for k, v in state.items())


def main(args) -> int:
    EVENTS["on"] = args.events
    if args.reset:
        api("/__reset", "POST")
        print("ERP emptied")
    w, h = screen_size()
    recs = PdfSource(f"pdf:{FOLDER}").snapshot().records
    files = sorted(p for p in FOLDER.glob("*.pdf") if not args.only or p.name.startswith(args.only))
    file_of = {r.id: next(p for p in FOLDER.glob("*.pdf") if p.stem.endswith(r.id)) for r in recs}
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(CDP)
        pages = [p for c in browser.contexts for p in c.pages if p.url.startswith(ERP)]
        page = pages[0] if pages else browser.contexts[0].new_page()
        if not pages:
            page.goto(ERP + "/invoices")
        user = front_app()
        page.bring_to_front()
        layout(page, w, h)
        keep_front(user)
        ca.cua("set_agent_cursor_enabled", {"session": SESSION, "enabled": True})
        if args.start_as_human:  # e.g. 03:4 or 03:4+3 (4 fields done, 3 characters of the 5th typed)
            pre, rest = args.start_as_human.split(":")
            n, _, t = rest.partition("+")
            rec = next(r for r in recs if file_of[r.id].name.startswith(pre))
            fake_start(page, rec, file_of[rec.id], int(n), w, h, int(t or 0))
            print(f"human stand-in: {file_of[rec.id].name} open, first {n} field(s) filled" + (f", next one {t} chars typed" if t else ""))
            keep_front(user)
            time.sleep(1.0)

        results = []
        EVENTS["total"] = sum(1 for r in recs if targets(r) is not None and not is_booked(r) and (not args.only or file_of[r.id].name.startswith(args.only)))
        # 1. takeover: is a half-done invoice on screen? continue it from where the human stopped
        rec, st = detect(page, recs)
        if rec is not None:
            path = file_of[rec.id]
            print(f"\nTAKEOVER {path.name}: {show(st)}")
            EVENTS["row"] = rec.id
            t0 = time.time()
            if not osa('tell application "Preview" to get name of front document').endswith(rec.id + ".pdf"):
                open_pdf(path, w, h)
            try:
                out = book(page, rec, path, state=st)
            finally:
                close_pdf()
            print(f"  -> {out}  ({time.time() - t0:.1f}s)")
            results.append((path.name, "continued: " + out))
            EVENTS["done"] += out.startswith("booked")
            emit(label="Booked" if out.startswith("booked") else out, verified=out.startswith("booked"), result=out)
        elif any(read_form(page).values()):
            print("\nform has values that match no open invoice: leaving it alone, starting fresh")
        # 2. the rest, in folder order, skipping what is booked
        for path in files:
            r = next(x for x in recs if path.stem.endswith(x.id))
            if rec is not None and r.id == rec.id:
                continue
            t0 = time.time()
            EVENTS["row"] = r.id
            print(f"\n{path.name}: {json.dumps({k: v for k, v in r.fields.items() if k != 'Status'}, ensure_ascii=False)}")
            if targets(r) is None or is_booked(r):
                out = book(page, r, path)
            else:
                open_pdf(path, w, h)
                try:
                    out = book(page, r, path)
                finally:
                    close_pdf()
            print(f"  -> {out}  ({time.time() - t0:.1f}s)")
            results.append((path.name, out))
            EVENTS["done"] += out.startswith("booked")
            if not out.startswith("already"):
                emit(label="Booked" if out.startswith("booked") else out, verified=out.startswith("booked"), result=out)
        emit(end=True, results=[{"file": n, "result": o} for n, o in results])
        print("\n=== result")
        for name, out in results:
            print(f"  {name:24} {out}")
        print("  ERP now:", [(r["invoice_no"], r["vendor_id"], r["total"]) for r in booked()])
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reset", action="store_true", help="empty the ERP first")
    p.add_argument("--only", help="only files starting with this, e.g. 04")
    p.add_argument("--events", action="store_true", help="print one '@@ {json}' line per step (the brain reads them)")
    p.add_argument("--start-as-human", metavar="FILE:N[+T]", help="stand in for the human first: open FILE's PDF, fill N fields, type T chars of the next (e.g. 03:4+3)")
    sys.exit(main(p.parse_args()))
