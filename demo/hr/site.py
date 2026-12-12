# ruff: noqa: E501
"""Recruiting workspace of the HR demo (T0030): fictional applicants, no real brand.

    uv run python -m demo.hr.site            # http://127.0.0.1:8793
    curl -X POST http://127.0.0.1:8793/__reset

/messages (LinkedIn-style chat), /mail (+ CV), /chat (team), /calendar, /applicants, /roles, /people.
State is in memory only. GET /api/state -> {"log": [{"case", "action", "text"}], "tracker": {...}}.
Every link and button has a stable data-testid; after an action the page shows
[data-testid="done-<action>-<case id>"], so the brain can verify it.
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = int(os.environ.get("DEMO_HR_PORT", "8793"))
DATA = Path(__file__).parent
INFO = json.loads((DATA / "company.json").read_text())
# `steps` is the held-out answer of the forecast eval: never on a page
CASES = [
    {k: v for k, v in json.loads(line).items() if k != "steps"}
    for line in (DATA / "open_cases.jsonl").read_text().splitlines() if line
]
BY_ID = {c["id"]: c for c in CASES}
CHANNEL = {"messages": "linkedin_chat", "mail": "email", "chat": "team_chat"}
NAV = [("messages", "LinkedIn messages"), ("mail", "Mail"), ("chat", "Team chat"), ("calendar", "Calendar"),
       ("applicants", "Applicants"), ("roles", "Roles"), ("people", "People")]
ACTIONS = {"reply_linkedin", "reply_email", "ask_hiring_manager", "send_connection", "create_invite",
           "set_reminder", "add_to_tracker", "update_tracker"}
NEEDS_TEXT = {"reply_linkedin", "reply_email", "ask_hiring_manager", "create_invite"}

esc = html.escape
_lock = threading.Lock()
_log: list[dict] = []
_tracker: dict[str, str] = {}
_last = {"case": CASES[0]["id"]}


def reset() -> None:
    with _lock:
        _log.clear()
        _tracker.clear()
        # people Lea already talks to are in the sheet; new applications and tips are not
        _tracker.update({c["id"]: "Contacted" for c in CASES if c["channel"] == "linkedin_chat"})
        _last["case"] = CASES[0]["id"]


reset()


def act(case_id: str, action: str, text: str) -> bool:
    text = text.strip()
    if case_id not in BY_ID or action not in ACTIONS or (action in NEEDS_TEXT and not text):
        return False
    with _lock:
        _log.append({"case": case_id, "action": action, "text": text})
        if action in ("add_to_tracker", "update_tracker"):
            _tracker[case_id] = text or "New"
    return True


def done(case_id: str, *actions: str) -> list[dict]:
    with _lock:
        return [e for e in _log if e["case"] == case_id and e["action"] in actions]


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
"""
JS = """
for(const f of document.querySelectorAll('form[data-action]')){
  const b=f.querySelector('button'),t=f.querySelector('[data-required]');
  const upd=()=>{b.disabled=!!t&&!t.value.trim()};if(t){t.addEventListener('input',upd);upd()}
  f.addEventListener('submit',async e=>{e.preventDefault();b.disabled=true;
    const d=new FormData(f);await fetch('/api/act',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({case:d.get('case'),action:f.dataset.action,text:d.get('text')||''})});
    setTimeout(()=>location.reload(),150)})}
"""


