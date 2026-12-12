# ruff: noqa: E501
"""Recruiting workspace of the HR demo (T0030): fictional applicants, no real brand.

    uv run python -m demo.hr.site            # http://127.0.0.1:8793
    curl -X POST http://127.0.0.1:8793/__reset

/messages (LinkedIn-style chat), /mail (+ CV), /chat (team), /calendar, /applicants, /roles, /people.
/apply is the public careers page: anyone can apply there, and it lands in Lea's mail.
A model plays the applicants: they answer what Lea sends after a few seconds (DEMO_HR_REPLIES=off
turns that off). Each answer starts a new `turn` of the case.
The applicant sheet is a real Excel file, demo/applicants.xlsx, kept in step both ways
(demo/hr/sheet.py, DEMO_HR_SHEET=off turns it off). Everything else is in memory only. GET /api/state -> {"log": [{"case", "action", "text", "turn"}], "tracker"}.
GET /api/cases -> {"run", "cases"}: what is in the inboxes now; `run` changes with every reset.
Every link and button has a stable data-testid; after an action the page shows
[data-testid="done-<action>-<case id>"], so the brain can verify it.
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import threading
import time
import uuid
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = int(os.environ.get("DEMO_HR_PORT", "8793"))
DATA = Path(__file__).parent
INFO = json.loads((DATA / "company.json").read_text())
# `steps` is the held-out answer of the forecast eval: never on a page
START = [
    {k: v for k, v in json.loads(line).items() if k != "steps"}
    for line in (DATA / "open_cases.jsonl").read_text().splitlines() if line
]
REPLIES = os.environ.get("DEMO_HR_REPLIES", "on") != "off"
REPLY_DELAY = 4.0  # seconds at least: the brain first sees its own message delivered
MAX_TURNS = 5  # answers per applicant
MAX_CASES = 200
LIMITS = {"applicant": 60, "current_company": 60, "message": 1000, "cv": 4000}
CHANNEL = {"messages": "linkedin_chat", "mail": "email", "chat": "team_chat"}
NAV = [("messages", "LinkedIn messages"), ("mail", "Mail"), ("chat", "Team chat"), ("calendar", "Calendar"),
       ("applicants", "Applicants"), ("roles", "Roles"), ("people", "People")]
ACTIONS = {"reply_linkedin", "reply_email", "ask_hiring_manager", "send_connection", "create_invite",
           "set_reminder", "add_to_tracker", "update_tracker"}
MAX_CONNECT = 300  # characters in the message of a connection request
NEEDS_TEXT = {"reply_linkedin", "reply_email", "ask_hiring_manager", "create_invite"}

esc = html.escape
_lock = threading.Lock()
_log: list[dict] = []
_tracker: dict[str, str] = {}
NOT_CONTACTED = "Not contacted"  # people Lea added in Excel, see lead()
_contact: dict[str, str] = {}  # case id -> when Lea last wrote, for the Excel sheet
_next: dict[str, str] = {}  # people from Excel: what comes next, for the Notes column (T0033)
FOLLOW_UP_DAYS = 5  # as in brain/forecast.py, which the site does not import
# Excel is written only after an OK: for everything (auto), or for these applicants (ok)
# hold: until then (time.time()) Marble works in the sheet itself, so the sync keeps its hands off
_excel: dict = {"auto": False, "ok": set(), "pending": [], "hold": 0.0}
CONTACT = ("send_connection", "reply_linkedin", "reply_email")
_sheet = {"note": ""}  # what the Applicants page says about the Excel file
_last = {"case": START[0]["id"]}
_run = {"id": ""}
_typing: dict[str, str] = {}  # case id -> token of the answer being written; the latest one counts
BY_ID: dict[str, dict] = {}


def ask_applicant(case: dict, sent: list[str]) -> str:
    from demo.hr.applicant import answer  # the site starts without a model

    return answer(case, sent)


answer_fn: Callable[[dict, list[str]], str] = ask_applicant


def cases() -> list[dict]:
    """Every applicant, the latest message first."""
    with _lock:
        how: dict[str, str] = {}
        for e in _log:
            if e["action"] in CONTACT:
                how.setdefault(e["case"], e["action"])
        return sorted(({**c, "new": is_new(c["id"]), "status": _tracker.get(c["id"]) or "", "contacted": how.get(c["id"], "") if "notes" in c else ""} for c in BY_ID.values()), key=lambda c: -c["at"])


def is_new(case_id: str) -> bool:
    """Added in Excel, and nobody has written to them yet."""
    return _tracker.get(case_id) == NOT_CONTACTED and case_id not in _contact


def forget(case_id: str) -> None:
    """Lea took a new person off the Excel list again."""
    with _lock:
        if is_new(case_id):
            del BY_ID[case_id], _tracker[case_id]
            if _last["case"] == case_id:
                _last["case"] = START[0]["id"]


def allow_excel(d: dict) -> bool:
    """Lea's OK to write to her Excel file: {"auto": bool} or {"cases": [ids]}.
    {"hold": seconds}: no sync for so long, 0 = go on."""
    with _lock:
        if isinstance(d.get("auto"), bool):
            _excel["auto"] = d["auto"]
        elif isinstance(d.get("cases"), list):
            _excel["ok"] |= {str(i) for i in d["cases"]} & set(BY_ID)
        elif isinstance(d.get("hold"), int):
            _excel["hold"] = time.time() + min(max(d["hold"], 0), 300)
        else:
            return False
    return True


def lead(case_id: str, d: dict, status: str) -> None:
    """Someone Lea typed into the Excel sheet. Until she writes to them, Excel may change them."""
    new = {k: str(d.get(k) or "").strip()[:n] for k, n in (("applicant", 60), ("current_company", 60), ("notes", 300))}
    with _lock:
        if case_id in BY_ID:
            if is_new(case_id):
                BY_ID[case_id].update(new, role=d["role"], channel=d["channel"])
        elif len(BY_ID) < MAX_CASES:
            BY_ID[case_id] = {"id": case_id, **new, "role": d["role"], "channel": d["channel"], "message": "", "cv": "",
                              "thread": [], "turn": 0, "unread": False, "at": time.time()}
            _tracker[case_id] = status


def reset() -> None:
    with _lock:
        _log.clear()
        _tracker.clear()
        _contact.clear()
        _next.clear()
        _excel.update(auto=False, ok=set(), pending=[], hold=0.0)
        _typing.clear()
        BY_ID.clear()
        BY_ID.update({c["id"]: {**c, "thread": list(c["thread"]), "turn": 0, "unread": False,
                                "at": -n} for n, c in enumerate(START)})
        _run["id"] = uuid.uuid4().hex[:8]
        # people Lea already talks to are in the sheet; new applications and tips are not
        _tracker.update({c["id"]: "Contacted" for c in START
                         if c["channel"] == "linkedin_chat" or c["thread"]})
        _last["case"] = START[0]["id"]


def act(case_id: str, action: str, text: str) -> bool:
    text = text.strip()
    if case_id not in BY_ID or action not in ACTIONS or (action in NEEDS_TEXT and not text) or (action == "send_connection" and len(text) > MAX_CONNECT):
        return False
    with _lock:
        case = BY_ID[case_id]
        _log.append({"case": case_id, "action": action, "text": text, "turn": case["turn"]})
        if action in ("reply_linkedin", "reply_email"):
            case["waiting_days"] = 0  # the waiting starts again today
        if action in CONTACT:
            _contact[case_id] = time.strftime("%a %d %b, %H:%M")
            if "notes" in case:
                day = time.localtime(time.time() + FOLLOW_UP_DAYS * 86400)
                _next[case_id] = time.strftime("Follow up on %a %d %b if no reply", day)
            if _tracker.get(case_id) == NOT_CONTACTED:
                _tracker[case_id] = "Contacted"
        if action in ("add_to_tracker", "update_tracker"):
            _tracker[case_id] = text or "New"
        answers = REPLIES and action in ("reply_linkedin", "reply_email") and case["turn"] < MAX_TURNS
        if answers:
            token = _typing[case_id] = uuid.uuid4().hex
    if answers:
        threading.Thread(target=_answer, args=(case_id, token), daemon=True).start()
    return True


def _answer(case_id: str, token: str) -> None:
    """The applicant writes back. Dropped if Lea wrote again meanwhile, or after a reset."""
    start = time.monotonic()
    with _lock:
        if _typing.get(case_id) != token:
            return
        case = dict(BY_ID[case_id])
    text = ""
    try:
        text = answer_fn(case, [e["text"] for e in done(case_id, "reply_linkedin", "reply_email")])
    except Exception as err:
        print(f"no answer from {case_id}: {err!r}")
    time.sleep(max(0.0, REPLY_DELAY - (time.monotonic() - start)))
    receive(case_id, text, token)


def receive(case_id: str, text: str, token: str) -> None:
    """A new message from the applicant: what was said so far becomes the thread."""
    with _lock:
        if _typing.get(case_id) != token:
            return
        del _typing[case_id]
        if not text:
            return
        c = BY_ID[case_id]
        _next.pop(case_id, None)  # they answered
        sent = [f"Lea: {e['text']}" for e in _log if e["case"] == case_id and e["turn"] == c["turn"]
                and e["action"] in ("reply_linkedin", "reply_email")]
        said = [f"{c['applicant'].split()[0]}: {c['message']}"] if c["message"] else []
        if "notes" in c and _tracker.get(case_id) == "Contacted":  # from Excel: Lea sees it there too
            _tracker[case_id] = "Replied"
        c.update(thread=[*c["thread"], *said, *sent], message=text, waiting_days=0, turn=c["turn"] + 1, unread=True, at=time.time())


def apply(d: dict) -> str:
    """A new application from the careers page. Returns the case id, or "" if it is not valid."""
    new = {k: str(d.get(k) or "").strip()[:n] for k, n in LIMITS.items()}
    if not new["applicant"] or not new["message"] or d.get("role") not in INFO["roles"]:
        return ""
    with _lock:
        if len(BY_ID) >= MAX_CASES:
            return ""
        case_id = f"N{len(BY_ID) - len(START) + 1:02}"
        BY_ID[case_id] = {"id": case_id, **new, "role": d["role"], "channel": "email", "thread": [],
                          "turn": 0, "unread": True, "at": time.time()}
    return case_id


def sheet_rows() -> tuple[str, dict[str, dict]]:
    """For the Excel sheet: the run, and every applicant (`status` None = not in the sheet yet)."""
    with _lock:
        return _run["id"], {
            i: {"name": c["applicant"], "role": role_of(c), "channel": c["channel"],
                "company": c["current_company"], "status": _tracker.get(i), "contact": _contact.get(i, ""),
                "next": _next.get(i, "")}
            for i, c in BY_ID.items()}


def set_status(run: str, case_id: str, old: str | None, new: str) -> None:
    """Lea changed the status in Excel. Dropped if the site moved on meanwhile."""
    with _lock:
        if _run["id"] == run and _tracker.get(case_id) == old:
            _tracker[case_id] = new


def done(case_id: str, *actions: str) -> list[dict]:
    """What Lea did since the applicant's latest message."""
    with _lock:
        turn = BY_ID[case_id]["turn"]
        return [e for e in _log if e["case"] == case_id and e["turn"] == turn and e["action"] in actions]


