#!/usr/bin/env python3
"""Replay Workflow.mp4 (Marble Cognition) and sap.mp4 (SAP SE) in the user's real Chrome.

One Chrome window that fills the screen, the CRM in tab 1, every source opened as a new tab and switched to like a human:
real mouse moves and clicks (CoreGraphics), real cmd+T / cmd+L / cmd+C / cmd+V (System Events), text marked in the page.

    python3 "use cases/crm/workflow/replay_tabs.py"                 # both flows: Marble, then SAP
    python3 "use cases/crm/workflow/replay_tabs.py" --flow sap      # only one
    python3 "use cases/crm/workflow/replay_tabs.py" --speed 0.6     # faster (pauses x0.6)
    python3 "use cases/crm/workflow/replay_tabs.py" --native-fullscreen   # macOS full screen (green button) instead of filling the screen

Needs (once):
  * Chrome: menu Darstellung > Entwickler > "JavaScript von Apple Events zulassen" (View > Developer > Allow JavaScript from Apple Events)
  * macOS: Accessibility for the app that runs this (Terminal, T3 Code, ...): System Settings > Privacy & Security > Accessibility
  * Chrome logged in to LinkedIn (the profiles are read while logged in, like in the video)
Do not touch mouse or keyboard while it runs. Stop with ctrl+C in the terminal.
"""
import argparse, ctypes, json, os, subprocess, sys, time, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CRM_URL = "file://" + urllib.parse.quote(os.path.join(os.path.dirname(HERE), "fake-crm", "index.html"))
SPEED = 1.0
WIN = None          # id of our Chrome window
TABS = {}           # our name -> Chrome tab id


def pause(s):
    time.sleep(s * SPEED)


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


# ---------------------------------------------------------------- AppleScript / System Events
def osa(script, *args):
    r = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def chrome(body, *args):
    return osa('on run argv\ntell application "Google Chrome"\n' + body + '\nend tell\nend run', *args)


def keys(k, mods=""):
    """k: one character, or a key code as int. mods: 'cmd', 'cmd shift', ..."""
    names = {"cmd": "command", "shift": "shift", "alt": "option", "ctrl": "control"}
    using = (" using {" + ", ".join(names[m] + " down" for m in mods.split()) + "}") if mods else ""
    what = f"key code {k}" if isinstance(k, int) else f'keystroke "{k}"'
    osa(f'tell application "System Events" to {what}{using}')
    time.sleep(0.15)


RETURN, ESC = 36, 53
SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,")


def type_text(text, per_char=0.06):
    """Type like a human; characters a German/US layout might map wrongly go through the clipboard."""
    if all(c in SAFE for c in text):
        for c in text:
            osa('on run argv\ntell application "System Events" to keystroke (item 1 of argv)\nend run', c)
            time.sleep(per_char * SPEED)
    else:
        set_clipboard(text)
        keys("v", "cmd")


def clipboard():
    return subprocess.run(["pbpaste"], capture_output=True, text=True).stdout


def set_clipboard(text):
    subprocess.run(["pbcopy"], input=text, text=True)


# ---------------------------------------------------------------- real mouse (CoreGraphics via ctypes)
_cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")


class _Pt(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


_cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
_cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, _Pt, ctypes.c_uint32]
_cg.CGEventCreate.restype = ctypes.c_void_p
_cg.CGEventCreate.argtypes = [ctypes.c_void_p]
_cg.CGEventGetLocation.restype = _Pt
_cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
_cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
_cg.CFRelease.argtypes = [ctypes.c_void_p]


def _mouse(kind, x, y):
    e = _cg.CGEventCreateMouseEvent(None, kind, _Pt(x, y), 0)
    _cg.CGEventPost(0, e)
    _cg.CFRelease(e)


def mouse_pos():
    e = _cg.CGEventCreate(None)
    p = _cg.CGEventGetLocation(e)
    _cg.CFRelease(e)
    return p.x, p.y


