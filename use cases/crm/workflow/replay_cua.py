#!/usr/bin/env python3
"""Replay Workflow.mp4 (Marble Cognition) and sap.mp4 (SAP SE) with cua-driver, in ONE full-screen Chrome window.

Everything the viewer sees happens with the (agent) mouse and keyboard, like in the videos: tabs are opened with the "+" button
and switched by clicking them, links are clicked, pages are scrolled with the wheel, text is marked by dragging over it,
cmd+C / cmd+V, typing into the CRM. No page is opened in the background.

    python3 "use cases/crm/workflow/replay_cua.py"                # both: Marble, then SAP
    python3 "use cases/crm/workflow/replay_cua.py" --flow sap
    python3 "use cases/crm/workflow/replay_cua.py" --speed 0.6    # shorter pauses

Needs: cua-driver with Accessibility + Screen Recording (`cua-driver permissions status`), Google Chrome logged in to LinkedIn.
Do not touch mouse or keyboard while it runs; ctrl+C stops it.
"""
import argparse, json, os, re, shutil, subprocess, sys, time, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CRM_URL = "file://" + urllib.parse.quote(os.path.join(os.path.dirname(HERE), "fake-crm", "index.html")) + "?reset=1"
DRIVER = shutil.which("cua-driver") or "/Applications/Cua Spaces.app/Contents/Helpers/cua-driver"
SESSION = "crm-replay"
SPEED = 1.0
PID = None          # Chrome
WIN = None          # the browser window that shows the page (its title is the active tab's title)
TABS = {}           # our name -> tab title regex (tabs are clicked by their title)


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def pause(s):
    time.sleep(s * SPEED)


# ---------------------------------------------------------------- driver
def cua(tool, **args):
    args.setdefault("session", SESSION)
    r = subprocess.run([DRIVER, "call", tool, json.dumps(args)], capture_output=True, text=True)
    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"{tool}: {r.stdout[:300]} {r.stderr[:300]}")
    if isinstance(out, dict) and out.get("error") and tool != "run_script":
        raise RuntimeError(f"{tool}: {out.get('error')} {out.get('hint') or ''}")
    return out


def script(body, timeout_ms=30000):
    src = f"const app = await cua.getApp({{pid: {PID}, windowId: {WIN}}});\n" + body
    out = cua("run_script", script=src, timeout_ms=timeout_ms, max_calls=60)
    if not out.get("ok", True) or out.get("error"):
        raise RuntimeError("script: " + json.dumps(out.get("error"))[:400])
    return out.get("value")


def chrome_windows():
    return [w for w in cua("list_windows", app="Google Chrome").get("windows", []) if w.get("on_current_space") and w.get("is_on_screen")]


def rows(roles=("statictext", "heading", "link", "button", "textfield", "radiobutton", "popupbutton", "checkbox", "image"), n=1500):
    """Fresh accessibility rows of the page + browser chrome: [{role,label,value,frame:{x,y,w,h}}] (screen points)."""
    js = f"""await app.getState({{max_elements: {n}, include_screenshot: false}}); const out = [];
      for (const role of {json.dumps(list(roles))}) for (const r of await app.query({{role}}))
        out.push({{role: r.role, label: r.label || '', value: typeof r.value === 'string' ? r.value : '', frame: r.frame}});
      return out;"""
    for _ in range(3):
        try:
            return script(js) or []
        except RuntimeError as e:
            log(f"  (read retry: {str(e)[:120]})")
            time.sleep(0.5)
    return []


def text_of(r):
    return (r["label"] or r["value"] or "").strip()


CHROME_ROLES = ("AXRadioButton", "AXTextField", "AXPopUpButton", "AXButton", "AXMenuButton")


def _in_view(r):
    p = page_box()
    f = r.get("frame")
    return bool(f) and p["y"] + 10 <= f["y"] + f["h"] / 2 <= p["y"] + p["h"] - 30


def find(pattern, roles=None, tries=8, inside_page=False, pick=0):
    """Row whose text matches `pattern` (regex, case-insensitive), on-screen rows first. Retries while the page loads.
    inside_page: skip the browser's own tab strip / toolbar. Rows below or above the viewport come back too (frame None
    or outside the page box): scroll_into_view brings them in."""
    rx = re.compile(pattern, re.I)
    for i in range(tries):
        rs = rows(roles) if roles else rows()
        page = page_box()
        hits = [r for r in rs if rx.search(text_of(r))]
        if inside_page:
            hits = [r for r in hits if not (r.get("frame") and r["frame"]["y"] < page["y"] and r["role"] in CHROME_ROLES)]
        hits.sort(key=lambda r: 0 if _in_view(r) else 1 if r.get("frame") else 2)
        if hits:
            return hits[min(pick, len(hits) - 1)]
        time.sleep(0.8)
    return None