reset()

# ---------- rendering ----------

CSS = """
:root{--ink:#1c2333;--muted:#667085;--line:#e4e7ee;--bg:#f4f5f9;--brand:#3b4cca;--soft:#eef0fe}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 -apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg);display:grid;grid-template-columns:196px 1fr;min-height:100vh}
a{color:inherit;text-decoration:none}aside{background:#fff;border-right:1px solid var(--line);padding:20px 12px;position:sticky;top:0;height:100vh}
.brand{font-weight:800;padding:0 12px 4px}.who{color:var(--muted);font-size:13px;padding:0 12px 16px}
aside a.nav{display:block;padding:9px 12px;border-radius:9px;color:var(--muted);font-weight:600}aside a.on,aside a.nav:hover{background:var(--soft);color:var(--brand)}
main{padding:28px;max-width:820px;width:100%}h1{font-size:23px;margin:0 0 16px}h2{font-size:17px;margin:0 0 8px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:14px}a.card{display:block;padding:14px 18px;margin-bottom:9px}a.card:hover{border-color:var(--brand)}
.muted{color:var(--muted)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.grow{flex:1;min-width:0}.prev{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.b{border-radius:12px;padding:10px 13px;margin:8px 0;max-width:86%;background:#f1f3f7;white-space:pre-wrap;width:fit-content}.me{background:var(--soft);margin-left:auto}
textarea,input,select{font:inherit;padding:10px 12px;border:1px solid #cfd5e3;border-radius:10px;width:100%;background:#fff}textarea{min-height:104px}select{width:auto}
button{font:inherit;font-weight:700;border:0;border-radius:10px;padding:10px 18px;background:var(--brand);color:#fff;cursor:pointer}button:disabled{opacity:.4;cursor:default}
.ok{color:#176b3a;background:#e7f6ec;border-radius:9px;padding:7px 12px;font-weight:600;margin:8px 0}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px;border-bottom:1px solid var(--line)}
.tag{font-size:12px;font-weight:700;background:var(--soft);color:var(--brand);border-radius:99px;padding:3px 10px}
.wait{font-size:12px;font-weight:700;background:#fff3dc;color:#8a5a00;border-radius:99px;padding:3px 10px}
.dot{width:9px;height:9px;border-radius:99px;background:var(--brand);display:inline-block}.n{float:right;background:var(--brand);color:#fff;border-radius:99px;padding:0 8px;font-size:12px;line-height:20px}
.pre{white-space:pre-wrap}body.public{display:block}body.public main{margin:0 auto;max-width:640px}label{display:block;font-weight:600;margin:14px 0 5px}label span{font-weight:400}
"""
JS = """
for(const f of document.querySelectorAll('form[data-action]')){
  const b=f.querySelector('button'),t=f.querySelector('[data-required]');
  const upd=()=>{b.disabled=!!t&&!t.value.trim()};if(t){t.addEventListener('input',upd);upd()}
  f.addEventListener('submit',async e=>{e.preventDefault();b.disabled=true;
    const d=new FormData(f);await fetch('/api/act',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({case:d.get('case'),action:f.dataset.action,text:d.get('text')||''})});
    setTimeout(()=>location.reload(),150)})}
// new mail and answers appear by themselves; forms are never touched, so nothing typed is lost
if(document.querySelector('[data-live]'))setInterval(async()=>{try{
  const r=await fetch(location.href,{headers:{'X-Poll':'1'}});if(!r.ok)return;
  const d=new DOMParser().parseFromString(await r.text(),'text/html');
  for(const el of document.querySelectorAll('[data-live]')){
    const n=d.querySelector('[data-live="'+el.dataset.live+'"]');if(n&&n.innerHTML!==el.innerHTML)el.innerHTML=n.innerHTML}
}catch(e){}},1500);
"""