def move(x, y, dur=0.45):
    x0, y0 = mouse_pos()
    n = max(8, int(dur * 60))
    for i in range(1, n + 1):
        t = i / n
        t = t * t * (3 - 2 * t)                       # ease in/out
        _mouse(5, x0 + (x - x0) * t, y0 + (y - y0) * t)   # kCGEventMouseMoved
        time.sleep(dur * SPEED / n)


def click_at(x, y):
    move(x, y)
    time.sleep(0.12)
    _mouse(1, x, y)   # left down
    time.sleep(0.06)
    _mouse(2, x, y)   # left up
    time.sleep(0.25)


# ---------------------------------------------------------------- tabs
def front():
    chrome(f"set index of window id {WIN} to 1\nactivate")
    time.sleep(0.2)


def tab_id():
    return int(chrome(f"return id of active tab of window id {WIN}"))


def wait_loaded(tid, timeout=20):
    end = time.time() + timeout
    time.sleep(0.6)
    while time.time() < end:
        if chrome(f"return loading of tab id {tid} of window id {WIN}") == "false":
            break
        time.sleep(0.3)
    time.sleep(0.8)


def switch(name):
    tid = TABS[name]
    if tab_id() == tid:
        return
    chrome(f"""set w to window id {WIN}
repeat with i from 1 to count tabs of w
  if id of tab i of w is {tid} then set active tab index of w to i
end repeat""")
    log(f"tab -> {name}")
    pause(0.9)


def new_tab_search(name, query):
    """cmd+T, type the query into the address bar, Enter (as in the video)."""
    front()
    keys("t", "cmd")
    pause(0.4)
    type_text(query)
    pause(0.4)
    keys(RETURN)
    TABS[name] = tab_id()
    wait_loaded(TABS[name])
    log(f"new tab {name}: google '{query}'")


def new_tab_url(name, url):
    chrome(f"tell window id {WIN} to make new tab at end of tabs with properties {{URL:(item 1 of argv)}}", url)
    TABS[name] = tab_id()
    wait_loaded(TABS[name])
    log(f"new tab {name}: {url}")


def go(name, url):
    chrome(f"set URL of tab id {TABS[name]} of window id {WIN} to (item 1 of argv)", url)
    wait_loaded(TABS[name])


def url_of(name):
    return chrome(f"return URL of tab id {TABS[name]} of window id {WIN}")


def copy_address_bar(name):
    switch(name)
    keys("l", "cmd")
    pause(0.5)
    keys("c", "cmd")
    pause(0.3)
    keys(ESC)
    log(f"copied address bar: {clipboard()!r}")


# ---------------------------------------------------------------- page JavaScript
JS_LIB = r"""
const __norm = (s) => (s || '').replace(/[\s  ]/g, ' ');
const __vis = (el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
  return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
const __scr = (r) => { const top = window.outerHeight - window.innerHeight, left = window.outerWidth - window.innerWidth;
  return { x: window.screenX + left + r.left + r.width / 2, y: window.screenY + top + r.top + r.height / 2,
           l: window.screenX + left + r.left + 2, ok: r.top >= 0 && r.bottom <= window.innerHeight }; };
function __find(q) {
  if (q.css && !q.text) { const el = [...document.querySelectorAll(q.css)].find(__vis); return el || null; }
  const re = new RegExp(q.text, q.flags || 'i');
  const els = [...document.querySelectorAll(q.css || 'a,button,[role=button],[role=link],summary,label,h1,h2,h3,span,div')];
  const hits = els.filter((e) => __vis(e) && re.test(__norm(e.innerText).trim()));
  hits.sort((a, b) => a.innerText.length - b.innerText.length);   // tightest match first
  return hits[q.nth || 0] || null;
}
"""


