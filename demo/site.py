# ruff: noqa: E501
"""Mock networking site ("network.demo"): fictional people, no real brand.

    uv run python -m demo.site            # http://127.0.0.1:8790

Pages: / (search), /search?q=, /profile/<id>, /messages, /messages/<id>.
State (sent messages) lives in memory and in demo/.site-state.json, so a send is verifiable:
    GET  /api/state    -> {"conversations": {profile_id: [{"id", "text", "ts"}]}}
    POST /api/send     -> {"profile_id", "text"}
    POST /__reset      -> clear (?seed=1 pre-fills conversations for leads 1 and 2)
Stable data-testids: search-input, search-submit, result-<id>, profile-name, profile-company,
message-button, message-input, send-button, conversation-<id>, msg-sent.
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from demo import feed  # Flow B, post content (T0018)

HOST = "127.0.0.1"
PORT = int(os.environ.get("DEMO_SITE_PORT", "8790"))
ROOT = Path(__file__).parent
ASSETS = ROOT / "mock-linkedin"
STATE_FILE = ROOT / ".site-state.json"

PEOPLE: list[dict] = json.loads((ASSETS / "people.json").read_text())
BY_ID = {p["id"]: p for p in PEOPLE}
SEED = {  # what the sales rep already sent by hand to leads 1 and 2
    "p-anna-keller": "Hi Anna, I help ops teams save time on repetitive outreach. Worth a quick chat?",
    "p-marco-rossi": "Hi Marco, I help procurement teams save time on repetitive outreach. Worth a quick chat?",
}

_lock = threading.Lock()
_state: dict[str, list[dict]] = {}


def _load() -> None:
    global _state
    try:
        _state = json.loads(STATE_FILE.read_text()).get("conversations", {})
    except (OSError, ValueError):
        _state = {}


def _save() -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"conversations": _state}, indent=1))
    tmp.replace(STATE_FILE)


def reset_state(seed: bool = False) -> None:
    with _lock:
        _state.clear()
        if seed:
            for pid, text in SEED.items():
                _state[pid] = [{"id": f"m-{pid}-0", "text": text, "ts": int(time.time() * 1000)}]
        _save()


def send_message(profile_id: str, text: str) -> dict | None:
    if profile_id not in BY_ID or not text.strip():
        return None
    with _lock:
        msgs = _state.setdefault(profile_id, [])
        msg = {"id": f"m-{profile_id}-{len(msgs)}", "text": text.strip(), "ts": int(time.time() * 1000)}
        msgs.append(msg)
        _save()
    return msg


def search(query: str) -> list[dict]:
    tokens = query.lower().split()
    if not tokens:
        return []
    out = []
    for p in PEOPLE:
        name_tokens = p["name"].lower().split()
        if all(any(nt.startswith(t) for nt in name_tokens) for t in tokens):
            out.append(p)
    return out


# ---------- rendering ----------

esc = html.escape
COLORS = ["#0f766e", "#7c3aed", "#b45309", "#be123c", "#1d4ed8", "#4d7c0f", "#9333ea", "#0e7490"]


def avatar(p: dict, large: bool = False) -> str:
    initials = "".join(w[0] for w in p["name"].split()[:2])
    color = COLORS[sum(map(ord, p["id"])) % len(COLORS)]
    return f'<div class="avatar{" lg" if large else ""}" style="background:{color}">{esc(initials)}</div>'


def page(title: str, body: str, nav: str = "") -> str:
    def on(n: str) -> str:
        return ' class="on"' if nav == n else ""

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} · network.demo</title>
<link rel="stylesheet" href="/static/style.css"></head><body>
<header class="top"><div class="in"><a class="brand" href="/" data-testid="brand">network<span>.demo</span></a>
<nav><a href="/"{on("search")} data-testid="nav-search">Search</a>
<a href="/messages"{on("messages")} data-testid="nav-messages">Messages</a>
<a href="/feed"{on("feed")} data-testid="nav-feed">Feed</a></nav></div></header>
<main>{body}</main><script src="/static/app.js"></script></body></html>"""


