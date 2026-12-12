"""Replay of the demo workflow in a real (visible-cursor) browser, recorded as video.

Workflow: "Fennel & Quart → CRM" (see WORKFLOW.md). A GTM person collects one account from 4
scattered sources (company register, funding database, lead tool, the company's own website)
and enters 1 company + 2 contacts + 1 note into the CRM.

    uv run python "use cases/crm/workflow/replay_demo.py"            # writes video/fennel-quart-to-crm.mp4
    uv run python "use cases/crm/workflow/replay_demo.py" --fast     # no pauses (smoke test)

Values are READ from the pages (not hard-coded), so this also checks that the data is findable.
The same step list exists as a cua-driver `run_script` in cua_replay.js.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

HERE = Path(__file__).parent
CRM = HERE.parent
SITES = (CRM / "data" / "sites" / "index.html").as_uri()
APP = (CRM / "fake-crm" / "index.html").as_uri() + "?reset=1"
VIDEO_DIR = HERE / "video"
FAST = "--fast" in sys.argv

OVERLAY = """
(() => {
  const mk = () => {
    if (document.getElementById('__cur')) return;
    const s = document.createElement('style');
    s.textContent = `#__cur{position:fixed;z-index:2147483647;width:22px;height:22px;pointer-events:none;left:0;top:0;transition:none}
    #__cur svg{filter:drop-shadow(0 1px 2px #0008)} .__rip{position:fixed;z-index:2147483646;border:3px solid #ff7a59;border-radius:50%;width:10px;height:10px;pointer-events:none;animation:__r .5s ease-out forwards}
    @keyframes __r{to{transform:scale(4);opacity:0}} #__cap{position:fixed;z-index:2147483647;left:0;right:0;bottom:0;pointer-events:none;padding:9px 18px;background:#1b1f3bee;color:#fff;
    font:600 15px system-ui;display:flex;gap:12px;align-items:center} #__cap b{background:#ff7a59;border-radius:4px;padding:2px 8px} .__hl{outline:3px solid #ffd43b !important;background:#fff3bf !important}`;
    document.documentElement.appendChild(s);
    const c = document.createElement('div'); c.id = '__cur';
    c.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22"><path d="M3 2l7 18 2.5-7.5L20 10z" fill="#fff" stroke="#111" stroke-width="1.5"/></svg>';
    document.documentElement.appendChild(c);
    let p = [80, 120]; try { p = JSON.parse(sessionStorage.getItem('__p') || '[80,120]'); } catch (e) {}
    c.style.transform = `translate(${p[0]}px,${p[1]}px)`;
    const cap = document.createElement('div'); cap.id = '__cap'; cap.style.display = 'none'; document.documentElement.appendChild(cap);
    try { const t = sessionStorage.getItem('__cap'); if (t) { cap.innerHTML = t; cap.style.display = 'flex'; } } catch (e) {}
    addEventListener('mousemove', (e) => { c.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; try { sessionStorage.setItem('__p', JSON.stringify([e.clientX, e.clientY])); } catch (x) {} }, true);
    addEventListener('mousedown', (e) => { const r = document.createElement('div'); r.className = '__rip'; r.style.left = e.clientX - 5 + 'px'; r.style.top = e.clientY - 5 + 'px'; document.documentElement.appendChild(r); setTimeout(() => r.remove(), 600); }, true);
  };
  if (document.documentElement) mk(); else addEventListener('DOMContentLoaded', mk);
  document.addEventListener('DOMContentLoaded', mk);
})();
"""


def pause(page: Page, ms: int) -> None:
    page.wait_for_timeout(5 if FAST else ms)


def caption(page: Page, step: str, text: str) -> None:
    html = f"<b>{step}</b><span>{text}</span>"
    page.evaluate("""(h) => { try { sessionStorage.setItem('__cap', h); } catch (e) {}
        const c = document.getElementById('__cap'); if (c) { c.innerHTML = h; c.style.display = 'flex'; } }""", html)


def click(page: Page, selector: str, **kw) -> None:
    loc = page.locator(selector).first
    loc.scroll_into_view_if_needed()
    box = loc.bounding_box()
    assert box, f"not visible: {selector}"
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=4 if FAST else 28)
    pause(page, 250)
    loc.click(**kw)
    pause(page, 400)


def read(page: Page, selector: str, highlight: bool = True) -> str:
    loc = page.locator(selector).first
    loc.scroll_into_view_if_needed()
    if highlight:
        loc.evaluate("e => e.classList.add('__hl')")
        pause(page, 700)
    txt = loc.inner_text().strip()
    return txt


def fill(page: Page, testid: str, value: str) -> None:
    sel = f'[data-testid="{testid}"]'
    loc = page.locator(sel)
    box = loc.bounding_box()
    page.mouse.move(box["x"] + 30, box["y"] + box["height"] / 2, steps=4 if FAST else 18)
    loc.click()
    loc.fill("")
    page.keyboard.type(value, delay=0 if FAST else 28)
    pause(page, 150)


def run() -> Path:
    VIDEO_DIR.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1280, "height": 760}, record_video_dir=str(tmp), record_video_size={"width": 1280, "height": 760})
        ctx.add_init_script(OVERLAY)
        page = ctx.new_page()
        got: dict = {}

        # ------------------------------------------------------------------ 1 register
        page.goto(SITES)
        caption(page, "1/5", "Company register: legal name, HRB, address")
        pause(page, 1200)
        click(page, "a:has-text('Registerportal')")
        click(page, "a:has-text('Fennel & Quart')")
        got["legal"] = page.locator("h1").first.inner_text().replace("aktiv", "").strip()
        caption(page, "1/5", "Company register: legal name, HRB, address")
        got["court"] = read(page, "th:text-is('Registergericht') + td")
        got["reg"] = read(page, "th:text-is('Register') + td")
        addr = read(page, "th:text-is('Geschäftsanschrift') + td").split("\n")
        got["street"], got["plz_city"] = addr[0], addr[-1]
        got["city"] = got["plz_city"].split(" ", 1)[1]
        got["industry"] = re.sub(r"\s*\(WZ.*", "", read(page, "th:text-is('Gegenstand') + td"))
        pause(page, 600)

        # ------------------------------------------------------------------ 2 funding database
        page.goto(SITES)
        caption(page, "2/5", "Funding database: domain, headcount, last round")
        click(page, "a:has-text('FundTrack')")
        click(page, "a:has-text('Fennel & Quart')")
        got["domain"] = read(page, "dt:text-is('Website') + dd")
        got["round"] = read(page, "table tr:nth-child(2)").replace("\t", " | ").replace("\n", " ")
        pause(page, 600)

        # ------------------------------------------------------------------ 3 company website
        page.goto(SITES)
        caption(page, "3/5", "Company website: headcount, phone, team e-mails")
        click(page, "a:has-text('Fennel & Quart'):has-text('Firmenwebsite') , li:has-text('Fennel & Quart') a")
        got["employees"] = re.search(r"rund (\d+) Mitarbeiter", read(page, ".hero p")).group(1)
        click(page, "a:has-text('Kontakt')")
        got["phone"] = re.search(r"Telefon\s*([^\n]+)", read(page, "main p:nth-of-type(2)")).group(1).strip()
        click(page, "a:has-text('Team')")
        people = []
        for card in page.locator(".card").all():
            card.evaluate("e => e.classList.add('__hl')")
            name, title, mail = card.inner_text().split("\n")[:3]
            people.append({"name": name, "title": title, "email": mail.replace(" [at] ", "@")})
            pause(page, 900)
        got["people"] = people

        # ------------------------------------------------------------------ 4 lead tool
        page.goto(SITES)
        caption(page, "4/5", "Lead tool: confirm people, titles, source")
        click(page, "a:has-text('LeadScout')")
        for pr in got["people"]:
            click(page, f"a:has-text('{pr['name']}')")
            pr["li_title"] = read(page, ".card p:nth-of-type(1)")
            page.go_back()
            pause(page, 300)
        pause(page, 400)

        # ------------------------------------------------------------------ 5 CRM
        page.goto(APP)
        page.wait_for_selector("[data-testid='nav-kontakte']")
        caption(page, "5/5", "CRM: create company, 2 contacts and a note")
        pause(page, 900)
        click(page, "[data-testid='nav-unternehmen']")
        click(page, "[data-action='menu-create']")
        click(page, "[data-testid='create-new-company']")
        fill(page, "field-name", got["legal"])
        fill(page, "field-domain", got["domain"])
        fill(page, "field-industry", got["industry"])
        fill(page, "field-city", got["city"])
        fill(page, "field-employees", got["employees"])
        fill(page, "field-phone", got["phone"])
        click(page, "[data-testid='btn-save']")
        pause(page, 800)
        for pr in got["people"]:
            click(page, "[data-action='menu-create']")
            click(page, "[data-testid='create-new-contact']")
            first, last = pr["name"].split(" ", 1)
            fill(page, "field-first", first)
            fill(page, "field-last", last)
            fill(page, "field-email", pr["email"])
            fill(page, "field-title", pr["title"])
            page.select_option("[data-testid='field-companyId']", label=got["legal"])
            page.select_option("[data-testid='field-source']", label="LinkedIn")
            pause(page, 400)
            click(page, "[data-testid='btn-save']")
            pause(page, 800)
        click(page, "[data-testid='nav-unternehmen']")
        click(page, f"a:has-text('{got['legal']}')")
        pause(page, 800)
        click(page, "button[data-action='add-note'][data-kind='note']")
        note = (f"Quellen: {got['court']}, {got['reg']}. FundTrack: {got['round']}. "
                f"Mitarbeiter laut Website: {got['employees']}.")
        page.locator("[data-testid='field-text']").click()
        page.keyboard.type(note, delay=0 if FAST else 12)
        pause(page, 400)
        click(page, "[data-testid='btn-save']")
        pause(page, 1800)
        caption(page, "done", "1 company, 2 contacts, 1 note from 4 sources")
        pause(page, 2500)

        # proof: CRM state, read back
        state = page.evaluate("() => { const S = A.S; const c = S.companies[0]; return {company: c, contacts: S.contacts.filter(x => x.companyId === c.id), notes: S.notes.filter(n => n.objId === c.id).length}; }")
        assert state["company"]["name"] == got["legal"] and len(state["contacts"]) == 2 and state["notes"] == 1, state
        vid = page.video.path()
        ctx.close()
        b.close()

    out = VIDEO_DIR / "fennel-quart-to-crm.mp4"
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", vid, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", str(out)], check=True)
    else:
        out = Path(shutil.copy(vid, VIDEO_DIR / "fennel-quart-to-crm.webm"))
    (VIDEO_DIR / "result.json").write_text(__import__("json").dumps({"collected": got, "crm": state}, indent=2, ensure_ascii=False), encoding="utf-8")
    print("video:", out)
    print("crm check:", state["company"]["name"], "|", [c["email"] for c in state["contacts"]])
    return out


if __name__ == "__main__":
    run()