def js(name, code):
    """Run JS in our tab `name`; code must `return` a JSON-able value inside an IIFE body."""
    src = "(function(){" + JS_LIB + code + "})()"
    wrapped = "JSON.stringify((function(){try{return " + src + "}catch(e){return {err:String(e)}}})())"
    out = chrome(f"return execute tab id {TABS[name]} of window id {WIN} javascript (item 1 of argv)", wrapped)
    try:
        return json.loads(out) if out not in ("", "missing value") else None
    except json.JSONDecodeError:
        return out


def locate(name, q, scroll=True):
    """Scroll element matching q into view, return its screen centre, href, target."""
    r = js(name, f"""const q = {json.dumps(q)}; const el = __find(q); if (!el) return null;
      {"el.scrollIntoView({block: 'center', behavior: 'smooth'});" if scroll else ""} return 1;""")
    if not r:
        return None
    pause(0.7)
    return js(name, f"""const el = __find({json.dumps(q)}); if (!el) return null; const r = el.getBoundingClientRect();
      const a = el.closest('a'); const s = __scr(r);
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return Object.assign(s, {{href: a ? a.href : null, blank: !!(a && a.target === '_blank'),
                                free: !!hit && (el === hit || el.contains(hit) || hit.contains(el))}});""")


def click(name, q, fallback_url=None, new_tab=None):
    """Real click on the element in tab `name`. new_tab: name for the tab it opens (target=_blank)."""
    switch(name)
    front()
    p = locate(name, q)
    before_tabs = chrome(f"return count tabs of window id {WIN}")
    before_url = url_of(name)
    if p and p.get("free") and p.get("ok"):
        click_at(p["x"], p["y"])
        pause(1.2)
        if new_tab:
            if chrome(f"return count tabs of window id {WIN}") != before_tabs:
                TABS[new_tab] = tab_id()
                wait_loaded(TABS[new_tab])
                log(f"click {q} -> new tab {new_tab}: {url_of(new_tab)}")
                return True
        elif url_of(name) != before_url or not (p.get("href") or fallback_url):
            wait_loaded(TABS[name])
            log(f"click {q} -> {url_of(name)}")
            return True
    url = (p or {}).get("href") or fallback_url
    if not url:
        log(f"!! could not click {q}")
        return False
    if p:
        move(p["x"], p["y"])
    log(f"click {q} -> (navigating) {url}")
    if new_tab:
        new_tab_url(new_tab, url)
    else:
        go(name, url)
    return True


def dismiss(name, *labels):
    """Cookie banners: click the first button that is there (best effort)."""
    switch(name)
    for lab in labels:
        p = locate(name, {"text": f"^{lab}$", "css": "button,a,[role=button]"}, scroll=False)
        if p and p.get("free"):
            click_at(p["x"], p["y"])
            pause(0.8)
            return


def scroll(name, dy, steps=1):
    for _ in range(steps):
        js(name, f"window.scrollBy({{top: {dy}, behavior: 'smooth'}}); return 1;")
        pause(0.9)


def scroll_bottom(name):
    js(name, "window.scrollTo({top: document.body.scrollHeight, behavior: 'smooth'}); return 1;")
    pause(1.5)


def safe_focus(name):
    """Give the page (not the address bar) keyboard focus: real click on a spot that is not a link/button/input."""
    p = js(name, r"""for (let y = 0.35; y < 0.95; y += 0.1) for (let x = 0.03; x < 0.97; x += 0.06) {
        const cx = innerWidth * x, cy = innerHeight * y; const e = document.elementFromPoint(cx, cy);
        if (e && !e.closest('a,button,input,select,textarea,label,[role=button],[role=link],[onclick],iframe,video,img,svg'))
          return __scr({left: cx, top: cy, width: 0, height: 0, bottom: cy}); }
      return null;""")
    if p:
        click_at(p["x"], p["y"])