_PAGE = {}


def page_box():
    """Screen rectangle of the web content (below the toolbar)."""
    if not _PAGE:
        f = script("await app.getState({max_elements: 300, include_screenshot: false});"
                   "return (await app.query({role: 'webarea'})).map((x) => x.frame).filter(Boolean)[0];")
        _PAGE.update(x=f["x"], y=f["y"], w=f["w"], h=f["h"])
    return _PAGE


# ---------------------------------------------------------------- mouse + keyboard (all visible)
_SCALE = {}


def _window_at(x, y):
    w = next((w for w in chrome_windows() if w["window_id"] == WIN), None)
    if w and w["bounds"]["x"] <= x < w["bounds"]["x"] + w["bounds"]["width"] and w["bounds"]["y"] <= y < w["bounds"]["y"] + w["bounds"]["height"]:
        return w
    return None


def _local(x, y):
    w = _window_at(x, y)
    if not w:
        raise RuntimeError(f"no Chrome window at {x},{y}")
    st = cua("get_window_state", pid=PID, window_id=w["window_id"], include_accessibility_tree=False)
    s = st["screenshot_width"] / w["bounds"]["width"]
    return w["window_id"], round((x - w["bounds"]["x"]) * s), round((y - w["bounds"]["y"]) * s)


def click_xy(x, y, count=1):
    wid, lx, ly = _local(x, y)
    cua("click", pid=PID, window_id=wid, x=lx, y=ly, count=count, delivery_mode="foreground")
    time.sleep(0.3)


def click_row(r, fx=0.5, count=1):
    f = r["frame"]
    click_xy(f["x"] + f["w"] * fx, f["y"] + f["h"] / 2, count)


def click(pattern, roles=("link", "button", "radiobutton", "statictext", "heading", "image", "checkbox"), wait=2.0, required=True, **kw):
    r = find(pattern, roles, **kw)
    if not r:
        if required:
            raise RuntimeError(f"nothing to click for /{pattern}/")
        log(f"  (no /{pattern}/ - skipped)")
        return False
    r = scroll_into_view(r, pattern, roles, kw.get("pick", 0))
    log(f"click {text_of(r)[:50]!r}")
    click_row(r)
    pause(wait)
    return True


def drag_xy(x0, y0, x1, y1):
    wid, a, b = _local(x0, y0)
    _, c, d = _local(x1, y1)
    cua("drag", pid=PID, window_id=wid, from_x=a, from_y=b, to_x=c, to_y=d, duration_ms=700, steps=25,
        delivery_mode="foreground")


def wheel(direction="down", amount=5):
    p = page_box()
    wid, lx, ly = _local(p["x"] + p["w"] * 0.5, p["y"] + p["h"] * 0.55)
    cua("scroll", pid=PID, window_id=wid, x=lx, y=ly, direction=direction, amount=amount, delivery_mode="foreground")
    pause(0.7)


def scroll_into_view(r, pattern, roles, pick=0):
    """Wheel the page until the row is on screen (tab strip / toolbar rows are always on screen)."""
    p = page_box()
    for i in range(30):
        f = r.get("frame")
        if f and f["y"] < p["y"] and r["role"] in CHROME_ROLES:
            return r
        if _in_view(r):
            return r
        up = bool(f) and f["y"] + f["h"] / 2 < p["y"] + 10      # above the viewport (Chrome clips such frames to its top edge)
        wheel("up" if up else "down", 6 if f else 20)
        r = find(pattern, roles, tries=2, inside_page=True, pick=pick) or r
    raise RuntimeError(f"could not scroll /{pattern}/ into view")


def hotkey(*keys):
    cua("hotkey", pid=PID, window_id=WIN, keys=list(keys), delivery_mode="foreground")
    time.sleep(0.35)


def press(key):
    cua("press_key", pid=PID, window_id=WIN, key=key, delivery_mode="foreground")
    time.sleep(0.3)