def search_form(q: str = "") -> str:
    return (
        '<form class="search" action="/search" method="get" role="search">'
        f'<input data-testid="search-input" name="q" value="{esc(q)}" placeholder="Search people by name" '
        'aria-label="Search people" autocomplete="off">'
        '<button type="submit" data-testid="search-submit">Search</button></form>'
    )


def render_home() -> str:
    body = (
        '<div class="card hero"><h1>Find the people you work with</h1>'
        '<p class="muted">Search a name, open the profile, say hello.</p>'
        f"{search_form()}</div>"
    )
    return page("Search", body, "search")


def render_results(q: str) -> str:
    people = search(q)
    if people:
        items = "".join(
            f'<a class="person" data-testid="result-{esc(p["id"])}" href="/profile/{esc(p["id"])}">'
            f"{avatar(p)}<div><div class=\"n\" data-field=\"name\">{esc(p['name'])}</div>"
            f'<div class="h" data-field="headline">{esc(p["headline"])}</div>'
            f'<div class="c" data-field="company">{esc(p["company"])}</div>'
            f'<div class="h" data-field="location">{esc(p["location"])}</div></div></a>'
            for p in people
        )
    else:
        items = '<div class="card empty" data-testid="no-results">No people found.</div>'
    count = f'<p class="muted" data-testid="results-count">{len(people)} result{"s" if len(people) != 1 else ""} for “{esc(q)}”</p>'
    body = f'<div class="card">{search_form(q)}</div>{count}<div class="results" data-testid="results">{items}</div>'
    return page(f"Results for {q}", body, "search")


def render_profile(p: dict) -> str:
    pid = p["id"]
    msgs = "".join(
        f'<div class="bubble" data-testid="msg-sent" data-conversation="{esc(pid)}">{esc(m["text"])}</div>'
        for m in _state.get(pid, [])
    )
    if p.get("variant") == "altered":  # selector drift: no testid, different label and classes
        button = (
            '<button class="cta-x9 ghost" data-action="open-compose" aria-label="Start a chat">'
            "Start a chat</button>"
        )
    else:
        button = '<button data-testid="message-button" data-action="open-compose">Message</button>'
    body = f"""<div class="card"><div class="profile">{avatar(p, True)}<div>
<h1 data-testid="profile-name">{esc(p["name"])}</h1>
<div data-testid="profile-headline">{esc(p["headline"])}</div>
<div class="c" data-testid="profile-company"><strong>{esc(p["company"])}</strong></div>
<div class="muted">{esc(p["location"])}</div>
<div class="actions">{button}<button class="ghost" type="button">Follow</button></div>
</div></div><h2 style="margin-top:22px">About</h2><p>{esc(p["about"])}</p></div>
<dialog class="compose" data-testid="message-dialog" data-profile="{esc(pid)}">
<div class="hd"><span>New message to {esc(p["name"])}</span>
<a href="#" data-action="close-compose" aria-label="Close">✕</a></div>
<div class="bd"><div class="thread" data-testid="thread">{msgs}</div>
<textarea data-testid="message-input" aria-label="Message" placeholder="Write a message"></textarea>
<div class="row"><button data-testid="send-button" data-action="send">Send</button></div></div></dialog>"""
    return page(p["name"], body)


def render_conversations() -> str:
    with _lock:
        convs = {pid: list(m) for pid, m in _state.items() if m}
    if convs:
        items = "".join(
            f'<a class="conv" data-testid="conversation-{esc(pid)}" href="/messages/{esc(pid)}">'
            f'{avatar(BY_ID[pid])}<div><div class="n"><strong>{esc(BY_ID[pid]["name"])}</strong> '
            f'<span class="muted">· {esc(BY_ID[pid]["company"])}</span></div>'
            f'<div class="prev">{esc(m[-1]["text"])}</div></div>'
            f'<span class="badge">{len(m)} sent</span></a>'
            for pid, m in convs.items()
        )
    else:
        items = '<div class="card empty" data-testid="no-conversations">No conversations yet.</div>'
    return page("Messages", f'<h1>Messages</h1><div class="convs" style="margin-top:16px">{items}</div>', "messages")