def mark_and_copy(name, needle, scope=None, nth=0):
    """Mark `needle` in the page (native selection highlight), cmd+C. Falls back to the clipboard if the page blocks it."""
    switch(name)
    front()
    safe_focus(name)
    r = js(name, f"""const needle = {json.dumps(needle)}, scope = {json.dumps(scope)}, nth = {nth};
      const roots = scope ? [...document.querySelectorAll(scope)] : [document.body]; const hits = [];
      for (const root of roots) {{ const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
        while ((n = w.nextNode())) {{ const i = __norm(n.nodeValue).indexOf(__norm(needle));
          if (i >= 0 && n.parentElement && __vis(n.parentElement)) hits.push([n, i]); }} }}
      if (!hits.length) return null; const [n, i] = hits[Math.min(nth, hits.length - 1)];
      n.parentElement.scrollIntoView({{block: 'center', behavior: 'smooth'}});
      window.__rpSel = () => {{ const rg = document.createRange(); rg.setStart(n, i); rg.setEnd(n, i + needle.length);
        const s = getSelection(); s.removeAllRanges(); s.addRange(rg); return rg.getBoundingClientRect(); }};
      return 1;""")
    if r is None:
        log(f"!! '{needle}' not on the page, using it from memory")
        set_clipboard(needle)
        return needle
    pause(0.8)
    p = js(name, "const r = window.__rpSel(); return __scr(r);")
    if p:
        move(p["l"], p["y"], 0.35)            # cursor to the start of the text, then sweep over it
        move(p["x"] * 2 - p["l"], p["y"], 0.5)
    pause(0.6)
    set_clipboard("")
    keys("c", "cmd")
    pause(0.4)
    got = clipboard()
    if needle.replace(" ", " ") not in got.replace(" ", " "):
        log(f"!! copy of '{needle}' gave {got!r}; using the text from memory")
        set_clipboard(needle)
        got = needle
    log(f"marked + copied: {got!r}")
    return got


# ---------------------------------------------------------------- CRM (tab 1)
def crm_click(css):
    p = locate("crm", {"css": css}, scroll=False)
    if p:
        click_at(p["x"], p["y"])
    else:
        js("crm", f"document.querySelector({json.dumps(css)}).click(); return 1;")
    pause(0.8)


def crm_open_form(kind):
    """kind: 'unternehmen' | 'kontakte'"""
    switch("crm")
    front()
    crm_click(f'[data-testid="nav-{kind}"]')
    pause(0.6)
    crm_click('[data-action="new-company"]' if kind == "unternehmen" else '[data-action="new-contact"]')


def crm_focus(field):
    switch("crm")
    front()
    p = locate("crm", {"css": f"#f-{field}"}, scroll=False)
    if p:
        click_at(p["x"], p["y"])
    js("crm", f"const e = document.getElementById('f-{field}'); e.focus(); return 1;")
    keys("a", "cmd")


def crm_value(field):
    return js("crm", f"return document.getElementById('f-{field}').value;")


def paste_into(field):
    crm_focus(field)
    keys("v", "cmd")
    pause(0.6)
    v = crm_value(field)
    log(f"pasted into {field}: {v!r}")
    return v


def fix(field, value):
    """Clean up what came along with a paste (as the person did in the video): select all, type the clean value."""
    if crm_value(field) == value:
        return
    crm_focus(field)
    type_text(value)
    pause(0.5)
    if crm_value(field) != value:   # keyboard layout surprises: set it directly so the record is right
        js("crm", f"const e = document.getElementById('f-{field}'); e.value = {json.dumps(value)}; "
                  "e.dispatchEvent(new Event('input', {bubbles: true})); return 1;")
    log(f"fixed {field}: {value!r}")


def type_into(field, value):
    crm_focus(field)
    type_text(value)
    pause(0.4)
    fix(field, value)


