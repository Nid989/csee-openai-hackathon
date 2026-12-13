"""Apple Accessibility (AXUIElement) sensor: what the user focuses, clicks and edits, in any
allowlisted app, described by the OS itself (role, label, window, path), not by a page script.

    ax = AXSensor(emit)          # emit(AXEvent), called from the sensor's own thread
    ax.start(); ...; ax.stop()

Events (`AXEvent.kind`):
    app        an in-scope app came to the front
    window     the focused window changed or was renamed (+ a bounded `tree` snapshot of it)
    focus      the focused element changed
    click      left button went down: the element under the cursor (CopyElementAtPosition)
    value      the focused field's value changed (AXValueChanged): shape and length, never content
    selection  selected text / cells / rows changed: only how much, never what
    menu       a menu item was chosen (AXMenuItemSelected)
    tree       breadth-first window snapshot (<= TREE_NODES nodes), once per window title

How: AXObserver notifications on the front app (needs a CFRunLoop, pumped by this class's own
thread) plus a 30 Hz mouse-button poll for clicks (`CGEventSourceButtonState`, no Input Monitoring
permission, no keystroke tap). Needs the Accessibility permission for the process that runs the
brain (the terminal): `trusted()` tells, `trusted(prompt=True)` shows the system dialog.

Privacy (same spirit as sensor/frames.py): every app is observed since the allowlist was removed
(2026-12-12; `AX_APPS` is ignored), except the pet itself and the password managers in
`sensor/deny.py`, which produce nothing, not even their name. Secure text fields and labels
that look sensitive carry no label, no value info. Values are never read as content: `value`
events carry shape and length only, unless `AX_VALUES=on`, which still never applies to secure
fields. Everything off: AX_SENSOR=off.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import uuid4

from sensor.deny import never_app, never_title, never_url
from sensor.schema import AppRef, Observation, Target

DEFAULT_APPS = {"com.google.Chrome", "com.microsoft.Excel", "com.apple.Notes"}
# The pet's own Electron window: clicking it is not the user's work.
PET_BUNDLE_IDS = {"com.github.Electron"}
CHROMIUM = ("com.google.Chrome", "com.microsoft.edgemac", "com.brave.Browser")
APP_CLASS = {"com.google.Chrome": "browser", "com.microsoft.Excel": "spreadsheet"}

POLL_S = 0.03  # mouse button poll and run loop slice
FOCUS_POLL_S = 0.25  # fallback poll of the focused element (notifications can be missed)
FRONT_POLL_S = 0.25
VALUE_DEBOUNCE_S = 0.8
TREE_NODES = int(os.getenv("AX_TREE_NODES", "60"))
TREE_DEPTH = 6
TREE_FANOUT = 20
PATH_DEPTH = 30  # ancestors looked at; only the labelled ones are kept
AX_TIMEOUT_S = 0.3  # a hung app must not stall the sensor
LABEL_MAX = 80

NOTIFICATIONS = {
    "AXFocusedUIElementChanged": "focus",
    "AXFocusedWindowChanged": "window",
    "AXWindowCreated": "window",
    "AXTitleChanged": "window",
    "AXValueChanged": "value",
    "AXSelectedTextChanged": "selection",
    "AXSelectedCellsChanged": "selection",
    "AXSelectedRowsChanged": "selection",
    "AXMenuItemSelected": "menu",
}
# Their value or title is the visible label (a button's caption), not user data.
LABEL_FROM_VALUE = {"statictext", "button", "menuitem", "radiobutton", "checkbox", "link", "tab"}
LANDMARK_ROLES = {
    "toolbar",
    "tabgroup",
    "sheet",
    "splitgroup",
    "list",
    "outline",
    "table",
    "group",
    "scrollarea",
    "form",
}

_SENSITIVE = re.compile(
    r"\b(password|passwd|passcode|secret|api[-_]?key|cvv|cvc|one[-_]?time[-_]?code|token|iban)\b",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_URL = re.compile(r"^https?://", re.IGNORECASE)
_NUMBER = re.compile(r"^[\d\s.,+\-()%€$]+$")


def _on(name: str, default: str = "on") -> bool:
    return os.getenv(name, default).lower() not in ("off", "0", "false", "")


ENABLED = _on("AX_SENSOR")
VALUES = _on("AX_VALUES", "off")


def allowed_apps() -> set[str] | None:
    """Every app is observed (no whitelisting/blocklisting)."""
    return None


def value_shape(text: str) -> str | None:
    text = text.strip()
    if not text:
        return None
    if _EMAIL.match(text):
        return "email"
    if _URL.match(text):
        return "url"
    if _NUMBER.match(text):
        return "number"
    return "text"


def normalize_role(role: str | None) -> str:
    """AXTextField -> textfield, AXButton -> button."""
    role = (role or "").strip()
    return (role[2:] if role.startswith("AX") else role).lower() or "other"


def clean_label(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    text = " ".join(text.split())
    if not text:
        return None
    if _SENSITIVE.search(text):
        return "[redacted]"
    return text if len(text) <= LABEL_MAX else text[: LABEL_MAX - 1] + "…"


# ---- data ------------------------------------------------------------------------------------


@dataclass
class Node:
    """One accessibility element as the sensor reports it. Never holds field content."""

    role: str
    subrole: str | None = None
    label: str | None = None
    identifier: str | None = None
    role_description: str | None = None
    secure: bool = False
    value_shape: str | None = None
    value_len: int | None = None
    value: str | None = None  # only with AX_VALUES=on, never for secure fields
    frame: list[int] | None = None  # [x, y, w, h], global points, top-left origin
    path: list[str] = field(default_factory=list)  # root-most first: "window:Leads", "group:Form"
    landmark: str | None = None
    window: str | None = None
    url: str | None = None  # of the document: origin only is sent on (see wire)
    pid: int | None = None

    def sig(self) -> tuple:
        return (self.role, self.label, self.identifier, self.window, tuple(self.path[-3:]))

    def wire(self) -> dict:
        d = {
            "role": self.role,
            "subrole": self.subrole,
            "label": self.label,
            "identifier": self.identifier,
            "roleDescription": self.role_description,
            "secure": self.secure or None,
            "valueShape": self.value_shape,
            "valueLength": self.value_len,
            "value": self.value,
            "frame": self.frame,
            "path": self.path or None,
            "landmark": self.landmark,
            "window": self.window,
            "origin": _origin(self.url),
        }
        return {k: v for k, v in d.items() if v is not None}


def _origin(url: str | None) -> str | None:
    if not url:
        return None
    m = re.match(r"^([a-z][a-z0-9+.-]*://[^/]+)", url, re.IGNORECASE)
    return m.group(1) if m else None


@dataclass
class AXEvent:
    kind: str  # app | window | focus | click | value | selection | menu | tree
    ts: int  # ms since epoch
    bundle_id: str
    app: str
    pid: int
    node: Node | None = None
    notification: str | None = None
    cursor: tuple[int, int] | None = None
    tree: list[dict] | None = None
    id: str = field(default_factory=lambda: f"ax-{uuid4().hex[:10]}")

    @property
    def app_class(self) -> str:
        return APP_CLASS.get(self.bundle_id, "other")

    def wire(self) -> dict:
        d: dict[str, Any] = {
            "id": self.id,
            "ts": self.ts,
            "kind": self.kind,
            "app": {"bundleId": self.bundle_id, "name": self.app, "appClass": self.app_class},
        }
        if self.node:
            d["element"] = self.node.wire()
        if self.notification:
            d["notification"] = self.notification
        if self.cursor:
            d["cursor"] = {"x": self.cursor[0], "y": self.cursor[1]}
        if self.tree is not None:
            d["tree"] = self.tree
        return d


KIND_TO_OBS = {
    "click": "click",
    "focus": "focus",
    "value": "text_commit",
    "selection": "selection",
    "menu": "click",
    "app": "focus",
    "window": "navigate",
}


def to_observation(ev: AXEvent, session_id: str) -> Observation | None:
    """An AX event in the sensor contract, so the miner can read it (opt in: AX_FEED_MINER).
    Trees carry no step, and secure elements none at all."""
    kind = KIND_TO_OBS.get(ev.kind)
    node = ev.node
    if kind is None or (node and node.secure):
        return None
    target = None
    if node:
        hints = {"ax_path": node.path, "ax_id": node.identifier, "ax_subrole": node.subrole}
        target = Target(
            role="menuitem" if ev.kind == "menu" else node.role,
            label=node.label,
            landmark=node.landmark,
            via="ax",
            hints={k: v for k, v in hints.items() if v},
        )
    return Observation(
        id=ev.id,
        ts=ev.ts,
        session_id=session_id,
        actor="human",
        kind=kind,  # type: ignore[arg-type]
        app=AppRef(bundle_id=ev.bundle_id, name=ev.app, app_class=ev.app_class),  # type: ignore[arg-type]
        context_id=f"ax-{ev.pid}-{hashlib.sha1((node.window or '').encode()).hexdigest()[:6]}"
        if node
        else f"ax-{ev.pid}",
        url=node.url if node else None,
        target=target,
        value_shape=node.value_shape if node and ev.kind == "value" else None,  # type: ignore[arg-type]
    )


# ---- backend (the Apple calls) ---------------------------------------------------------------


class Backend(Protocol):
    def trusted(self) -> bool: ...
    def front(self) -> tuple[str, str, int] | None: ...  # bundle id, name, pid
    def focused(self, pid: int) -> Node | None: ...
    def element_at(self, x: int, y: int) -> Node | None: ...
    def tree(self, pid: int) -> list[dict]: ...
    def mouse_down(self) -> bool: ...
    def cursor(self) -> tuple[int, int] | None: ...
    def watch(
        self, pid: int, bundle_id: str, on_notify: Callable[[str, Node | None], None]
    ) -> None: ...
    def unwatch(self) -> None: ...
    def pump(self, seconds: float) -> None: ...


def trusted(prompt: bool = False) -> bool:
    """Is this process allowed to use the Accessibility API? prompt=True shows the system dialog."""
    try:
        from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions

        if prompt:
            return bool(AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True}))
        return bool(AXIsProcessTrusted())
    except Exception:
        return False


class MacAX:
    """PyObjC calls into ApplicationServices (HIServices). All of it runs in the sensor thread."""

    def __init__(self, values: bool = False) -> None:
        import ApplicationServices as AS
        from CoreFoundation import (
            CFRunLoopAddSource,
            CFRunLoopGetCurrent,
            CFRunLoopRemoveSource,
            CFRunLoopRunInMode,
            kCFRunLoopDefaultMode,
        )

        self.AS = AS
        self._cf = (
            CFRunLoopAddSource,
            CFRunLoopGetCurrent,
            CFRunLoopRemoveSource,
            CFRunLoopRunInMode,
            kCFRunLoopDefaultMode,
        )
        self.values = values
        self._system = AS.AXUIElementCreateSystemWide()
        self._observer = None
        self._source = None
        self._callback = None
        self._apps: dict[int, Any] = {}
        self._bundles: dict[int, str] = {}

    # ---- attribute helpers
    def _get(self, el, attr):
        try:
            err, val = self.AS.AXUIElementCopyAttributeValue(el, attr, None)
        except Exception:
            return None
        return val if err == 0 else None

    def _app(self, pid: int):
        app = self._apps.get(pid)
        if app is None:
            app = self.AS.AXUIElementCreateApplication(pid)
            with contextlib.suppress(Exception):
                self.AS.AXUIElementSetMessagingTimeout(app, AX_TIMEOUT_S)
            self._apps[pid] = app
        return app

    def _frame(self, el) -> list[int] | None:
        raw = self._get(el, "AXFrame")
        if raw is None:
            return None
        AS = self.AS
        with contextlib.suppress(Exception):
            kind = getattr(AS, "kAXValueTypeCGRect", None) or AS.kAXValueCGRectType
            ok, rect = AS.AXValueGetValue(raw, kind, None)
            if ok:
                return [
                    round(rect.origin.x),
                    round(rect.origin.y),
                    round(rect.size.width),
                    round(rect.size.height),
                ]
        return None

    def node(self, el, pid: int | None = None, with_path: bool = True) -> Node | None:
        if el is None:
            return None
        role_raw = self._get(el, "AXRole")
        subrole = self._get(el, "AXSubrole")
        role = normalize_role(role_raw)
        secure = subrole == "AXSecureTextField"
        label = None
        for attr in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp"):
            label = clean_label(self._get(el, attr))
            if label:
                break
        value = self._get(el, "AXValue")
        shape = length = shown = None
        if isinstance(value, str) and not secure:
            shape, length = value_shape(value), len(value)
            if not label and role in LABEL_FROM_VALUE:
                label = clean_label(value)
            if self.values and role not in LABEL_FROM_VALUE:
                shown = clean_label(value)
        if secure or (label == "[redacted]" and role in ("textfield", "textarea", "combobox")):
            secure, label, shape, length, shown = True, None, None, None, None
        ident = self._get(el, "AXIdentifier")
        node = Node(
            role=role,
            subrole=str(subrole) if subrole else None,
            label=label,
            identifier=str(ident) if isinstance(ident, str) and ident else None,
            role_description=self._get(el, "AXRoleDescription") or None,
            secure=secure,
            value_shape=shape,
            value_len=length,
            value=shown,
            frame=self._frame(el),
            pid=pid or self._pid_of(el),
        )
        if role == "window":
            node.window = label
            node.url = _doc_url(self._get(el, "AXDocument") or self._get(el, "AXURL"))
        elif with_path:
            self._fill_path(el, node)
        return node

    def _pid_of(self, el) -> int | None:
        with contextlib.suppress(Exception):
            err, pid = self.AS.AXUIElementGetPid(el, None)
            return int(pid) if err == 0 else None
        return None

    def _fill_path(self, el, node: Node) -> None:
        """Window by direct lookup (Electron nests 20+ groups); path = the labelled ancestors."""
        win = self._get(el, "AXWindow") or self._get(el, "AXTopLevelUIElement")
        if win is not None:
            node.window = clean_label(self._get(win, "AXTitle"))
            node.url = _doc_url(self._get(win, "AXDocument") or self._get(win, "AXURL"))
        path: list[str] = []
        landmark = None
        cur = self._get(el, "AXParent")
        for _ in range(PATH_DEPTH):
            if cur is None:
                break
            role = normalize_role(self._get(cur, "AXRole"))
            if role in ("window", "application"):
                break
            label = clean_label(self._get(cur, "AXTitle") or self._get(cur, "AXDescription"))
            if label:  # unlabelled wrappers (Electron's groups) say nothing
                path.append(f"{role}:{label}")
                if landmark is None and role in LANDMARK_ROLES:
                    landmark = label
            cur = self._get(cur, "AXParent")
        node.path = list(reversed(path))
        node.landmark = landmark or node.window

    # ---- Backend
    def trusted(self) -> bool:
        return trusted()

    def front(self):
        try:
            from AppKit import NSWorkspace

            app = NSWorkspace.sharedWorkspace().frontmostApplication()
            if app is None or not app.bundleIdentifier():
                return None
            return (
                str(app.bundleIdentifier()),
                str(app.localizedName() or ""),
                int(app.processIdentifier()),
            )
        except Exception:
            return None

    def focused(self, pid: int) -> Node | None:
        app = self._app(pid)
        el = self._get(app, "AXFocusedUIElement")
        if el is None:
            el = self._get(app, "AXFocusedWindow")
        return self.node(el, pid)

    def element_at(self, x: int, y: int) -> Node | None:
        try:
            err, el = self.AS.AXUIElementCopyElementAtPosition(
                self._system, float(x), float(y), None
            )
        except Exception:
            return None
        return self.node(el) if err == 0 and el is not None else None

    def tree(self, pid: int) -> list[dict]:
        app = self._app(pid)
        root = self._get(app, "AXFocusedWindow") or self._get(app, "AXMainWindow")
        if root is None:
            return []
        out: list[dict] = []
        queue = [(root, 0)]
        while queue and len(out) < TREE_NODES:
            el, depth = queue.pop(0)
            n = self.node(el, pid, with_path=False)
            if n is None:
                continue
            out.append(
                {
                    k: v
                    for k, v in {
                        "depth": depth,
                        "role": n.role,
                        "label": n.label,
                        "frame": n.frame,
                        "secure": n.secure or None,
                    }.items()
                    if v is not None
                }
            )
            if depth < TREE_DEPTH and not n.secure:
                kids = self._get(el, "AXChildren") or []
                queue.extend((k, depth + 1) for k in list(kids)[:TREE_FANOUT])
        return out

    def mouse_down(self) -> bool:
        try:
            import Quartz

            return bool(
                Quartz.CGEventSourceButtonState(
                    Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGMouseButtonLeft
                )
            )
        except Exception:
            return False

    def cursor(self) -> tuple[int, int] | None:
        try:
            import Quartz

            p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
            return round(p.x), round(p.y)
        except Exception:
            return None

    def watch(self, pid: int, bundle_id: str, on_notify) -> None:
        self.unwatch()
        AS = self.AS
        app = self._app(pid)
        self._bundles[pid] = bundle_id
        # What screen readers do: Chromium and Electron only build their web tree when asked.
        with contextlib.suppress(Exception):
            AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)
            if bundle_id.startswith(CHROMIUM):
                AS.AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface", True)

        import objc

        @objc.callbackFor(AS.AXObserverCreate)
        def callback(_observer, element, notification, _refcon):
            with contextlib.suppress(Exception):
                on_notify(str(notification), self.node(element, pid))

        self._callback = callback  # keep it alive
        err, observer = AS.AXObserverCreate(pid, callback, None)
        if err != 0 or observer is None:
            return
        for name in NOTIFICATIONS:
            with contextlib.suppress(Exception):
                AS.AXObserverAddNotification(observer, app, name, None)
        add, current, _remove, _run, mode = self._cf
        self._source = AS.AXObserverGetRunLoopSource(observer)
        add(current(), self._source, mode)
        self._observer = observer

    def unwatch(self) -> None:
        if self._observer is not None and self._source is not None:
            with contextlib.suppress(Exception):
                _add, current, remove, _run, mode = self._cf
                remove(current(), self._source, mode)
        self._observer = self._source = self._callback = None

    def pump(self, seconds: float) -> None:
        _add, _current, _remove, run, mode = self._cf
        run(mode, seconds, False)


def _doc_url(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if "://" in text else None


# ---- the sensor ------------------------------------------------------------------------------


class AXSensor:
    """Turns backend state and notifications into AXEvents. `step()` is one pass of the loop
    (tests call it directly); `start()` runs it in a daemon thread."""

    def __init__(
        self,
        emit: Callable[[AXEvent], None],
        backend: Backend | None = None,
        allowed: set[str] | str | None = "env",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.emit = emit
        self.backend = backend
        self.allowed = allowed_apps() if allowed == "env" else allowed
        self._clock = clock
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._front: tuple[str, str, int] | None = None
        self._in_scope = False
        self._down = False
        self._focus_sig: tuple | None = None
        self._window: str | None = None
        self._tree_for: set[tuple[int, str | None]] = set()
        self._value_at: dict[tuple, float] = {}
        self._next_front = 0.0
        self._next_focus = 0.0
        self.error: str | None = None
        self.counts: dict[str, int] = {}

    # ---- scope
    def in_scope(self, bundle_id: str) -> bool:
        return bundle_id not in PET_BUNDLE_IDS and not never_app(bundle_id)

    def _send(self, kind: str, node: Node | None = None, **kw) -> None:
        front = self._front
        if not front or not self._in_scope:
            return
        if node is not None and (never_url(node.url) or never_title(node.window)):
            return  # a password vault in a browser tab: no event, as for the vault apps
        if node is not None and node.secure:
            node = Node(
                role=node.role,
                subrole=node.subrole,
                secure=True,
                window=node.window,
                path=node.path[:1],
                pid=node.pid,
            )  # that a secure field was used, no more
        ev = AXEvent(
            kind=kind,
            ts=int(self._clock() * 1000),
            bundle_id=front[0],
            app=front[1],
            pid=front[2],
            node=node,
            **kw,
        )
        self.counts[kind] = self.counts.get(kind, 0) + 1
        with contextlib.suppress(Exception):
            self.emit(ev)

    # ---- loop
    def step(self) -> None:
        b = self.backend
        if b is None:
            return
        b.pump(POLL_S)  # AX notifications arrive here, and NSWorkspace only refreshes on a spin
        now = self._clock()
        if now >= self._next_front:
            self._next_front = now + FRONT_POLL_S
            self._check_front()
        if not self._in_scope or not self._front:
            self._down = b.mouse_down()  # no click on re-entry
            return
        down = b.mouse_down()
        if down and not self._down:
            self._click()
        self._down = down
        if now >= self._next_focus:
            self._next_focus = now + FOCUS_POLL_S
            self._check_focus(b.focused(self._front[2]))

    def _check_front(self) -> None:
        front = self.backend.front() if self.backend else None  # type: ignore[union-attr]
        if front == self._front:
            return
        self._front = front
        self._focus_sig = self._window = None
        scope = bool(front) and self.in_scope(front[0])  # type: ignore[index]
        if self.backend:
            self.backend.unwatch()
        self._in_scope = scope
        if scope and front:
            self._send("app")
            self.backend.watch(front[2], front[0], self._on_notify)  # type: ignore[union-attr]

    def _click(self) -> None:
        b = self.backend
        pos = b.cursor() if b else None
        if not (b and pos and self._front):
            return
        node = b.element_at(*pos)
        if node is None or (node.pid and node.pid != self._front[2]):
            return  # not the front app (menu bar extras, Dock, another window)
        self._send("click", node, cursor=pos)
        self._check_window(node)

    def _check_focus(self, node: Node | None) -> None:
        if node is None:
            return
        if node.sig() != self._focus_sig:
            self._focus_sig = node.sig()
            self._send("focus", node)
        self._check_window(node)

    def _check_window(self, node: Node) -> None:
        if node.window == self._window:
            return
        self._window = node.window
        self._send("window", node)
        if self._front and (self._front[2], node.window) not in self._tree_for:
            self._tree_for.add((self._front[2], node.window))
            tree = self.backend.tree(self._front[2]) if self.backend else []
            if tree:
                self._send("tree", node, tree=tree)

    def _on_notify(self, name: str, node: Node | None) -> None:
        kind = NOTIFICATIONS.get(name)
        if not kind or not self._front:
            return
        if kind in ("value", "selection") and node is not None:
            key, now = (kind, node.sig()), self._clock()
            if now - self._value_at.get(key, 0) < VALUE_DEBOUNCE_S:
                return
            self._value_at[key] = now
        if kind == "focus" and node is not None:
            if node.sig() == self._focus_sig:
                return
            self._focus_sig = node.sig()
        if kind == "window" and node is not None:
            if node.window == self._window:
                return
            self._check_window(node)
            return
        self._send(kind, node, notification=name)

    # ---- thread
    def start(self) -> bool:
        """Start the sensor thread. False (and `error` set) when it cannot run."""
        if not ENABLED:
            self.error = "AX_SENSOR=off"
            return False
        if self.backend is None:
            try:
                self.backend = MacAX(values=VALUES)
            except Exception as err:  # not macOS, or PyObjC missing
                self.error = f"no Accessibility API ({err!r})"
                return False
        if not self.backend.trusted():
            self.error = (
                "no Accessibility permission for this process (System Settings → "
                "Privacy & Security → Accessibility)"
            )
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="ax-sensor", daemon=True)
        self._thread.start()
        return True

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as err:
                self.error = repr(err)
        with contextlib.suppress(Exception):
            if self.backend:
                self.backend.unwatch()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.0)
            self._thread = None