def render_conversation(p: dict) -> str:
    msgs = "".join(
        f'<div class="bubble" data-testid="msg-sent" data-conversation="{esc(p["id"])}">{esc(m["text"])}</div>'
        for m in _state.get(p["id"], [])
    ) or '<div class="muted">No messages yet.</div>'
    body = (
        f'<div class="card"><div class="profile">{avatar(p)}<div><h2 data-testid="conversation-name">'
        f'{esc(p["name"])}</h2><div class="muted">{esc(p["company"])}</div></div></div>'
        f'<div class="thread" data-testid="thread" style="margin-top:18px;max-height:none">{msgs}</div></div>'
    )
    return page(f"Conversation with {p['name']}", body, "messages")


# ---------- http ----------

class Handler(BaseHTTPRequestHandler):
    server_version = "network-demo/1.0"

    def log_message(self, *_args) -> None:  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: object, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self) -> None:
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query)
        if path == "/":
            return self._send(200, render_home().encode())
        if path == "/search":
            return self._send(200, render_results(qs.get("q", [""])[0]).encode())
        if path.startswith("/profile/"):
            p = BY_ID.get(path.removeprefix("/profile/"))
            return self._send(200, render_profile(p).encode()) if p else self._send(404, b"not found")
        if path == "/messages":
            return self._send(200, render_conversations().encode())
        if path.startswith("/messages/"):
            p = BY_ID.get(path.removeprefix("/messages/"))
            return self._send(200, render_conversation(p).encode()) if p else self._send(404, b"not found")
        if path == "/api/state":
            with _lock:
                return self._json({"conversations": _state})
        if path == "/feed":  # T0018
            return self._send(200, feed.render_feed(page).encode())
        if path == "/api/posts":  # T0018
            return self._json({"posts": feed.posts()})
        if path == "/healthz":
            return self._json({"ok": True})
        if path.startswith("/static/"):
            f = (ASSETS / path.removeprefix("/static/")).resolve()
            if f.is_file() and ASSETS in f.parents:
                ctype = {"css": "text/css", "js": "application/javascript"}.get(f.suffix[1:], "text/plain")
                return self._send(200, f.read_bytes(), ctype)
        self._send(404, b"not found")

    def do_POST(self) -> None:
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if u.path == "/__reset":
            reset_state(seed=parse_qs(u.query).get("seed", ["0"])[0] == "1")
            feed.reset_feed(seed=parse_qs(u.query).get("seed", ["0"])[0] == "1")  # T0018
            return self._json({"ok": True})
        if u.path == "/api/send":
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                return self._json({"ok": False, "error": "bad json"}, 400)
            msg = send_message(str(data.get("profile_id", "")), str(data.get("text", "")))
            return self._json({"ok": bool(msg), "message": msg}, 200 if msg else 400)
        if u.path == "/api/post":  # T0018
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                return self._json({"ok": False, "error": "bad json"}, 400)
            post = feed.publish(str(data.get("text", "")))
            return self._json({"ok": bool(post), "post": post}, 200 if post else 400)
        self._send(404, b"not found")


def make_server(port: int = PORT) -> ThreadingHTTPServer:
    _load()
    return ThreadingHTTPServer((HOST, port), Handler)


def main() -> None:
    srv = make_server()
    print(f"network.demo on http://{HOST}:{PORT}  (state: {STATE_FILE.name})")
    with contextlib.suppress(KeyboardInterrupt):
        srv.serve_forever()


if __name__ == "__main__":
    main()