def choose(field, option_text):
    """Select dropdown (Unternehmen): move to it, pick the option."""
    switch("crm")
    p = locate("crm", {"css": f"#f-{field}"}, scroll=False)
    if p:
        move(p["x"], p["y"])
    ok = js("crm", f"""const s = document.getElementById('f-{field}'); s.focus();
      const o = [...s.options].find((o) => o.text.trim() === {json.dumps(option_text)}); if (!o) return false;
      s.value = o.value; s.dispatchEvent(new Event('change', {{bubbles: true}})); return true;""")
    log(f"chose {field} = {option_text!r}" + ("" if ok else "  !! option not found"))
    pause(0.6)


def save():
    crm_click('[data-testid="btn-save"]')
    pause(1.0)
    return js("crm", "const e = document.querySelector('[data-testid=\"form-error\"]'); return e ? e.innerText : null;")


def split_name(full):
    """Name was pasted into Vorname: keep the first word there, move the rest to Nachname."""
    full = " ".join(full.split())
    first, _, last = full.partition(" ")
    fix("first", first)
    type_into("last", last)


# ---------------------------------------------------------------- Workflow.mp4: Marble Cognition
def flow_marble():
    log("=== Marble Cognition (Workflow.mp4)")
    switch("crm")
    pause(1.5)
    # research: Google, website, cookie banner, booking link, terms, governance, jobs, LinkedIn
    new_tab_search("site", "marble cognition")
    click("site", {"css": 'a[href*="marblecognition.com"]', "text": "Marble"}, "https://marblecognition.com/")
    dismiss("site", "Necessary only", "Nur notwendige")
    scroll("site", 500, 2)
    click("site", {"text": "^Get in touch"}, "https://cal.com/marble-cognition/marble", new_tab="cal")
    pause(1.5)
    switch("site")
    scroll_bottom("site")
    click("site", {"text": "^Terms$", "css": "a"}, "https://marblecognition.com/terms/")
    pause(1.0)
    click("site", {"text": "^Governance$", "css": "a"}, "https://marblecognition.com/governance/")
    scroll("site", 600, 2)
    click("site", {"text": "^Join us$"}, "https://youshouldapply.com", new_tab="jobs")
    pause(1.5)
    switch("site")
    scroll_bottom("site")
    click("site", {"text": "^linkedin$", "css": "a"}, "https://www.linkedin.com/company/marblecognition/", new_tab="li")
    scroll("li", 500, 2)
    go("li", "https://www.linkedin.com/company/marblecognition/people/")
    scroll("li", 400, 1)
    click("li", {"text": "^Felix Roesner"}, "https://www.linkedin.com/in/felix-roesner/")
    pause(1.5)
    go("li", "https://www.linkedin.com/in/felix-roesner/overlay/contact-info/")
    pause(2.0)
    go("li", "https://www.linkedin.com/company/marblecognition/people/")
    scroll("li", 400, 1)
    click("li", {"text": "^Christophe Schmit"}, "https://www.linkedin.com/in/christophe-schmit/")
    pause(1.5)
    go("li", "https://www.linkedin.com/in/christophe-schmit/overlay/contact-info/")
    pause(2.0)
    go("li", "https://www.linkedin.com/in/christophe-schmit/")
    switch("site")
    js("site", "window.scrollTo({top: 0, behavior: 'smooth'}); return 1;")
    pause(1.0)

    # company: name from the logo, domain from the address bar, Branche + Ort typed
    crm_open_form("unternehmen")
    mark_and_copy("site", "Marble Cognition", scope="header, nav, body")
    fix("name", " ".join(paste_into("name").split()) or "Marble Cognition")
    copy_address_bar("site")
    url = paste_into("domain")
    p = urllib.parse.urlsplit(url)
    fix("domain", f"{p.scheme or 'https'}://{p.netloc or 'marblecognition.com'}/")
    type_into("industry", "Tech")
    switch("li")                       # Christophe's profile: "Metropolregion München"
    pause(1.5)
    type_into("city", "München")
    log(f"save company -> {save() or 'ok'}")
    pause(1.5)

    # Felix Roesner: name from LinkedIn people page, e-mail from the imprint
    crm_open_form("kontakte")
    go("li", "https://www.linkedin.com/company/marblecognition/people/")
    name = mark_and_copy("li", "Felix Roesner")
    paste_into("first")
    split_name(name)
    switch("site")
    scroll_bottom("site")
    click("site", {"text": "^Imprint$", "css": "a"}, "https://marblecognition.com/imprint/")
    mark_and_copy("site", "hello@marblecognition.com")
    paste_into("email")
    choose("companyId", "Marble Cognition")
    type_into("title", "Co-founder")
    log(f"save Felix -> {save() or 'ok'}")
    pause(1.5)

    # Christophe Schmit: same e-mail first -> CRM says it exists -> personal address
    crm_open_form("kontakte")
    go("li", "https://www.linkedin.com/in/christophe-schmit/")
    name = mark_and_copy("li", "Christophe Schmit")
    paste_into("first")
    split_name(name)
    mark_and_copy("site", "hello@marblecognition.com")
    paste_into("email")
    choose("companyId", "Marble Cognition")
    type_into("title", "CTO")
    err = save()
    log(f"save Christophe -> {err or 'ok'}")
    if err:
        pause(2.0)                      # let the error be seen
        fix("email", "christophe.schmit@marblecognition.com")
        log(f"save Christophe again -> {save() or 'ok'}")
    pause(2.0)


