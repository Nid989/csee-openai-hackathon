# ruff: noqa: E501
"""Recruiting workspace of the HR demo (T0030): fictional applicants, no real brand.

    uv run python -m demo.hr.site            # http://127.0.0.1:8793
    curl -X POST http://127.0.0.1:8793/__reset

/messages (LinkedIn-style chat), /mail (+ CV), /calendar, /applicants, /roles, /people.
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
import zlib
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
CHANNEL = {"messages": "linkedin_chat", "mail": "email"}
NAV = [("messages", "LinkedIn messages"), ("mail", "Mail"), ("calendar", "Calendar"),
       ("applicants", "Applicants"), ("roles", "Roles"), ("people", "People")]
ACTIONS = {"reply_linkedin", "reply_email", "send_connection", "create_invite",
           "set_reminder", "add_to_tracker", "update_tracker"}
MAX_CONNECT = 300  # characters in the message of a connection request
NEEDS_TEXT = {"reply_linkedin", "reply_email", "create_invite"}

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


def _booked() -> dict[str, str]:
    """Slot -> case id, call with the lock. A new invite moves the applicant: only their latest counts."""
    latest = {e["case"]: e["text"] for e in _log if e["action"] == "create_invite" and e["case"] in BY_ID}
    return {slot: case_id for case_id, slot in latest.items()}


def bookings() -> dict[str, str]:
    with _lock:
        return _booked()


def cases() -> list[dict]:
    """Every applicant, the latest message first. `busy` = slots that someone else has."""
    with _lock:
        taken = _booked()
        how: dict[str, str] = {}
        for e in _log:
            if e["action"] in CONTACT:
                how.setdefault(e["case"], e["action"])
        return sorted(({**c, "busy": sorted(s for s, i in taken.items() if i != c["id"]), "new": is_new(c["id"]), "status": _tracker.get(c["id"]) or "", "contacted": how.get(c["id"], "") if "notes" in c else ""} for c in BY_ID.values()), key=lambda c: -c["at"])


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
        if action == "create_invite" and _booked().get(text, case_id) != case_id:
            return False  # someone else has this slot
        case = BY_ID[case_id]
        _log.append({"case": case_id, "action": action, "text": text, "turn": case["turn"]})
        if action in ("create_invite", "set_reminder"):
            _last["case"] = case_id  # the calendar can pick anyone: confirm for that person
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
                "status": _tracker.get(i), "contact": _contact.get(i, ""),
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
/* same look as the ERP (demo/erp/app/globals.css); decorative words live in `content`, so the sensor never reads them */
:root{color-scheme:light;--ink:#141413;--muted:#73726C;--line:#E7E6E1;--hair:#EEEDE9;--soft:#EDEDE9}
*{box-sizing:border-box}body{margin:0;font:13px/1.5 'DM Sans',system-ui,-apple-system,sans-serif;color:var(--ink);background:#FFF;display:flex;min-height:100vh;-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
aside{flex:0 0 232px;background:#ECECEC;border-right:1px solid #E2E2E2;padding:20px 14px;display:flex;flex-direction:column;position:sticky;top:0;height:100vh;overflow-y:auto}
.brand{display:flex;align-items:center;gap:10px;padding:4px 8px 20px;font-size:15px;font-weight:600;line-height:1.3}.brand small{display:block;font-size:12px;font-weight:400;color:var(--muted)}
.logo{width:30px;height:30px;flex:none}
aside nav{display:flex;flex-direction:column;gap:4px}
a.nav{display:flex;align-items:center;gap:10px;padding:7px 10px;border-radius:8px;font-size:14.5px;color:#5E5D59}a.nav:hover{background:#E2E2E2;color:var(--ink)}a.nav.on{background:#DADADA;color:var(--ink);font-weight:500}
.n{margin-left:auto;background:var(--ink);color:#FFF;border-radius:99px;padding:0 7px;font-size:11.5px;font-weight:500;line-height:18px}
/* Lea's staff badge on its lanyard */
.staff{position:relative;margin:0 4px;padding:24px 12px 12px;background:#FFF;border:1px solid #DDD;border-radius:12px;display:flex;align-items:center;gap:10px;font-weight:500;transform-origin:50% -34px}
.staff::before{content:"";position:absolute;left:50%;bottom:calc(100% - 14px);width:12px;height:48px;margin-left:-6px;background:var(--ink);clip-path:polygon(0 0,100% 0,100% 80%,50% 100%,0 80%)}
.staff::after{content:"";position:absolute;left:50%;top:9px;width:32px;height:6px;margin-left:-16px;border-radius:9px;background:#ECECEC;border:1px solid #DDD}
.staff:hover{animation:swing .9s ease-in-out}.lanyard{height:34px;flex:none;margin-top:auto;border-top:1px solid #D2D2D2}
.col{flex:1;min-width:0}.top{display:flex;align-items:center;min-height:63px;padding:14px 32px;border-bottom:1px solid #EDEDED;font-size:15px;color:var(--muted)}.top i{font-style:normal;margin:0 8px}.top b{color:var(--ink);font-weight:500}
main{padding:24px 32px 48px;max-width:884px;width:100%}h1{font-size:22px;font-weight:600;letter-spacing:-.01em;line-height:1.3;margin:0}h2{font-size:14.5px;font-weight:600;margin:0 0 12px}b{font-weight:500}
.sub{margin:4px 0 0;color:var(--muted)}.intro{margin-bottom:20px}
.card{background:#FFF;border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}
.list{padding:0;overflow:hidden}.list:empty{display:none}.card-head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid var(--hair);font-size:14.5px;font-weight:600}.card-head span{font-size:12.5px;font-weight:400;color:var(--muted)}
a.item{display:flex;align-items:center;gap:14px;padding:12px 18px;border-top:1px solid var(--hair)}a.item:first-child{border-top:0}a.item:hover{background:#F7F7F4}a.item:focus-visible{outline-offset:-2px}a.item b{font-size:14px}
a.card{display:flex;align-items:center;gap:10px}a.card:hover{border-color:var(--ink)}
.muted{color:var(--muted)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.grow{flex:1;min-width:0}.prev{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.end{margin-left:auto}
.face{width:38px;height:38px;flex:none;overflow:visible}.face.s{width:28px;height:28px}.face.l{width:60px;height:60px}
a:hover>.face,tr:hover .face{animation:hop .45s ease-out}.zzz path{animation:doze 2.8s ease-in-out infinite}.zzz path+path{animation-delay:.5s}
/* the name tag everybody wears on day one */
.hello{border:1px solid var(--ink);border-radius:12px;overflow:hidden;margin-bottom:16px}
.hello::before{content:"HELLO, my name is";display:block;background:var(--ink);color:#FFF;text-align:center;font-size:12.5px;font-weight:600;letter-spacing:.04em;padding:6px}
.hello>div{display:flex;align-items:center;gap:16px;padding:14px 18px}.hello h1{font-size:26px;overflow-wrap:anywhere}
.b{border-radius:14px 14px 14px 4px;padding:9px 13px;margin:8px 0;max-width:80%;background:var(--soft);white-space:pre-wrap;overflow-wrap:anywhere;width:fit-content;font-size:14px}.b.me{background:var(--ink);color:#F4F4F1;margin-left:auto;border-radius:14px 14px 4px 14px}
textarea,input,select{font:inherit;color:var(--ink);padding:8px 10px;border:1px solid #DCDBD5;border-radius:8px;width:100%;background:#FFF;outline:none}input,select{height:36px}textarea{min-height:96px;resize:vertical;display:block}select{width:auto;max-width:100%}
textarea:focus,input:focus,select:focus{border-color:var(--ink);box-shadow:0 0 0 3px var(--line)}::placeholder{color:#8A8983}
button{font:inherit;font-weight:500;height:36px;border:1px solid var(--ink);border-radius:8px;padding:0 16px;background:var(--ink);color:#F4F4F1;cursor:pointer}button:hover{background:#3D3D3A}button:disabled{opacity:.35;cursor:default}
.ok{color:#166534;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:7px 12px;font-weight:500;margin:8px 0}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px 18px;border-top:1px solid var(--hair)}th{color:var(--muted);font-weight:500}td .face{margin-right:10px;vertical-align:middle}.foot{padding:0 18px 14px}.foot:not(:has(.row,.muted:not(:empty))){display:none}.foot .row{margin-top:12px}.foot p{margin:12px 0 0}
.tag,.wait{font-size:12.5px;font-weight:500;background:var(--soft);color:#3D3D3A;border-radius:99px;padding:3px 10px;white-space:nowrap}.tag.long{white-space:normal;border-radius:12px;display:inline-block}.wait{background:#F6E9C3;color:#6B4E00}
.tag.booked{background:var(--ink);color:#F4F4F1}
.dot{width:8px;height:8px;border-radius:99px;background:var(--ink);display:inline-block}
.slots{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;margin:20px 0 16px}.slots .card{margin:0;padding:14px}
.day{width:42px;height:44px;flex:none;border:1px solid var(--line);border-top:9px solid var(--ink);border-radius:8px;text-align:center;font-size:18px;font-weight:600;line-height:33px}.day::before{content:attr(data-day)}
.pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}
label{display:block;font-weight:500;color:#5E5D59;margin:16px 0 6px}label span{font-weight:400}
body.public{display:block;background:#F4F4F1}body.public main{margin:0 auto;max-width:600px;padding-top:48px}.crew{display:flex;gap:6px;margin-bottom:18px}.public .hello>div{display:block}.public .hello label{margin-top:0}.public .hello{margin-bottom:0}.public select{width:100%}
@keyframes hop{40%{transform:translateY(-5px) rotate(-5deg)}70%{transform:translateY(0) rotate(3deg)}}
@keyframes swing{25%{transform:rotate(3deg)}55%{transform:rotate(-2.5deg)}80%{transform:rotate(1deg)}}
@keyframes doze{50%{opacity:.15}}
@media(prefers-reduced-motion:reduce){*{animation:none!important}}
@media(max-width:720px){body{display:block}aside{position:static;height:auto;padding:12px}aside nav{flex-direction:row;flex-wrap:wrap}.brand{padding-bottom:10px}.staff,.lanyard{display:none}.hello>div{flex-wrap:wrap}.hello .grow{flex-basis:60%}.top,main{padding-left:16px;padding-right:16px}}
"""
FONT = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" '
        'href="https://fonts.googleapis.com/css2?family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,600;9..40,700&display=swap">')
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