def badge(section: str) -> str:
    n = sum(c["unread"] for c in cases() if c["channel"] == CHANNEL.get(section))
    return f'<span class="n">{n}</span>' if n else ""


def page(section: str, title: str, body: str) -> str:
    nav = "".join(
        f'<a class="nav{" on" if k == section else ""}" data-testid="nav-{k}" href="/{k}">{label}{badge(k)}</a>' for k, label in NAV
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)} · recruit.demo</title><style>{CSS}</style></head>
<body><aside><div class="brand">recruit.demo</div><div class="who">{esc(INFO["recruiter"])}, Recruiting</div><nav data-live="nav">{nav}</nav></aside><main>{body}</main><script>{JS}</script></body></html>"""


def form(action: str, case_id: str, button: str, testid: str, inner: str) -> str:
    return (f'<form data-action="{action}"><input type="hidden" name="case" value="{case_id}">{inner}'
            f'<div class="row" style="margin-top:10px"><button data-testid="{testid}">{button}</button></div></form>')


def ticks(case_id: str, **labels: str) -> str:
    return "".join(f'<div class="ok" data-testid="done-{a}-{case_id}">✓ {esc(t)}</div>'
                   for a, t in labels.items() if done(case_id, a))


def role_of(c: dict) -> str:
    return INFO["roles"][c["role"]]["title"]


def waiting(c: dict) -> str:
    days = c.get("waiting_days")
    return f'<span class="wait">No reply for {days} days</span>' if days else ""


def last_line(c: dict) -> str:
    if c["message"]:
        return c["message"]
    sent = [e["text"] for e in done(c["id"], "reply_linkedin", "reply_email")] or [t.removeprefix("Lea: ") for t in c["thread"]]
    return f"You: {sent[-1]}" if sent else "Not contacted yet"


def inbox(section: str) -> str:
    items = "".join(
        f'<a class="card" data-testid="open-{c["id"]}" href="/{section}/{c["id"]}"><div class="row">{'<span class="dot" title="New"></span>' if c["unread"] else ""}<b>{esc(c["applicant"])}</b>'
        f'<span class="muted">{esc(c["current_company"])}</span><span class="tag">{esc(role_of(c))}</span>{waiting(c)}</div><div class="prev">{esc(last_line(c))}</div></a>'
        for c in cases() if c["channel"] == CHANNEL[section]
    )
    title = dict(NAV)[section]
    return page(section, title, f"<h1>{title}</h1><div data-live='list'>{items}</div>")


def bubbles(c: dict, *sent: str) -> str:
    first = c["applicant"].split()[0]
    out = "".join(f'<div class="b{" me" if t.startswith("Lea: ") else ""}">{esc(t.removeprefix("Lea: ").removeprefix(f"{first}: "))}</div>' for t in c["thread"])
    out += f'<div class="b">{esc(c["message"])}</div>' if c["message"] else waiting(c)
    out += "".join(f'<div class="b me" data-testid="sent">{esc(e["text"])}</div>' for e in done(c["id"], *sent))
    return out + (f'<div class="muted" data-testid="typing">{esc(first)} is writing…</div>' if c["id"] in _typing else "")


def head(c: dict) -> str:
    return (f'<div class="row"><h1 class="grow" style="margin:0">{esc(c["applicant"])}</h1><span class="tag">{esc(role_of(c))}</span></div>'
            f'<div class="muted">{esc(c["current_company"])}</div>')


def conversation(section: str, c: dict) -> str:
    i = c["id"]
    if section == "chat":
        manager = next(e["name"] for e in INFO["employees"] if f"manager {c['role']}" in e["role"])
        return page(section, "Team chat", f'<div class="card">{head(c)}{bubbles(c)}</div>{ask_form(c, manager)}')
    action, label = ("reply_email", "Reply by email") if section == "mail" else ("reply_linkedin", "Write a message")
    cv = f'<a class="card" data-testid="cv-{i}" href="/mail/{i}/cv">📎 <b>CV {esc(c["applicant"])}.pdf</b></a>' if c.get("cv") else ""
    box = form(action, i, "Send", "reply-send", f'<textarea data-testid="reply-input" data-required name="text" aria-label="{label}" placeholder="{label}"></textarea>')
    return page(section, c["applicant"], f'<div class="card" data-live="talk">{head(c)}{bubbles(c, action)}{ticks(i, **{action: "Delivered"})}</div>{cv}<div class="card">{box}</div>')


def ask_form(c: dict, manager: str) -> str:
    sent = "".join(f'<div class="b me">{esc(e["text"])}</div>' for e in done(c["id"], "ask_hiring_manager"))
    inner = f'<textarea data-testid="ask-input" data-required name="text" aria-label="Message to {esc(manager)}" placeholder="Message to {esc(manager)}"></textarea>'
    return (f'<div class="card"><h2>{esc(manager)}</h2>{sent}{ticks(c["id"], ask_hiring_manager="Delivered")}'
            f'{form("ask_hiring_manager", c["id"], "Send", "ask-send", inner)}</div>')


def team_chat() -> str:
    """Tips from colleagues, and the hiring manager of the applicant Lea works on."""
    c = BY_ID[_last["case"]]
    manager = next(e["name"] for e in INFO["employees"] if f"manager {c['role']}" in e["role"])
    tips = "".join(f'<a class="card" data-testid="open-{x["id"]}" href="/chat/{x["id"]}"><div class="prev">{esc(x["message"])}</div></a>'
                   for x in cases() if x["channel"] == "team_chat")
    return page("chat", "Team chat", f'<h1>Team chat</h1>{tips}<p class="muted">About {esc(c["applicant"])}, {esc(role_of(c))}</p>{ask_form(c, manager)}')


def pick(prefix: str) -> str:
    opts = "".join(f'<option value="{c["id"]}"{" selected" if c["id"] == _last["case"] else ""}>{esc(c["applicant"])}</option>' for c in cases())
    return f'<select data-testid="{prefix}-applicant" name="case" aria-label="Applicant">{opts}</select>'


def picked_form(action: str, button: str, testid: str, inner: str) -> str:
    return f'<form data-action="{action}"><div class="row">{inner}<button data-testid="{testid}">{button}</button></div></form>'


def calendar() -> str:
    slots = "".join(f'<div class="card row"><b class="grow">{esc(s)}</b><span class="tag">free</span></div>' for s in INFO["free_slots"])
    opts = "".join(f"<option>{esc(s)}</option>" for s in INFO["free_slots"])
    i = _last["case"]
    inv = picked_form("create_invite", "Send invite", "invite-send", pick("invite") + f'<select data-testid="invite-slot" name="text" aria-label="Slot">{opts}</select>')
    rem = picked_form("set_reminder", "Set reminder", "reminder-save", pick("reminder") + '<input class="grow" style="width:auto" data-testid="reminder-note" name="text" aria-label="Reminder" placeholder="When and why">')
    ok = ticks(i, create_invite="Invite sent", set_reminder="Reminder set")
    return page("calendar", "Calendar", f'<h1>Calendar</h1>{ok}{slots}<div class="card"><h2>Invite</h2>{inv}</div><div class="card"><h2>Reminder</h2>{rem}</div>')


def excel_ok() -> str:
    """The OK for Excel on the page itself, for when the pet is not there to ask."""
    def button(label: str, body: dict, testid: str) -> str:
        post = f"fetch('/api/excel',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({json.dumps(body)})}})"
        return f'<button data-testid="{testid}" onclick="{esc(post)}">{label}</button>'
    if _excel["auto"]:
        return f'<div class="row"><span class="muted grow">Excel is kept up to date automatically.</span>{button("Ask me first", {"auto": False}, "excel-ask")}</div>'
    wait = _excel["pending"]
    if not wait:
        return ""
    names = ", ".join(f'{p["name"]}: {p["to"]}' for p in wait)
    return f'<div class="row"><span class="grow">Not in Excel yet: {esc(names)}</span>{button("Update Excel", {"cases": [p["case"] for p in wait]}, "excel-ok")}</div>'


def applicants() -> str:
    with _lock:
        rows = "".join(f'<tr><td><b>{esc(BY_ID[i]["applicant"])}</b></td><td>{esc(role_of(BY_ID[i]))}</td><td>{esc(s)} {waiting(BY_ID[i])}</td></tr>' for i, s in _tracker.items())
    c = BY_ID[_last["case"]]
    known = c["id"] in _tracker
    action, button = ("update_tracker", "Save") if known else ("add_to_tracker", "Add applicant")
    inner = f'<b>{esc(c["applicant"])}</b><input class="grow" style="width:auto" data-testid="tracker-note" name="text" aria-label="Status" placeholder="Status">'
    f = form(action, c["id"], button, "tracker-save", f'<div class="row">{inner}</div>')
    ok = ticks(c["id"], add_to_tracker="Added", update_tracker="Saved")
    return page("applicants", "Applicants", f'<h1>Applicants</h1><div class="card">{ok}{f}</div><div class="card" data-live="sheet"><table><tr><th>Name</th><th>Role</th><th>Status</th></tr>{rows}</table><p class="muted">{esc(_sheet["note"])}</p>{excel_ok()}</div>')


def roles() -> str:
    return page("roles", "Roles", "<h1>Open roles</h1>" + "".join(
        f'<a class="card" data-testid="role-{k}" href="/roles/{k}"><b>{esc(r["title"])}</b></a>' for k, r in INFO["roles"].items()))


def role(k: str) -> str:
    r = INFO["roles"][k]
    rows = "".join(f"<tr><th>{esc(f.replace('_', ' ').capitalize())}</th><td>{esc(v)}</td></tr>" for f, v in r.items() if f != "title")
    return page("roles", r["title"], f'<h1>{esc(r["title"])}</h1><div class="card"><table>{rows}</table></div>')


def people(q: str) -> str:
    words = q.lower().split()
    hits = [c for c in cases() if words and all(w in c["applicant"].lower() for w in words)]
    items = "".join(f'<a class="card" data-testid="person-{c["id"]}" href="/people/{c["id"]}"><b>{esc(c["applicant"])}</b> <span class="muted">{esc(c["current_company"])}</span></a>' for c in hits)
    body = (f'<h1>People</h1><form class="card row" action="/people"><input class="grow" style="width:auto" name="q" value="{esc(q)}" data-testid="people-search" aria-label="Search people" placeholder="Search by name">'
            f'<button data-testid="people-search-submit">Search</button></form>{items}')
    return page("people", "People", body)


def person(c: dict) -> str:
    first = esc(c["applicant"].split()[0])
    box = (f'<label for="cm" class="muted">Add a message (optional)</label><textarea id="cm" data-testid="connect-message" name="text" maxlength="{MAX_CONNECT}" '
           f'placeholder="Why would you like to connect with {first}?"></textarea>')
    b = form("send_connection", c["id"], "Connect", "connect-button", box)
    sent = "".join(f'<div class="b me">{esc(e["text"])}</div>' for e in done(c["id"], "send_connection") if e["text"])
    return page("people", c["applicant"], f'<div class="card">{head(c)}{sent}{ticks(c["id"], send_connection="Connection request sent")}{b}</div>')


def cv(c: dict) -> str:
    return page("mail", "CV", f'<div class="card">{head(c)}<h2 style="margin-top:16px">CV</h2><p class="pre" data-testid="cv-text">{esc(c["cv"])}</p><a class="tag" href="/mail/{c["id"]}" data-testid="open-{c["id"]}">Back to the email</a></div>')


def careers() -> str:
    """The public page: no recruiter navigation, nothing about other applicants."""
    opts = "".join(f'<option value="{k}">{esc(r["title"])} · {esc(r["location"])}</option>' for k, r in INFO["roles"].items())
    body = f"""<h1>Work with us</h1><p class="muted">{esc(INFO["company"])}. Demo page: please use an invented person.</p>