def type_keys(text):
    cua("type_text", pid=PID, window_id=WIN, text=text, delay_ms=45, delivery_mode="foreground")
    time.sleep(0.3)


def clipboard():
    return subprocess.run(["pbpaste"], capture_output=True, text=True).stdout


# ---------------------------------------------------------------- browser
def tab_row(name):
    rx = TABS[name]
    rs = [r for r in rows(("radiobutton",), 400) if re.search(rx, text_of(r), re.I)]
    return rs[0] if rs else None


def switch(name):
    r = tab_row(name)
    if not r:
        raise RuntimeError(f"tab {name} (/{TABS[name]}/) not in the tab strip")
    log(f"tab -> {name}")
    click_row(r)
    pause(1.0)


def new_tab_search(name, query, title_rx):
    """'+' in the tab strip, type into the address bar, Enter."""
    tabs = [r for r in rows(("radiobutton",), 400) if r.get("frame") and r["frame"]["y"] < page_box()["y"]]
    last = max(tabs, key=lambda r: r["frame"]["x"])["frame"]
    log(f"new tab: {query!r}")
    click_xy(last["x"] + last["w"] + 10, last["y"] + last["h"] / 2)   # the "+" right of the last tab
    pause(0.6)
    type_keys(query)
    pause(0.4)
    press("return")
    TABS[name] = title_rx
    pause(2.5)


def adopt_tab(name, title_rx):
    """A click opened a new tab (target=_blank): remember it by title."""
    TABS[name] = title_rx
    pause(2.0)


def nav_button(label_rx):
    bs = [r for r in rows(("button",), 600) if r.get("frame") and r["frame"]["y"] < page_box()["y"] and re.search(label_rx, text_of(r))]
    return bs[0] if bs else None


def back(until=None, tries=3):
    """Click the toolbar's back arrow (until the address matches `until`)."""
    for _ in range(tries):
        if until and re.search(until, current_url()):
            return
        log("back")
        click_row(nav_button(r"^(Zurück|Back)$"))
        pause(2.0)
        if not until:
            return


def forward():
    log("forward")
    click_row(nav_button(r"^(Vorwärts|Forward)$"))
    pause(2.5)


def address():
    r = find(r"^Adress- und Suchleiste$|^Address and search bar$", ("textfield",))
    return r


def copy_address():
    r = address()
    log("mark + copy the address bar")
    click_row(r, 0.4)
    pause(0.8)
    hotkey("cmd", "c")
    pause(0.3)
    press("escape")
    return clipboard()


def current_url():
    r = address()
    return (r or {}).get("value", "")


def mark_copy(needle, roles=("statictext", "link", "heading"), pick=0):
    """Mark exactly `needle` (drag over it), hold the highlight, cmd+C. Returns the clipboard."""
    pat = re.escape(needle).replace(r"\ ", r"[\s ]+")
    r = find(pat, roles, inside_page=True, pick=pick)
    if not r:
        raise RuntimeError(f"text not on page: {needle!r}")
    r = scroll_into_view(r, pat, roles, pick)
    t = text_of(r)
    f = r["frame"]
    y = f["y"] + min(f["h"], 22) / 2 if f["h"] > 30 else f["y"] + f["h"] / 2      # first line of a wrapped paragraph
    i = re.search(pat, t).start()
    if i == 0 and len(needle) >= len(t.strip()) - 1:
        # the whole text: start the drag just outside its end and sweep left, so a drag on link text selects
        # instead of dragging the link away
        tries = [(f["x"] - 1, f["x"] + f["w"]), (f["x"] + f["w"] + 5, f["x"] - 2), (f["x"] - 6, f["x"] + f["w"] + 2)]
    else:
        n = max(len(t), 1)
        a, b = i / n, (i + len(needle)) / n
        half = 0.5 / n                                   # half a character: proportional fonts are not exact
        if i + len(needle) >= len(t.rstrip()):           # at the end: sweep in from the right (links in the text stay put)
            tries = [(f["x"] + f["w"] + 5, f["x"] + f["w"] * (a - half))]
        else:
            tries = [(f["x"] + f["w"] * (a - half), f["x"] + f["w"] * (b + half))]
        tries.append((f["x"] + f["w"] * (a - half), f["x"] + f["w"] * (b + 2 * half)))
    subprocess.run(["pbcopy"], input="", text=True)
    for x0, x1 in tries:
        log(f"mark {needle!r}")
        drag_xy(x0, y, x1, y)
        pause(1.0)   # the highlight is the "mark" the viewer sees
        hotkey("cmd", "c")
        pause(0.3)
        got = clipboard()
        if norm(needle) in norm(got):
            log(f"  copied {got!r}")
            return got
    log(f"  !! the page did not let us copy {needle!r}; using it from the video")
    subprocess.run(["pbcopy"], input=needle, text=True)
    return needle