# ---------------------------------------------------------------- sap.mp4: SAP SE
def flow_sap():
    log("=== SAP SE (sap.mp4)")
    switch("crm")
    crm_click('[data-testid="nav-kontakte"]')
    pause(1.0)
    # Wikipedia -> sap.com
    new_tab_search("sap", "SAP Wikipedia")
    click("sap", {"css": 'a[href*="de.wikipedia.org/wiki/SAP"]', "text": "SAP"}, "https://de.wikipedia.org/wiki/SAP")
    scroll("sap", 400, 2)
    js("sap", "window.scrollTo({top: 0, behavior: 'smooth'}); return 1;")
    pause(0.8)
    click("sap", {"text": "^www\\.sap\\.com", "css": "a"}, "https://www.sap.com/germany/index.html")
    dismiss("sap", "Alle ablehnen", "Reject All", "Alle annehmen")

    # company: name typed, domain from the address bar, Branche typed, Ort + employees from Wikipedia, phone from sap.com
    crm_open_form("unternehmen")
    type_into("name", "SAP")
    copy_address_bar("sap")
    url = paste_into("domain")
    fix("domain", url.split("?")[0] or "https://www.sap.com/germany/index.html")
    type_into("industry", "IT")
    go("sap", "https://de.wikipedia.org/wiki/SAP")
    mark_and_copy("sap", "Walldorf", scope=".infobox, table.wikitable")
    fix("city", paste_into("city").strip() or "Walldorf")
    mark_and_copy("sap", "111.397", scope=".infobox, table.wikitable")
    v = paste_into("employees")
    fix("employees", "".join(c for c in v if c.isdigit()) or "111397")   # 111.397 is a German thousands dot
    go("sap", "https://www.sap.com/index.html")
    scroll_bottom("sap")
    mark_and_copy("sap", "0800/5 34 34 24")
    paste_into("phone")
    log(f"save company -> {save() or 'ok'}")
    pause(1.5)

    # Christian Klein: leadership page -> profile -> LinkedIn / X -> Google -> Impressum for the e-mail
    crm_open_form("kontakte")
    js("sap", "window.scrollTo({top: 0, behavior: 'smooth'}); return 1;")
    click("sap", {"text": "^About$", "css": "a,button"}, None)
    click("sap", {"text": "^Company information$", "css": "a"}, "https://www.sap.com/about/company.html")
    scroll("sap", 600, 1)
    click("sap", {"text": "Executive Board", "css": "a"}, "https://www.sap.com/about/company/leadership.html")
    name = mark_and_copy("sap", "Christian Klein")
    paste_into("first")
    split_name(name)
    click("sap", {"text": "Learn more about Christian Klein", "css": "a"},
          "https://www.sap.com/about/company/leadership/christian-klein.html")
    scroll("sap", 500, 2)
    scroll_bottom("sap")
    click("sap", {"text": "^LinkedIn$", "css": "a"}, "https://www.linkedin.com/in/christian-klein/", new_tab="li")
    pause(1.5)
    go("li", "https://www.linkedin.com/in/christian-klein/overlay/contact-info/")
    pause(2.0)
    switch("sap")
    click("sap", {"text": "^X ", "css": "a"}, "https://x.com/ChrisKleinSAP", new_tab="x")
    pause(1.5)
    new_tab_search("google", "Christian Klein sap email telefonnummer")
    pause(1.0)
    click("google", {"css": 'a[href*="sap.com"][href*="mpressum"]', "text": "mpressum"},
          "https://www.sap.com/about/legal/impressum.html")
    mark_and_copy("google", "info@sap.com")
    paste_into("email")
    choose("companyId", "SAP")
    log(f"save Christian -> {save() or 'ok'}")
    pause(2.0)