<form class="card" id="apply"><label for="a">Name</label><input id="a" name="applicant" maxlength="{LIMITS["applicant"]}" required data-testid="apply-name">
<label for="r">Role</label><select id="r" name="role" data-testid="apply-role">{opts}</select>
<label for="o">Current company</label><input id="o" name="current_company" maxlength="{LIMITS["current_company"]}" data-testid="apply-company">
<label for="m">Your message</label><textarea id="m" name="message" maxlength="{LIMITS["message"]}" required data-testid="apply-message"></textarea>
<label for="v">CV <span class="muted">(paste the text)</span></label><textarea id="v" name="cv" maxlength="{LIMITS["cv"]}" style="min-height:170px" data-testid="apply-cv"></textarea>
<div class="row" style="margin-top:14px"><button data-testid="apply-send">Apply</button><span id="res" role="status" data-testid="apply-result"></span></div></form>"""
    js = """const f=document.getElementById('apply'),res=document.getElementById('res');
f.addEventListener('submit',async e=>{e.preventDefault();const b=f.querySelector('button');b.disabled=true;res.textContent='';
  let ok=false;try{ok=(await fetch('/api/apply',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(f)))})).ok}catch(e){}
  b.disabled=false;res.textContent=ok?'Thank you! We have your application.':'That did not work. Please check your name and message.';if(ok)f.reset()})"""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Careers · Alpenblick Software</title><style>{CSS}</style></head>
<body class="public"><main>{body}</main><script>{js}</script></body></html>"""