def page(section: str, title: str, body: str) -> str:
    nav = "".join(
        f'<a class="nav{" on" if k == section else ""}" data-testid="nav-{k}" href="/{k}">{label}</a>' for k, label in NAV
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{esc(title)} · recruit.demo</title><style>{CSS}</style></head>
<body><aside><div class="brand">recruit.demo</div><div class="who">{esc(INFO["recruiter"])}, Recruiting</div>{nav}</aside><main>{body}</main><script>{JS}</script></body></html>"""


def form(action: str, case_id: str, button: str, testid: str, inner: str) -> str:
    return (f'<form data-action="{action}"><input type="hidden" name="case" value="{case_id}">{inner}'
            f'<div class="row" style="margin-top:10px"><button data-testid="{testid}">{button}</button></div></form>')


def ticks(case_id: str, **labels: str) -> str:
    return "".join(f'<div class="ok" data-testid="done-{a}-{case_id}">✓ {esc(t)}</div>'
                   for a, t in labels.items() if done(case_id, a))


def role_of(c: dict) -> str:
    return INFO["roles"][c["role"]]["title"]


def inbox(section: str) -> str:
    items = "".join(
        f'<a class="card" data-testid="open-{c["id"]}" href="/{section}/{c["id"]}"><div class="row"><b>{esc(c["applicant"])}</b>'
        f'<span class="muted">{esc(c["current_company"])}</span><span class="tag">{esc(role_of(c))}</span></div><div class="prev">{esc(c["message"])}</div></a>'
        for c in CASES if c["channel"] == CHANNEL[section]
    )
    title = dict(NAV)[section]
    return page(section, title, f"<h1>{title}</h1>{items}")


def bubbles(c: dict, *sent: str) -> str:
    out = "".join(f'<div class="b me">{esc(t.removeprefix("Lea: "))}</div>' for t in c["thread"])
    out += f'<div class="b">{esc(c["message"])}</div>'
    return out + "".join(f'<div class="b me" data-testid="sent">{esc(e["text"])}</div>' for e in done(c["id"], *sent))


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
    return page(section, c["applicant"], f'<div class="card">{head(c)}{bubbles(c, action)}{ticks(i, **{action: "Delivered"})}</div>{cv}<div class="card">{box}</div>')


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
                   for x in CASES if x["channel"] == "team_chat")
    return page("chat", "Team chat", f'<h1>Team chat</h1>{tips}<p class="muted">About {esc(c["applicant"])}, {esc(role_of(c))}</p>{ask_form(c, manager)}')


def pick(prefix: str) -> str:
    opts = "".join(f'<option value="{c["id"]}"{" selected" if c["id"] == _last["case"] else ""}>{esc(c["applicant"])}</option>' for c in CASES)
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


def applicants() -> str:
    with _lock:
        rows = "".join(f'<tr><td><b>{esc(BY_ID[i]["applicant"])}</b></td><td>{esc(role_of(BY_ID[i]))}</td><td>{esc(s)}</td></tr>' for i, s in _tracker.items())
    c = BY_ID[_last["case"]]
    known = c["id"] in _tracker
    action, button = ("update_tracker", "Save") if known else ("add_to_tracker", "Add applicant")
    inner = f'<b>{esc(c["applicant"])}</b><input class="grow" style="width:auto" data-testid="tracker-note" name="text" aria-label="Status" placeholder="Status">'
    f = form(action, c["id"], button, "tracker-save", f'<div class="row">{inner}</div>')
    ok = ticks(c["id"], add_to_tracker="Added", update_tracker="Saved")
    return page("applicants", "Applicants", f'<h1>Applicants</h1><div class="card">{ok}{f}</div><div class="card"><table><tr><th>Name</th><th>Role</th><th>Status</th></tr>{rows}</table></div>')


def roles() -> str:
    return page("roles", "Roles", "<h1>Open roles</h1>" + "".join(
        f'<a class="card" data-testid="role-{k}" href="/roles/{k}"><b>{esc(r["title"])}</b></a>' for k, r in INFO["roles"].items()))


def role(k: str) -> str:
    r = INFO["roles"][k]
    rows = "".join(f"<tr><th>{esc(f.replace('_', ' ').capitalize())}</th><td>{esc(v)}</td></tr>" for f, v in r.items() if f != "title")
    return page("roles", r["title"], f'<h1>{esc(r["title"])}</h1><div class="card"><table>{rows}</table></div>')


def people(q: str) -> str:
    words = q.lower().split()
    hits = [c for c in CASES if words and all(w in c["applicant"].lower() for w in words)]
    items = "".join(f'<a class="card" data-testid="person-{c["id"]}" href="/people/{c["id"]}"><b>{esc(c["applicant"])}</b> <span class="muted">{esc(c["current_company"])}</span></a>' for c in hits)
    body = (f'<h1>People</h1><form class="card row" action="/people"><input class="grow" style="width:auto" name="q" value="{esc(q)}" data-testid="people-search" aria-label="Search people" placeholder="Search by name">'
            f'<button data-testid="people-search-submit">Search</button></form>{items}')
    return page("people", "People", body)


def person(c: dict) -> str:
    b = form("send_connection", c["id"], "Connect", "connect-button", "")
    return page("people", c["applicant"], f'<div class="card">{head(c)}{ticks(c["id"], send_connection="Connection request sent")}{b}</div>')


def cv(c: dict) -> str:
    return page("mail", "CV", f'<div class="card">{head(c)}<h2 style="margin-top:16px">CV</h2><p data-testid="cv-text">{esc(c["cv"])}</p><a class="tag" href="/mail/{c["id"]}" data-testid="open-{c["id"]}">Back to the email</a></div>')


def route(path: str, qs: dict) -> str | None:
    parts = [p for p in path.split("/") if p] or ["messages"]
    s, i = parts[0], parts[1] if len(parts) > 1 else ""
    c = BY_ID.get(i)
    if c and s in (*CHANNEL, "people"):
        _last["case"] = i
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
        body = route(u.path, parse_qs(u.query))
        self._send(200 if body else 404, body or "not found")

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/__reset":
            reset()
            return self._send(200, '{"ok": true}', "application/json")
        ok = False
        # JSON only: a plain cross-site form post cannot act here
        if self.path == "/api/act" and "application/json" in (self.headers.get("Content-Type") or ""):
            with contextlib.suppress(ValueError, AttributeError):
                d = json.loads(raw)
                ok = act(str(d.get("case")), str(d.get("action")), str(d.get("text") or ""))
        self._send(200 if ok else 400, json.dumps({"ok": ok}), "application/json")


def make_server(port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((HOST, port), Handler)


def main() -> None:
    print(f"recruit.demo on http://{HOST}:{PORT}")
    with contextlib.suppress(KeyboardInterrupt):
        make_server().serve_forever()


if __name__ == "__main__":
    main()