TINTS = ("#F3D3C2", "#D3E4CF", "#D5DAF2", "#F4E2AE", "#EED3DE", "#CBE3E4")
SHAPES = (
    '<circle cx="20" cy="20" r="18"/>',
    '<rect x="3" y="3" width="34" height="34" rx="11"/>',
    '<path d="M3 37V20a17 17 0 0 1 34 0v17z"/>',
    '<path d="M20 2 37 12v16L20 38 3 28V12z" stroke-width="4" stroke-linejoin="round"/>',
    '<circle cx="13" cy="13" r="11"/><circle cx="27" cy="13" r="11"/><circle cx="13" cy="27" r="11"/><circle cx="27" cy="27" r="11"/>',
)
SMILES = ('<path d="M14 24q6 6 12 0"/>', '<path d="M16 24q4 4 8 0"/>', '<path d="M15 24q6 5 11-1"/>')


def face(name: str, mood: str = "", size: str = "") -> str:
    """A little character per person, always the same one. `new` beams, `quiet` fell asleep waiting."""
    h = zlib.crc32(name.encode())
    tint, shape = TINTS[h % 6], SHAPES[h // 6 % 5]
    eyes = '<circle cx="14.5" cy="17" r="1.1"/><circle cx="25.5" cy="17" r="1.1"/>'
    mouth, extra = SMILES[h // 30 % 3], ""
    if mood == "new":
        mouth = '<path d="M14 23h12q-1 7-6 7t-6-7z" fill="#141413"/>'
    elif mood == "quiet":
        eyes = '<path d="M12 17q2.5 2 5 0M23 17q2.5 2 5 0"/>'
        mouth = '<circle cx="20" cy="26" r="1.8"/>'
        extra = '<g class="zzz"><path d="M32 4h5l-5 6h5"/><path d="M39-5h4l-4 5h4"/></g>'
    return (f'<svg class="face {size}" viewBox="0 0 40 40" aria-hidden="true"><g fill="{tint}" stroke="{tint}" stroke-width="0">{shape}</g>'
            f'<g fill="none" stroke="#141413" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{eyes}{mouth}{extra}</g></svg>')


def mood(c: dict) -> str:
    return "new" if c["unread"] else "quiet" if c.get("waiting_days") else ""


LOGO = ('<svg class="logo" viewBox="0 0 30 30" aria-hidden="true"><rect width="30" height="30" rx="8" fill="#141413"/>'
        '<g fill="none" stroke="#FFF" stroke-width="2.2" stroke-linecap="round"><path d="M10.5 11v1.5M19.5 11v1.5M9 18q6 6 12 0"/></g></svg>')
# an open role is an empty chair
CHAIR = ('<svg class="face" viewBox="0 0 40 40" aria-hidden="true"><rect x="1" y="1" width="38" height="38" rx="11" fill="{}"/>'
         '<g fill="none" stroke="#141413" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="13" y="8" width="14" height="11" rx="3"/><path d="M20 19v4M11 23h18M20 23v6M13 32l7-3 7 3"/></g></svg>')


def badge(section: str) -> str:
    n = sum(c["unread"] for c in cases() if c["channel"] == CHANNEL.get(section))
    return f'<span class="n">{n}</span>' if n else ""


def page(section: str, title: str, body: str) -> str:
    nav = "".join(
        f'<a class="nav{" on" if k == section else ""}" data-testid="nav-{k}" href="/{k}">{label}{badge(k)}</a>' for k, label in NAV
    )
    label = dict(NAV)[section]
    crumb = f"{label}<i>/</i><b>{esc(title)}</b>" if title != label else f"<b>{label}</b>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{esc(title)} · recruit.demo</title>{FONT}<style>{CSS}</style></head>
<body><aside><div class="brand">{LOGO}<div>recruit.demo<small>People team</small></div></div><nav data-live="nav">{nav}</nav><div class="lanyard"></div><div class="staff">{face(INFO["recruiter"])}<div>{esc(INFO["recruiter"])}<div class="muted">{esc(INFO["recruiter_title"])}</div></div></div></aside>
<div class="col"><div class="top"><div>Recruiting<i>/</i>{crumb}</div></div><main>{body}</main></div><script>{JS}</script></body></html>"""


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
    mine = [c for c in cases() if c["channel"] == CHANNEL[section]]
    counts = [f"{len(mine)} people", *(f"{n} {what}" for what, n in (
        ("new", sum(c["unread"] for c in mine)), ("gone quiet", sum(bool(c.get("waiting_days")) for c in mine))) if n)]
    items = "".join(
        f'<a class="item" data-testid="open-{c["id"]}" href="/{section}/{c["id"]}">{face(c["applicant"], mood(c))}<div class="grow"><div class="row">{'<span class="dot" title="New"></span>' if c["unread"] else ""}<b>{esc(c["applicant"])}</b>'
        f'<span class="tag end">{esc(role_of(c))}</span>{waiting(c)}</div><div class="prev">{esc(last_line(c))}</div></div></a>'
        for c in mine
    )
    title = dict(NAV)[section]
    return page(section, title, f"""<div class="intro"><h1>{title}</h1><p class="sub" data-live="sub">{" · ".join(counts)}</p></div>
<div class="card list"><div class="card-head">Conversations<span>Newest first</span></div><div data-live="list">{items}</div></div>""")


def bubbles(c: dict, *sent: str) -> str:
    first = c["applicant"].split()[0]
    out = "".join(f'<div class="b{" me" if t.startswith("Lea: ") else ""}">{esc(t.removeprefix("Lea: ").removeprefix(f"{first}: "))}</div>' for t in c["thread"])
    out += f'<div class="b">{esc(c["message"])}</div>' if c["message"] else waiting(c)
    out += "".join(f'<div class="b me" data-testid="sent">{esc(e["text"])}</div>' for e in done(c["id"], *sent))
    return out + (f'<div class="muted" data-testid="typing">{esc(first)} is writing…</div>' if c["id"] in _typing else "")


def head(c: dict) -> str:
    return (f'<div class="hello"><div>{face(c["applicant"], mood(c), "l")}<div class="grow"><h1>{esc(c["applicant"])}</h1>'
            f'</div><span class="tag">{esc(role_of(c))}</span></div></div>')


def conversation(section: str, c: dict) -> str:
    i = c["id"]
    action, label = ("reply_email", "Reply by email") if section == "mail" else ("reply_linkedin", "Write a message")
    cv = f'<a class="card" data-testid="cv-{i}" href="/mail/{i}/cv">📎 <b>CV {esc(c["applicant"])}.pdf</b></a>' if c.get("cv") else ""
    box = form(action, i, "Send", "reply-send", f'<textarea data-testid="reply-input" data-required name="text" aria-label="{label}" placeholder="{label}"></textarea>')
    return page(section, c["applicant"], f'<div class="card" data-live="talk">{head(c)}{bubbles(c, action)}{ticks(i, **{action: "Delivered"})}</div>{cv}<div class="card">{box}</div>')


def pick(prefix: str) -> str:
    opts = "".join(f'<option value="{c["id"]}"{" selected" if c["id"] == _last["case"] else ""}>{esc(c["applicant"])}</option>' for c in cases())
    return f'<select data-testid="{prefix}-applicant" name="case" aria-label="Applicant">{opts}</select>'


def picked_form(action: str, button: str, testid: str, inner: str) -> str:
    return f'<form data-action="{action}"><div class="row">{inner}<button data-testid="{testid}">{button}</button></div></form>'


def slot_card(s: str, who: str) -> str:
    person = f'<div class="muted">{esc(who)}</div>' if who else ""
    pill = '<span class="tag booked">booked</span>' if who else '<span class="tag">free</span>'
    return (f'<div class="card row"><span class="day" data-day="{esc(s.split()[1])}" aria-hidden="true"></span>'
            f'<div class="grow"><b>{esc(s)}</b>{person}</div>{pill}</div>')


def calendar() -> str:
    taken = bookings()
    slots = "".join(slot_card(s, BY_ID[taken[s]]["applicant"] if s in taken else "") for s in INFO["free_slots"])
    free = next((s for s in INFO["free_slots"] if s not in taken), "")
    opts = "".join(f'<option value="{esc(s)}"{" selected" if s == free else " disabled" if s in taken else ""}>{esc(s)}{" (booked)" if s in taken else ""}</option>' for s in INFO["free_slots"])
    i = _last["case"]
    inv = picked_form("create_invite", "Send invite", "invite-send", pick("invite") + f'<select data-testid="invite-slot" name="text" aria-label="Slot">{opts}</select>')
    rem = picked_form("set_reminder", "Set reminder", "reminder-save", pick("reminder") + '<input class="grow" style="width:auto" data-testid="reminder-note" name="text" aria-label="Reminder" placeholder="When and why">')
    slot = next((s for s, who in taken.items() if who == i), "")
    ok = ticks(i, create_invite=f"Invite sent. Added to your calendar: {slot}", set_reminder="Reminder set")
    return page("calendar", "Calendar", f'<h1>Calendar</h1>{ok}<div class="slots">{slots}</div><div class="card"><h2>Invite</h2>{inv}</div><div class="card"><h2>Reminder</h2>{rem}</div>')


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
        rows = "".join(f'<tr><td>{face(BY_ID[i]["applicant"], mood(BY_ID[i]), "s")}<b>{esc(BY_ID[i]["applicant"])}</b></td><td>{esc(role_of(BY_ID[i]))}</td><td><span class="tag long">{esc(s)}</span> {waiting(BY_ID[i])}</td></tr>' for i, s in _tracker.items())
    c = BY_ID[_last["case"]]
    known = c["id"] in _tracker
    action, button = ("update_tracker", "Save") if known else ("add_to_tracker", "Add applicant")
    inner = f'{face(c["applicant"], mood(c))}<b>{esc(c["applicant"])}</b><input class="grow" style="width:auto" data-testid="tracker-note" name="text" aria-label="Status" placeholder="Status">'
    f = form(action, c["id"], button, "tracker-save", f'<div class="row">{inner}</div>')
    ok = ticks(c["id"], add_to_tracker="Added", update_tracker="Saved")
    return page("applicants", "Applicants", f'<h1 class="intro">Applicants</h1><div class="card">{ok}{f}</div><div class="card list" data-live="sheet"><table><tr><th>Name</th><th>Role</th><th>Status</th></tr>{rows}</table><div class="foot"><p class="muted">{esc(_sheet["note"])}</p>{excel_ok()}</div></div>')


def chair(role_id: str) -> str:
    return CHAIR.format(TINTS[list(INFO["roles"]).index(role_id) % len(TINTS)])


def roles() -> str:
    return page("roles", "Roles", '<h1 class="intro">Open roles</h1><div class="card list">' + "".join(
        f'<a class="item" data-testid="role-{k}" href="/roles/{k}">{chair(k)}<b>{esc(r["title"])}</b></a>' for k, r in INFO["roles"].items()) + "</div>")


def role(k: str) -> str:
    r = INFO["roles"][k]
    rows = "".join(f"<tr><th>{esc(f.replace('_', ' ').capitalize())}</th><td>{esc(v)}</td></tr>" for f, v in r.items() if f != "title")
    return page("roles", r["title"], f'<div class="row intro">{chair(k)}<h1>{esc(r["title"])}</h1></div><div class="card list"><table>{rows}</table></div>')


def people(q: str) -> str:
    words = q.lower().split()
    hits = [c for c in cases() if words and all(w in c["applicant"].lower() for w in words)]
    items = "".join(f'<a class="item" data-testid="person-{c["id"]}" href="/people/{c["id"]}">{face(c["applicant"], mood(c))}<b>{esc(c["applicant"])}</b></a>' for c in hits)
    body = (f'<h1 class="intro">People</h1><form class="card row" action="/people"><input class="grow" style="width:auto" name="q" value="{esc(q)}" data-testid="people-search" aria-label="Search people" placeholder="Search by name">'
            f'<button data-testid="people-search-submit">Search</button></form><div class="card list">{items}</div>')
    return page("people", "People", body)


def person(c: dict) -> str:
    first = esc(c["applicant"].split()[0])
    box = (f'<label for="cm" class="muted">Add a message (optional)</label><textarea id="cm" data-testid="connect-message" name="text" maxlength="{MAX_CONNECT}" '
           f'placeholder="Why would you like to connect with {first}?"></textarea>')
    b = form("send_connection", c["id"], "Connect", "connect-button", box)
    if done(c["id"], "send_connection"):  # one request per person: the button turns into a dead "Sent"
        b = '<div class="row" style="margin-top:10px"><button disabled data-testid="connect-sent">✓ Sent</button></div>'
    sent = "".join(f'<div class="b me">{esc(e["text"])}</div>' for e in done(c["id"], "send_connection") if e["text"])
    return page("people", c["applicant"], f'<div class="card">{head(c)}{sent}{ticks(c["id"], send_connection="Connection request sent")}{b}</div>')


def cv(c: dict) -> str:
    return page("mail", "CV", f'<div class="card">{head(c)}<h2 style="margin-top:16px">CV</h2><p class="pre" data-testid="cv-text">{esc(c["cv"])}</p><a class="tag" href="/mail/{c["id"]}" data-testid="open-{c["id"]}">Back to the email</a></div>')


def careers() -> str:
    """The public page: no recruiter navigation, nothing about other applicants."""
    opts = "".join(f'<option value="{k}">{esc(r["title"])} · {esc(r["location"])}</option>' for k, r in INFO["roles"].items())
    body = f"""<div class="crew">{"".join(face(e["name"]) for e in INFO["employees"][:7])}</div><h1>Work with us</h1><p class="sub intro">{esc(INFO["company"])}. Demo page: please use an invented person.</p>
<form class="card" id="apply"><div class="hello"><div><label for="a">Name</label><input id="a" name="applicant" maxlength="{LIMITS["applicant"]}" required data-testid="apply-name"></div></div>
<label for="r">Role</label><select id="r" name="role" data-testid="apply-role">{opts}</select>
<label for="o">Current company</label><input id="o" name="current_company" maxlength="{LIMITS["current_company"]}" data-testid="apply-company">
<label for="m">Your message</label><textarea id="m" name="message" maxlength="{LIMITS["message"]}" required data-testid="apply-message"></textarea>
<label for="v">CV <span class="muted">(paste the text)</span></label><textarea id="v" name="cv" maxlength="{LIMITS["cv"]}" style="min-height:170px" data-testid="apply-cv"></textarea>
<div class="row" style="margin-top:14px"><button data-testid="apply-send">Apply</button><span id="res" role="status" data-testid="apply-result"></span></div></form>"""
    js = """const f=document.getElementById('apply'),res=document.getElementById('res');
f.addEventListener('submit',async e=>{e.preventDefault();const b=f.querySelector('button');b.disabled=true;res.textContent='';
  let ok=false;try{ok=(await fetch('/api/apply',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(f)))})).ok}catch(e){}
  b.disabled=false;res.textContent=ok?'Thank you! We have your application.':'That did not work. Please check your name and message.';if(ok)f.reset()})"""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Careers · ACME</title>{FONT}<style>{CSS}</style></head>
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
        return None if i else inbox(s)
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