def route(path: str, qs: dict, poll: bool = False) -> str | None:
    parts = [p for p in path.split("/") if p] or ["messages"]
    s, i = parts[0], parts[1] if len(parts) > 1 else ""
    c = BY_ID.get(i)
    if s == "apply":
        return careers()
    if c and s in (*CHANNEL, "people") and not poll:
        _last["case"] = i
    if c and s in CHANNEL:  # on screen: read
        c["unread"] = False
    if s in CHANNEL:
        if c and c["channel"] == CHANNEL[s]:
            return cv(c) if parts[2:] == ["cv"] and c.get("cv") else conversation(s, c)
        return None if i else team_chat() if s == "chat" else inbox(s)
    if s == "calendar":
        return calendar()
    if s == "applicants":
        return applicants()
    if s == "roles":
        return (role(i) if i in INFO["roles"] else None) if i else roles()
    if s == "people":
        return (person(c) if c else None) if i else people(qs.get("q", [""])[0])
    return None


# ---------- http ----------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:  # quiet
        pass

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8") -> None:
        raw = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        u = urlparse(self.path)
        if u.path == "/api/state":
            with _lock:
                return self._send(200, json.dumps({"log": _log, "tracker": _tracker}), "application/json")
        if u.path == "/api/cases":
            return self._send(200, json.dumps({"run": _run["id"], "cases": cases(),
                              "excel": {"auto": _excel["auto"], "pending": _excel["pending"]}}), "application/json")
        body = route(u.path, parse_qs(u.query), poll="X-Poll" in self.headers)
        self._send(200 if body else 404, body or "not found")

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/__reset":
            reset()
            return self._send(200, '{"ok": true}', "application/json")
        ok = False
        # JSON only: a plain cross-site form post cannot act here
        if self.path in ("/api/act", "/api/apply", "/api/excel") and "application/json" in (self.headers.get("Content-Type") or ""):
            with contextlib.suppress(ValueError, AttributeError):
                d = json.loads(raw)
                if self.path == "/api/apply":
                    ok = bool(apply(d))
                elif self.path == "/api/excel":
                    ok = allow_excel(d)
                else:
                    ok = act(str(d.get("case")), str(d.get("action")), str(d.get("text") or ""))
        self._send(200 if ok else 400, json.dumps({"ok": ok}), "application/json")


def make_server(port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((HOST, port), Handler)


def main() -> None:
    if os.environ.get("DEMO_HR_SHEET", "on") != "off":
        from demo.hr import sheet  # only the real site touches Excel, never the tests or e2e

        sheet.start()
    print(f"recruit.demo on http://{HOST}:{PORT}")
    with contextlib.suppress(KeyboardInterrupt):
        make_server().serve_forever()


if __name__ == "__main__":
    main()