def norm(s):
    return " ".join(s.replace("\u00a0", " ").split()).lower()


def dismiss_cookies(*labels):
    for lab in labels:
        if click(f"^{re.escape(lab)}$", ("button", "link"), tries=2, required=False, wait=1.0):
            return


# ---------------------------------------------------------------- CRM (tab 1)
def crm_nav(label):
    switch("crm")
    click(f"^{label}$", ("link",), wait=1.0)


def crm_new(kind):
    crm_nav("Unternehmen" if kind == "company" else "Kontakte")
    click(r"^Unternehmen erstellen$" if kind == "company" else r"^Kontakt erstellen$", ("button",), wait=1.0)


def field(label):
    for r in rows(("textfield", "popupbutton", "combobox"), 600):
        if re.fullmatch(re.escape(label) + r"( \*)?", r["label"].strip()):
            return r
    raise RuntimeError(f"no CRM field {label!r}")


def crm_click_field(label):
    click_row(field(label), 0.3)
    pause(0.3)


def paste_into(label):
    switch("crm")
    crm_click_field(label)
    hotkey("cmd", "a")
    hotkey("cmd", "v")
    pause(0.6)
    v = field(label).get("value", "")
    log(f"  pasted into {label}: {v!r}")
    return v


def type_into(label, text, switch_first=True):
    if switch_first:
        switch("crm")
    crm_click_field(label)
    hotkey("cmd", "a")
    type_keys(text)
    pause(0.4)
    v = field(label).get("value", "")
    if v != text:
        log(f"  !! {label} shows {v!r}, expected {text!r}")
    return v


def fix(label, text):
    """Clean up what a paste brought along: select the field, type the clean value."""
    if field(label).get("value", "") != text:
        log(f"  fix {label} -> {text!r}")
        type_into(label, text, switch_first=False)


def choose(label, option):
    """Native select: click it so the list opens, then pick the entry (by accessibility; typing could submit the form)."""
    crm_click_field(label)
    pause(0.9)
    script(f"await app.getState({{max_elements: 600, include_screenshot: false}});"
           f"await app.setValue({{role: 'popupbutton', name: {json.dumps(label)}}}, {json.dumps(option)}); return 1;")
    pause(0.5)
    v = field(label).get("value")
    log(f"  {label}: {v!r}")
    if v != option:
        log(f"  !! {label} is {v!r}, expected {option!r}")


def save():
    btns = [r for r in rows(("button",), 600) if text_of(r) in ("Erstellen", "Speichern")]
    click_row(btns[-1])
    pause(1.2)
    err = [r for r in rows(("statictext",), 600) if "existiert bereits" in text_of(r)]
    return text_of(err[0]) if err else None