# ---------------------------------------------------------------- setup
def setup(reset, native_fullscreen):
    global WIN
    try:
        osa('tell application "Google Chrome" to activate')
    except RuntimeError as e:
        sys.exit(f"Chrome not found: {e}")
    time.sleep(1.0)
    WIN = int(chrome("make new window\nreturn id of window 1"))
    TABS["crm"] = tab_id()
    go("crm", CRM_URL + ("?reset=1" if reset else "") + "#/startseite")
    try:
        js("crm", "return 1;")
    except RuntimeError as e:
        sys.exit("Chrome blocks JavaScript from AppleScript. Turn it on once: Chrome menu Darstellung > Entwickler > "
                 "'JavaScript von Apple Events zulassen' (View > Developer > Allow JavaScript from Apple Events).\n" + str(e))
    try:
        keys(ESC)
    except RuntimeError as e:
        sys.exit("No permission to send keystrokes. Allow this app under System Settings > Privacy & Security > "
                 "Accessibility, then run again.\n" + str(e))
    if native_fullscreen:
        front()
        keys("f", "cmd ctrl")
        time.sleep(1.5)
    else:   # fill the whole screen (Chrome keeps itself below the menu bar)
        b = osa('tell application "Finder" to get bounds of window of desktop')
        chrome(f"set bounds of window id {WIN} to {{{b}}}")
    front()
    pause(1.0)


def close_source_tabs():
    for name in [n for n in TABS if n != "crm"]:
        try:
            chrome(f"close tab id {TABS[name]} of window id {WIN}")
        except RuntimeError:
            pass
        del TABS[name]


def main():
    global SPEED
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flow", choices=["marble", "sap", "both"], default="both")
    ap.add_argument("--speed", type=float, default=1.0, help="pause factor, <1 is faster")
    ap.add_argument("--no-reset", action="store_true", help="keep the CRM data from earlier runs")
    ap.add_argument("--native-fullscreen", action="store_true", help="macOS full screen instead of filling the screen")
    a = ap.parse_args()
    SPEED = a.speed
    setup(not a.no_reset, a.native_fullscreen)
    if a.flow in ("marble", "both"):
        flow_marble()
    if a.flow == "both":
        close_source_tabs()
        pause(1.5)
    if a.flow in ("sap", "both"):
        flow_sap()
    switch("crm")
    st = js("crm", "const s = window.__crm.state(); return {companies: s.companies.slice(0, 3).map((c) => c.name), "
                   "contacts: s.contacts.slice(0, 4).map((c) => [c.first, c.last, c.email, c.title].join(' | '))};")
    log(f"CRM now: {json.dumps(st, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