# ---------------------------------------------------------------- Workflow.mp4: Marble Cognition
def flow_marble():
    log("=== Marble Cognition (Workflow.mp4)")
    pause(1.0)
    new_tab_search("site", "marble cognition", r"marble cognition|google")
    click(r"marblecognition\.com|^Marble Cognition$", ("link", "heading"), inside_page=True, wait=3.0)
    TABS["site"] = r"^Marble Cognition$"
    dismiss_cookies("Necessary only", "Nur notwendige")
    wheel("down", 5); wheel("down", 5)
    click(r"^Get in touch", ("link", "button"), wait=3.0)
    TABS["cal"] = r"cal\.com|Intro"
    switch("site")
    click(r"^Terms$", ("link",), inside_page=True, wait=2.5)
    TABS["site"] = r"^(Governance|Terms|Imprint)"
    click(r"^Governance$", ("link",), inside_page=True, wait=2.5)
    wheel("down", 6); wheel("down", 6)
    click(r"^Join us$", ("link", "button"), wait=3.0)
    TABS["jobs"] = r"youshouldapply|^Marble Cognition$"
    switch("site")
    click(r"^linkedin$", ("link",), inside_page=True, wait=4.0)
    TABS["li"] = r"linkedin"
    wheel("down", 5)
    click(r"^Personen$|^People$", ("link", "radiobutton", "statictext"), inside_page=True, wait=3.0)
    wheel("down", 4)
    click(r"^Felix Roesner", ("link", "statictext", "heading"), inside_page=True, wait=4.0)
    click(r"^Kontaktinfo", ("link",), inside_page=True, wait=2.5)
    press("escape"); pause(1.0)
    back(until=r"/people")
    click(r"^Christophe Schmit", ("link", "statictext", "heading"), inside_page=True, wait=4.0)
    click(r"^Kontaktinfo", ("link",), inside_page=True, wait=2.5)
    press("escape"); pause(1.0)

    # company: legal name from the imprint, domain from the address bar, Branche + Ort typed
    crm_new("company")
    switch("site")
    click(r"^Imprint$", ("link",), inside_page=True, wait=2.5)
    mark_copy("Marble Cognition GmbH")
    v = paste_into("Name des Unternehmens")
    fix("Name des Unternehmens", re.sub(r"\s*GmbH.*$", "", " ".join(v.split())) or "Marble Cognition")
    switch("site")
    copy_address()
    v = paste_into("Domainname")
    p = urllib.parse.urlsplit(v if "://" in v else "https://" + v)
    fix("Domainname", f"https://{p.netloc or 'marblecognition.com'}/")
    type_into("Branche", "Tech", switch_first=False)
    switch("li")                                   # Christophe's profile says "Metropolregion München"
    pause(1.5)
    type_into("Ort", "München")
    log(f"save company -> {save() or 'ok'}")

    # Felix Roesner: name from the LinkedIn people page, e-mail from the imprint
    crm_new("contact")
    switch("li")
    back(until=r"/people")
    add_person("Felix Roesner", "Co-founder")

    # Christophe Schmit: the shared e-mail first -> CRM says it exists -> his own address
    crm_new("contact")
    add_person("Christophe Schmit", "CTO", own_email="christophe.schmit@marblecognition.com")
    pause(2.0)


def add_person(name, title, own_email=None):
    switch("li")
    copied = mark_copy(name)
    paste_into("Vorname")
    first, _, last = name.partition(" ")
    fix("Vorname", first)
    type_into("Nachname", last, switch_first=False)
    switch("site")                                  # imprint
    mark_copy("hello@marblecognition.com")
    paste_into("E-Mail")
    choose("Unternehmen", "Marble Cognition")
    type_into("Jobbezeichnung", title, switch_first=False)
    err = save()
    log(f"save {name} -> {err or 'ok'}")
    if err and own_email:
        pause(2.5)                                  # the viewer reads "existiert bereits"
        type_into("E-Mail", own_email, switch_first=False)
        log(f"save {name} again -> {save() or 'ok'}")
    pause(1.5)


# ---------------------------------------------------------------- sap.mp4: SAP SE
def flow_sap():
    log("=== SAP SE (sap.mp4)")
    crm_nav("Kontakte")
    new_tab_search("sap", "SAP Wikipedia", r"SAP|google")
    click(r"de\.wikipedia\.org", ("link", "statictext"), inside_page=True, wait=3.0)
    TABS["sap"] = r"SAP"
    wheel("down", 4); wheel("up", 4)
    click(r"^www\.sap\.com", ("link",), inside_page=True, wait=4.0)
    dismiss_cookies("Alle ablehnen", "Reject All")

    # company
    crm_new("company")
    type_into("Name des Unternehmens", "SAP", switch_first=False)
    switch("sap")
    copy_address()
    v = paste_into("Domainname")
    fix("Domainname", v.split("?")[0])
    type_into("Branche", "IT", switch_first=False)
    switch("sap")
    back(until=r"wikipedia")
    mark_copy("Walldorf", pick=0)
    fix("Ort", paste_into("Ort").strip() or "Walldorf")
    switch("sap")
    mark_copy("111.397")
    v = paste_into("Anzahl der Mitarbeiter")
    fix("Anzahl der Mitarbeiter", "".join(c for c in v if c.isdigit()) or "111397")
    switch("sap")
    forward()                                        # to sap.com again
    wheel("down", 50); wheel("down", 50)
    mark_copy("0800/5 34 34 24")
    paste_into("Telefonnummer")
    log(f"save company -> {save() or 'ok'}")

    # Christian Klein
    crm_new("contact")
    switch("sap")
    wheel("up", 50); wheel("up", 50)
    click(r"^(About|Über SAP|Über uns)$", ("link", "button"), wait=1.2)
    click(r"^(Company information|Unternehmensinformationen)$", ("link",), wait=3.0)
    wheel("down", 6)
    click(r"Executive Board|Vorstand", ("link",), inside_page=True, wait=3.0)
    name = mark_copy("Christian Klein")
    paste_into("Vorname")
    first, _, last = " ".join(name.split()).partition(" ")
    fix("Vorname", first)
    type_into("Nachname", last or "Klein")
    switch("sap")
    click(r"Learn more about Christian Klein|Mehr über Christian Klein", ("link",), inside_page=True, wait=3.0)
    wheel("down", 8); wheel("down", 8)
    click(r"^LinkedIn$", ("link",), inside_page=True, wait=4.0)
    TABS["li"] = r"linkedin"
    click(r"^Kontaktinfo", ("link",), inside_page=True, wait=2.5, required=False)
    press("escape")
    switch("sap")
    click(r"^X\b|Twitter", ("link",), inside_page=True, wait=3.0, required=False)
    TABS["x"] = r"\(@|/ X$| on X"
    new_tab_search("google", "Christian Klein sap email telefonnummer", r"Christian Klein sap")
    click(r"Impressum", ("link", "heading"), inside_page=True, wait=3.0)
    TABS["google"] = r"Impressum"
    mark_copy("info@sap.com")
    paste_into("E-Mail")
    choose("Unternehmen", "SAP")
    log(f"save Christian -> {save() or 'ok'}")
    pause(2.0)


# ---------------------------------------------------------------- setup: one Chrome window, full screen, CRM in tab 1
def setup():
    global PID, WIN
    st = subprocess.run([DRIVER, "status"], capture_output=True, text=True)
    if "is running" not in st.stdout:
        subprocess.Popen([DRIVER, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
    before = {w["window_id"] for w in cua("list_windows", app="Google Chrome").get("windows", [])}
    subprocess.run(["osascript", "-e", 'on run argv\ntell application "Google Chrome"\nactivate\nmake new window\n'
                    'set URL of active tab of front window to (item 1 of argv)\nend tell\nend run', CRM_URL], check=True)
    PID = cua("list_windows", app="Google Chrome")["windows"][0]["pid"]
    for _ in range(30):
        time.sleep(0.5)
        ws = [w for w in chrome_windows() if w["title"] == "Ship IT CRM"]
        new = [w for w in ws if w["window_id"] not in before] or ws
        if new:
            WIN = max(new, key=lambda w: w["bounds"]["width"] * w["bounds"]["height"])["window_id"]
            break
    if not WIN:
        sys.exit("the CRM window did not appear")
    # full screen = the window covers the whole screen below the menu bar (macOS "native" full screen would put the tab strip
    # into separate windows the driver cannot click, so we leave it if Chrome is in it)
    if any(x["bounds"]["height"] < 60 for x in chrome_windows()):
        hotkey("ctrl", "cmd", "f")
        time.sleep(3)
    vis = json.loads(subprocess.run(["osascript", "-l", "JavaScript", "-e",
        'ObjC.import("AppKit"); const f = $.NSScreen.mainScreen.visibleFrame, F = $.NSScreen.mainScreen.frame;'
        'JSON.stringify([f.origin.x, F.size.height - f.origin.y - f.size.height, f.size.width, f.size.height])'],
        capture_output=True, text=True).stdout)
    cua("set_window_frame", pid=PID, window_id=WIN, x=vis[0], y=vis[1], width=vis[2], height=vis[3])
    time.sleep(1)
    TABS["crm"] = r"Ship IT CRM"
    find(r"^Guten Tag", ("statictext",))
    log(f"Chrome pid {PID}, window {WIN}, full screen")
    pause(1.0)


def main():
    global SPEED
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flow", choices=["marble", "sap", "both"], default="both")
    ap.add_argument("--speed", type=float, default=1.0, help="pause factor, <1 is faster")
    a = ap.parse_args()
    SPEED = a.speed
    setup()
    if a.flow in ("marble", "both"):
        flow_marble()
    if a.flow in ("sap", "both"):
        flow_sap()
    switch("crm")
    log("done")


if __name__ == "__main__":
    main()
