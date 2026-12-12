"""Scoped 2-tier desktop & browser observer (PLAN_Reconciled_V2 §2, §5, §7, §8 T0007).

Implements `SensorImpl(scope, emit, session_id)` with:
- Browser enricher via Playwright `connect_over_cdp('http://127.0.0.1:9222')` injecting one
  site-agnostic DOM observer (`click`, `text_commit`, `paste`, `navigate`, `submit`, `outcome`)
  on every http(s)/file page except the vaults in `sensor/deny.py` (no allowlist since 2026-12-12).
- Excel enricher polling Microsoft Excel every ~400 ms while the scoped workbook is frontmost
  (`selection`, `copy` via `NSPasteboard.changeCount`, `text_commit` via snapshot diff).
- Focus watcher via `NSWorkspace` emitting `focus` for every app except `sensor/deny.py`.
- Privacy redaction (passwords, credit-card autocomplete, emails) and HMAC `clip_hash`.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import inspect
import json
import re
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from playwright.async_api import Browser, BrowserContext, Frame, Page, Playwright, async_playwright

from sensor.deny import NEVER_HOSTS, never_app, never_url
from sensor.excel import ExcelLiveState, poll_excel_live
from sensor.notes import NOTES_APP, NOTES_BUNDLE_ID, NotesSource, is_notes_source, match_clip
from sensor.pdf import PDF_APP, PREVIEW_BUNDLE_ID, PdfSource, is_pdf_source  # T0024
from sensor.pdf import match_clip as match_pdf_clip  # T0024
from sensor.schema import AppRef, Observation, ObsKind, Scope, SourceSnapshot, Target

CHROME_APP = AppRef(
    bundle_id="com.google.Chrome",
    name="Google Chrome",
    app_class="browser",
)
EXCEL_APP = AppRef(
    bundle_id="com.microsoft.Excel",
    name="Microsoft Excel",
    app_class="spreadsheet",
)

BROWSER_BUNDLE_IDS = {
    "com.google.Chrome",
    "com.google.Chrome.canary",
    "org.chromium.Chromium",
}
EXCEL_BUNDLE_IDS = {"com.microsoft.Excel"}
EXCEL_LATE_COPY_S = 2.0  # a copy seen this soon after leaving Excel still counts

_PROCESS_HMAC_SECRET = secrets.token_bytes(32)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_FULL_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_URL_RE = re.compile(r"^(?:https?://|mailto:|www\.)\S+$", re.IGNORECASE)
_NUMBER_RE = re.compile(r"^[+-]?[$€£]?\s*\d+(?:[.,\s]\d+)*\s*%?$")

_NAME_PARTICLES = {"von", "van", "de", "del", "della", "la", "le", "da", "di", "al", "bin", "der"}
_NON_NAME_WORDS = {
    "hi",
    "hey",
    "hello",
    "dear",
    "sent",
    "send",
    "done",
    "open",
    "close",
    "save",
    "next",
    "back",
    "skip",
    "cancel",
    "submit",
    "search",
    "message",
    "profile",
    "status",
    "pending",
    "verified",
    "failed",
    "yes",
    "no",
    "true",
    "false",
    "gmbh",
    "inc",
    "llc",
    "ltd",
    "corp",
    "ag",
    "ug",
    "plc",
    "company",
}

ValueShape = Literal["name", "email", "url", "number", "text"]


def derive_session_key(session_id: str) -> bytes:
    """Derive a session-scoped 256-bit HMAC key using per-process random entropy."""
    return hmac.new(_PROCESS_HMAC_SECRET, session_id.encode("utf-8"), hashlib.sha256).digest()


def normalize_clip_text(text: str | None) -> str:
    """Normalize clipboard/paste text (strips Excel's trailing CR/LF on single-cell copy)."""
    if not text:
        return ""
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def compute_clip_hash(session_key: bytes, text: str | None) -> str | None:
    """Compute session-keyed HMAC digest linking `copy` -> `paste`, or `None` if empty."""
    normalized = normalize_clip_text(text)
    if not normalized:
        return None
    return hmac.new(session_key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def infer_value_shape(text: str | None) -> ValueShape | None:
    """Classify value shape into `name | email | url | number | text` (or `None` if empty)."""
    if text is None:
        return None
    s = text.strip()
    if not s:
        return None
    if _FULL_EMAIL_RE.match(s):
        return "email"
    if _URL_RE.match(s):
        return "url"
    if _NUMBER_RE.match(s):
        return "number"
    if _looks_like_person_name(s):
        return "name"
    return "text"


def _looks_like_person_name(s: str) -> bool:
    if len(s) > 60 or "\n" in s or any(ch.isdigit() for ch in s):
        return False
    if any(ch in s for ch in (",", "!", "?", ":", ";", "/", "@", "(", ")", "[", "]", "{", "}")):
        return False
    words = s.split()
    if not (2 <= len(words) <= 4):
        return False
    capitalized_count = 0
    for idx, word in enumerate(words):
        lower = word.lower().rstrip(".")
        if lower in _NON_NAME_WORDS:
            return False
        if idx > 0 and lower in _NAME_PARTICLES:
            continue
        cleaned = word.replace("-", "").replace("'", "").replace("\u2019", "").rstrip(".")
        if not cleaned or not cleaned.isalpha():
            return False
        if not word[0].isupper():
            return False
        capitalized_count += 1
    return capitalized_count >= 2


def redact_text(
    text: str | None,
    *,
    sensitive: bool = False,
    keep_email: bool = False,
    max_len: int = 200,
) -> str | None:
    """Redact passwords/sensitive fields and email-like strings before storage."""
    if sensitive:
        return "[REDACTED]"
    if text is None:
        return None
    out = text.replace("\r\n", "\n").replace("\r", "\n")
    if not keep_email:
        out = _EMAIL_RE.sub("[EMAIL]", out)
    if len(out) > max_len:
        out = out[:max_len]
    return out


def normalize_origin(url_or_origin: str) -> str:
    """Normalize an origin string (e.g. `'http://127.0.0.1:8790/'` -> `'http://127.0.0.1:8790'`)."""
    raw = (url_or_origin or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme in ("http", "https") and parts.netloc:
        return f"{scheme}://{parts.netloc.lower()}"
    if scheme == "file":
        return raw.rstrip("/").lower()
    return raw.rstrip("/").lower()


def is_url_in_scope(url: str | None, allowed_origins: list[str] | None = None) -> bool:
    """Return `True` for any http(s)/file URL, except the vaults in `sensor/deny.py`."""
    if not url or never_url(url):
        return False
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme in ("http", "https") and parts.netloc:
        return True
    return scheme == "file"


def get_frontmost_app() -> tuple[str, str] | None:
    """Return `(bundle_id, localized_name)` of the macOS frontmost app via `NSWorkspace`."""
    try:
        from AppKit import NSWorkspace  # type: ignore[import-untyped]
        from CoreFoundation import (  # type: ignore[import-untyped]
            CFRunLoopRunInMode,
            kCFRunLoopDefaultMode,
        )

        CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.0, False)
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return None
        bundle_id = str(app.bundleIdentifier() or "")
        name = str(app.localizedName() or bundle_id)
        return (bundle_id, name) if bundle_id else None
    except Exception:
        return None


def get_pasteboard_change_count() -> int:
    """Read `NSPasteboard.generalPasteboard().changeCount()` via PyObjC AppKit."""
    try:
        from AppKit import NSPasteboard  # type: ignore[import-untyped]

        return int(NSPasteboard.generalPasteboard().changeCount())
    except Exception:
        return 0


def read_pasteboard_text() -> str | None:
    """Read plain text from `NSPasteboard.generalPasteboard()`."""
    try:
        from AppKit import NSPasteboard, NSPasteboardTypeString  # type: ignore[import-untyped]

        val = NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
        return str(val) if val is not None else None
    except Exception:
        return None


def build_dom_observer_script(binding_name: str, allowed_origins: list[str]) -> str:
    """Build the single site-agnostic DOM observer script injected into allowlisted pages."""
    norm_origins = [normalize_origin(o) for o in allowed_origins if normalize_origin(o)]
    origins_json = json.dumps(norm_origins)
    binding_json = json.dumps(binding_name)

    return f"""
(() => {{
  const BINDING = {binding_json};
  window.__petAllowedOrigins = {origins_json};
  window.__petActiveEmit = (payload) => {{
    const fn = window[BINDING];
    if (typeof fn === 'function') {{
      try {{ fn(payload); }} catch (_err) {{}}
    }}
  }};

  if (window.__petObserverInstalled) {{
    return;
  }}
  window.__petObserverInstalled = true;

  function isAllowedOrigin() {{
    const href = String(window.location.href || '').toLowerCase();
    const host = String(window.location.hostname || '').toLowerCase();
    const never = {json.dumps(list(NEVER_HOSTS))};  // sensor/deny.py
    if (never.some((h) => host === h || host.endsWith('.' + h))) return false;
    return href.startsWith('http://') || href.startsWith('https://') || href.startsWith('file://');
  }}

  function emit(payload) {{
    if (!isAllowedOrigin()) return;
    if (typeof window.__petActiveEmit === 'function') {{
      window.__petActiveEmit({{
        ...payload,
        url: String(window.location.href || ''),
      }});
    }}
  }}

  function cssEscape(val) {{
    if (window.CSS && typeof window.CSS.escape === 'function') {{
      return window.CSS.escape(val);
    }}
    return String(val).replace(/["\\\\#.:\\[\\]()>+~*]/g, '\\\\$&');
  }}

  function cleanText(raw, maxLen) {{
    const s = String(raw || '').replace(/\\s+/g, ' ').trim();
    if (!s) return null;
    return s.length > maxLen ? s.slice(0, maxLen) : s;
  }}

  function isSensitiveField(el) {{
    if (!el || el.nodeType !== 1) return false;
    const tag = (el.tagName || '').toUpperCase();
    const type = String(el.getAttribute('type') || el.type || '').toLowerCase();
    if (tag === 'INPUT' && type === 'password') return true;
    const ac = String(el.getAttribute('autocomplete') || '').toLowerCase();
    if (ac.startsWith('cc-') || ac.includes('password') || ac === 'one-time-code') return true;
    const attrs = [
      el.getAttribute('name'),
      el.getAttribute('id'),
      el.getAttribute('aria-label'),
      el.getAttribute('placeholder'),
      el.getAttribute('data-testid'),
    ].filter(Boolean).join(' ');
    return /\\b(password|passwd|passcode|secret|api[-_]?key|cvv|cvc)\\b/i.test(attrs);
  }}

  function isTextControl(el) {{
    if (!el || el.nodeType !== 1) return false;
    const tag = (el.tagName || '').toUpperCase();
    if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
    if (el.isContentEditable) return true;
    if (tag === 'INPUT') {{
      const type = String(el.getAttribute('type') || 'text').toLowerCase();
      const nonText = ['button', 'submit', 'reset', 'checkbox', 'radio', 'file', 'image', 'hidden'];
      return !nonText.includes(type);
    }}
    return false;
  }}

  function readControlValue(el) {{
    if (!el || el.nodeType !== 1) return '';
    const tag = (el.tagName || '').toUpperCase();
    if (tag === 'SELECT') {{
      const opt = el.selectedOptions && el.selectedOptions[0];
      return opt ? String(opt.text || el.value || '') : String(el.value || '');
    }}
    if (el.isContentEditable) {{
      return String(el.innerText || el.textContent || '');
    }}
    return String(el.value != null ? el.value : '');
  }}

  function resolveInteractive(raw) {{
    if (!raw || raw.nodeType !== 1) return document.body;
    const hit = raw.closest(
      'button, a[href], input, textarea, select, summary, ' +
      '[role="button"], [role="link"], [role="tab"], [role="menuitem"], ' +
      '[role="option"], [role="listitem"], [role="checkbox"], [role="radio"], ' +
      '[role="textbox"], [role="searchbox"], [role="combobox"], [contenteditable="true"]'
    );
    if (hit) return hit;
    if (raw.hasAttribute('data-testid')) return raw;
    if (raw.parentElement && raw.parentElement.hasAttribute('data-testid') &&
        raw.parentElement !== document.body) {{
      return raw.parentElement;
    }}
    return raw;
  }}

  function getRole(el) {{
    if (!el || el.nodeType !== 1) return 'other';
    const aria = String(el.getAttribute('role') || '').trim().toLowerCase();
    if (aria) {{
      if (aria === 'textbox' || aria === 'searchbox') return 'textfield';
      if (aria === 'menuitem') return 'button';
      if (aria === 'option') return 'listitem';
      if (['gridcell', 'columnheader', 'rowheader'].includes(aria)) return 'cell';
      return aria;
    }}
    const tag = (el.tagName || '').toUpperCase();
    if (tag === 'BUTTON' || tag === 'SUMMARY') return 'button';
    if (tag === 'A' && el.hasAttribute('href')) return 'link';
    if (tag === 'TEXTAREA') return 'textfield';
    if (tag === 'INPUT') {{
      const type = String(el.getAttribute('type') || 'text').toLowerCase();
      if (['button', 'submit', 'reset', 'image'].includes(type)) return 'button';
      if (type === 'checkbox' || type === 'radio') return type;
      return 'textfield';
    }}
    if (tag === 'SELECT') return 'combobox';
    if (tag === 'LI') return 'listitem';
    if (tag === 'TD' || tag === 'TH') return 'cell';
    if (tag === 'FORM') return 'form';
    if (el.isContentEditable) return 'textfield';
    return 'other';
  }}

  function getAccessibleLabel(el) {{
    if (!el || el.nodeType !== 1) return null;
    const ariaLabel = cleanText(el.getAttribute('aria-label'), 80);
    if (ariaLabel) return ariaLabel;

    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {{
      const parts = labelledBy.split(/\\s+/)
        .map((id) => document.getElementById(id))
        .filter(Boolean)
        .map((n) => n.textContent || '');
      const joined = cleanText(parts.join(' '), 80);
      if (joined) return joined;
    }}

    if (el.labels && el.labels.length) {{
      const lbl = cleanText(Array.from(el.labels).map((n) => n.textContent || '').join(' '), 80);
      if (lbl) return lbl;
    }}
    if (el.id) {{
      const forLbl = document.querySelector('label[for="' + cssEscape(el.id) + '"]');
      if (forLbl) {{
        const lbl = cleanText(forLbl.textContent, 80);
        if (lbl) return lbl;
      }}
    }}

    const tag = (el.tagName || '').toUpperCase();
    const type = String(el.getAttribute('type') || '').toLowerCase();
    if (tag === 'INPUT' && ['submit', 'button', 'reset'].includes(type)) {{
      const valLbl = cleanText(el.value, 80);
      if (valLbl) return valLbl;
    }}

    for (const attr of ['placeholder', 'title', 'alt']) {{
      const v = cleanText(el.getAttribute(attr), 80);
      if (v) return v;
    }}

    if (!['INPUT', 'TEXTAREA', 'SELECT'].includes(tag) && !el.isContentEditable) {{
      const txt = cleanText(el.innerText || el.textContent, 80);
      if (txt) return txt;
    }}

    return cleanText(el.getAttribute('name') || el.getAttribute('data-testid'), 80);
  }}

  function getLandmark(el) {{
    const landmarkTags = new Set([
      'DIALOG', 'FORM', 'NAV', 'MAIN', 'ASIDE', 'HEADER', 'FOOTER', 'SECTION'
    ]);
    const landmarkRoles = new Set([
      'dialog', 'alertdialog', 'form', 'search', 'navigation', 'main', 'region', 'complementary'
    ]);
    let cur = el ? el.parentElement : null;
    while (cur && cur !== document.body && cur !== document.documentElement) {{
      const tag = (cur.tagName || '').toUpperCase();
      const role = String(cur.getAttribute('role') || '').trim().toLowerCase();
      if (landmarkTags.has(tag) || landmarkRoles.has(role)) {{
        const kind = role || tag.toLowerCase();
        let name = cleanText(cur.getAttribute('aria-label'), 60);
        if (!name) {{
          const heading = cur.querySelector('h1, h2, h3, legend');
          if (heading) name = cleanText(heading.textContent, 60);
        }}
        if (!name) {{
          name = cleanText(cur.getAttribute('data-testid') || cur.getAttribute('id'), 60);
        }}
        return name ? cleanText(kind + ':' + name, 80) : kind;
      }}
      cur = cur.parentElement;
    }}
    return null;
  }}

  function buildSelector(el) {{
    if (!el || el.nodeType !== 1) return 'body';
    const testid = el.getAttribute('data-testid');
    if (testid) return '[data-testid="' + cssEscape(testid) + '"]';
    if (el.id) return '#' + cssEscape(el.id);
    const tag = (el.tagName || 'div').toLowerCase();
    const name = el.getAttribute('name');
    if (name) return tag + '[name="' + cssEscape(name) + '"]';

    const parts = [];
    let cur = el;
    let depth = 0;
    while (cur && cur.nodeType === 1 && cur !== document.body && depth < 3) {{
      const cTag = (cur.tagName || 'div').toLowerCase();
      const cTestId = cur.getAttribute('data-testid');
      if (cTestId) {{
        parts.unshift('[data-testid="' + cssEscape(cTestId) + '"]');
        break;
      }}
      if (cur.id) {{
        parts.unshift('#' + cssEscape(cur.id));
        break;
      }}
      let nth = 1;
      let sib = cur.previousElementSibling;
      while (sib) {{
        if (sib.tagName === cur.tagName) nth += 1;
        sib = sib.previousElementSibling;
      }}
      parts.unshift(cTag + ':nth-of-type(' + nth + ')');
      cur = cur.parentElement;
      depth += 1;
    }}
    return parts.join(' > ') || tag;
  }}

  function extractTarget(el) {{
    const testid = el && el.nodeType === 1 ? (el.getAttribute('data-testid') || null) : null;
    const selector = buildSelector(el);
    const hints = testid ? {{ testid, selector }} : {{ selector }};
    return {{
      role: getRole(el),
      label: getAccessibleLabel(el),
      landmark: getLandmark(el),
      hints,
      via: 'dom',
    }};
  }}

  const committedValues = new WeakMap();
  const seenOutcomes = new WeakSet();
  let pendingSubmitUntil = 0;

  function isElementVisible(node) {{
    if (!node || node.nodeType !== 1 || !node.isConnected) return false;
    if (node.hasAttribute('hidden')) return false;
    const st = window.getComputedStyle ? window.getComputedStyle(node) : null;
    if (st && (st.display === 'none' || st.visibility === 'hidden')) return false;
    return true;
  }}

  function snapshotExistingOutcomes() {{
    document.querySelectorAll('[data-testid="msg-sent"]').forEach((node) => {{
      if (isElementVisible(node)) seenOutcomes.add(node);
    }});
  }}

  function armOutcomeCheck() {{
    snapshotExistingOutcomes();
    pendingSubmitUntil = Date.now() + 15000;
  }}

  function checkOutcomeNodes() {{
    if (Date.now() > pendingSubmitUntil) return;
    const nodes = document.querySelectorAll('[data-testid="msg-sent"]');
    for (const node of nodes) {{
      if (!isElementVisible(node) || seenOutcomes.has(node)) continue;
      seenOutcomes.add(node);
      pendingSubmitUntil = 0;
      // Sync any programmatically cleared inputs (e.g. compose box reset after send)
      document.querySelectorAll('input, textarea').forEach((inp) => {{
        if (committedValues.has(inp) && readControlValue(inp) === '') {{
          committedValues.set(inp, '');
        }}
      }});
      const rawTxt = cleanText(node.innerText || node.textContent, 120);
      const evidence = rawTxt
        ? 'data-testid="msg-sent": ' + rawTxt
        : 'data-testid="msg-sent"';
      emit({{
        kind: 'outcome',
        target: extractTarget(node),
        text: evidence,
        evidence,
      }});
      break;
    }}
  }}

  function commitFieldValue(el) {{
    if (!isTextControl(el)) return;
    const val = readControlValue(el);
    const hasPrev = committedValues.has(el);
    const prev = committedValues.get(el);
    if (!hasPrev && val === '') return;
    if (hasPrev && prev === val) return;
    if (val === '' && Date.now() <= pendingSubmitUntil) {{
      committedValues.set(el, '');
      return;
    }}
    committedValues.set(el, val);
    const sensitive = isSensitiveField(el);
    emit({{
      kind: 'text_commit',
      target: extractTarget(el),
      text: sensitive ? '[REDACTED]' : val,
      sensitive,
    }});
  }}

  document.addEventListener('focusin', (e) => {{
    const el = e.target;
    if (isTextControl(el) && !committedValues.has(el)) {{
      committedValues.set(el, readControlValue(el));
    }}
  }}, true);

  document.addEventListener('change', (e) => {{
    commitFieldValue(e.target);
  }}, true);

  document.addEventListener('focusout', (e) => {{
    commitFieldValue(e.target);
  }}, true);

  document.addEventListener('blur', (e) => {{
    if (e.target && e.target !== window && e.target !== document) {{
      commitFieldValue(e.target);
    }}
  }}, true);

  document.addEventListener('click', (e) => {{
    const el = resolveInteractive(e.target);
    const target = extractTarget(el);
    const hintStr = ((target.label || '') + ' ' + (target.hints?.testid || '')).toLowerCase();
    if (/\\b(send|submit)\\b/.test(hintStr)) {{
      const active = document.activeElement;
      if (active && active !== el && isTextControl(active)) {{
        commitFieldValue(active);
      }}
      armOutcomeCheck();
    }}
    emit({{
      kind: 'click',
      target,
    }});
  }}, true);

  document.addEventListener('paste', (e) => {{
    const el = resolveInteractive(e.target);
    const sensitive = isSensitiveField(el);
    const pasted = (!sensitive && e.clipboardData)
      ? String(e.clipboardData.getData('text/plain') || '')
      : '';
    emit({{
      kind: 'paste',
      target: extractTarget(el),
      text: sensitive ? '[REDACTED]' : pasted,
      pastedText: sensitive ? '' : pasted,
      sensitive,
    }});
  }}, true);

  document.addEventListener('submit', (e) => {{
    const form = e.target && e.target.nodeType === 1 ? e.target : document.body;
    const active = document.activeElement;
    if (active && form.contains && form.contains(active)) {{
      commitFieldValue(active);
    }}
    armOutcomeCheck();
    emit({{
      kind: 'submit',
      target: extractTarget(form),
    }});
  }}, true);

  function attachMutationObserver() {{
    const root = document.documentElement || document.body;
    if (!root) {{
      window.addEventListener('DOMContentLoaded', attachMutationObserver, {{ once: true }});
      return;
    }}
    snapshotExistingOutcomes();
    const mo = new MutationObserver(() => {{
      checkOutcomeNodes();
    }});
    mo.observe(root, {{
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['data-testid', 'hidden', 'style', 'class'],
    }});
  }}
  attachMutationObserver();

  function notifySpaNavigate() {{
    emit({{ kind: 'navigate' }});
  }}

  for (const method of ['pushState', 'replaceState']) {{
    const orig = history[method];
    if (typeof orig === 'function') {{
      history[method] = function(...args) {{
        const before = window.location.href;
        const ret = orig.apply(this, args);
        if (window.location.href !== before) {{
          notifySpaNavigate();
        }}
        return ret;
      }};
    }}
  }}
  window.addEventListener('popstate', notifySpaNavigate);
  window.addEventListener('hashchange', notifySpaNavigate);
}})();
"""


def map_dom_payload_to_observation(
    payload: dict[str, Any],
    *,
    scope: Scope,
    session_id: str,
    session_key: bytes,
    context_id: str,
    actor: Literal["human", "agent"] = "human",
    clipboard_text: str | None = None,
    obs_id: str | None = None,
    ts: int | None = None,
) -> Observation | None:
    """Pure mapper converting a raw DOM binding payload into a redacted `Observation`."""
    url = str(payload.get("url") or "")
    if not is_url_in_scope(url, scope.origins):
        return None

    raw_kind = str(payload.get("kind") or "")
    allowed_kinds: set[str] = {"click", "text_commit", "paste", "navigate", "submit", "outcome"}
    if raw_kind not in allowed_kinds:
        return None
    kind: ObsKind = raw_kind  # type: ignore[assignment]

    sensitive = bool(payload.get("sensitive", False))

    target: Target | None = None
    raw_target = payload.get("target")
    if isinstance(raw_target, dict):
        raw_label = raw_target.get("label")
        label = redact_text(str(raw_label), max_len=80) if raw_label is not None else None
        raw_landmark = raw_target.get("landmark")
        landmark = redact_text(str(raw_landmark), max_len=80) if raw_landmark else None
        raw_hints = raw_target.get("hints")
        hints = (
            {k: v for k, v in raw_hints.items() if v is not None} or None
            if isinstance(raw_hints, dict)
            else None
        )
        target = Target(
            role=str(raw_target.get("role") or "other"),
            label=label,
            landmark=landmark,
            hints=hints,
            via="dom",
        )

    text: str | None = None
    clip_hash: str | None = None
    value_shape: ValueShape | None = None
    key: str | None = None
    outcome: dict[str, Any] | None = None

    if kind == "paste":
        key = "Cmd+V"
        if sensitive:
            text = "[REDACTED]"
        else:
            pasted_from_event = str(payload.get("pastedText") or payload.get("text") or "")
            source_for_hash = clipboard_text if clipboard_text else pasted_from_event
            clip_hash = compute_clip_hash(session_key, source_for_hash)
            display_raw = pasted_from_event or clipboard_text or ""
            value_shape = infer_value_shape(display_raw)
            text = redact_text(display_raw) if display_raw else None
    elif kind == "text_commit":
        if sensitive:
            text = "[REDACTED]"
        else:
            raw_val = payload.get("text")
            raw_str = "" if raw_val is None else str(raw_val)
            value_shape = infer_value_shape(raw_str)
            text = redact_text(raw_str)
    elif kind == "outcome":
        raw_ev = str(payload.get("evidence") or payload.get("text") or 'data-testid="msg-sent"')
        redacted_ev = redact_text(raw_ev, max_len=160) or 'data-testid="msg-sent"'
        text = redacted_ev
        outcome = {
            "state": "verified",
            "evidence": redacted_ev,
        }

    return Observation(
        id=obs_id or f"obs-{uuid4().hex[:12]}",
        ts=ts if ts is not None else int(time.time() * 1000),
        session_id=session_id,
        actor=actor,
        kind=kind,
        app=CHROME_APP,
        context_id=context_id,
        url=url,
        target=target,
        text=text,
        clip_hash=clip_hash,
        value_shape=value_shape,
        key=key,
        outcome=outcome,
    )


def diff_excel_snapshots(
    prev_snap: SourceSnapshot,
    curr_snap: SourceSnapshot,
    *,
    workbook_name: str,
    sheet_name: str,
    session_id: str,
    actor: Literal["human", "agent"],
) -> list[Observation]:
    """Emit `text_commit` observations for cells modified between two `SourceSnapshot`s."""
    if prev_snap.source_id != curr_snap.source_id or prev_snap.revision == curr_snap.revision:
        return []

    out: list[Observation] = []
    prev_by_row = {rec.row: rec for rec in prev_snap.records}
    curr_by_row = {rec.row: rec for rec in curr_snap.records}

    for row_num, rec in curr_by_row.items():
        old_rec = prev_by_row.get(row_num)
        for field_name, new_val in rec.fields.items():
            old_val = old_rec.fields.get(field_name, "") if old_rec is not None else ""
            if new_val != old_val:
                out.append(
                    Observation(
                        id=f"obs-{uuid4().hex[:12]}",
                        ts=int(time.time() * 1000),
                        session_id=session_id,
                        actor=actor,
                        kind="text_commit",
                        app=EXCEL_APP,
                        context_id=curr_snap.source_id,
                        doc_ref=workbook_name,
                        target=Target(
                            role="cell",
                            label=field_name[:80],
                            landmark=sheet_name[:80] if sheet_name else None,
                            hints={"field": field_name, "row": row_num},
                            via="app",
                        ),
                        text=redact_text(new_val),
                        value_shape=infer_value_shape(new_val),
                        record_ref={
                            "source_id": curr_snap.source_id,
                            "record_id": rec.id,
                            "field": field_name,
                            "row": row_num,
                        },
                    )
                )

    for row_num, old_rec in prev_by_row.items():
        if row_num in curr_by_row:
            continue
        for field_name, old_val in old_rec.fields.items():
            if old_val:
                out.append(
                    Observation(
                        id=f"obs-{uuid4().hex[:12]}",
                        ts=int(time.time() * 1000),
                        session_id=session_id,
                        actor=actor,
                        kind="text_commit",
                        app=EXCEL_APP,
                        context_id=curr_snap.source_id,
                        doc_ref=workbook_name,
                        target=Target(
                            role="cell",
                            label=field_name[:80],
                            landmark=sheet_name[:80] if sheet_name else None,
                            hints={"field": field_name, "row": row_num},
                            via="app",
                        ),
                        text="",
                        value_shape=None,
                        record_ref={
                            "source_id": curr_snap.source_id,
                            "record_id": old_rec.id,
                            "field": field_name,
                            "row": row_num,
                        },
                    )
                )
    return out


class SensorImpl:
    """Runtime observer bridging Chrome CDP, Excel AppleScript + NSPasteboard, and NSWorkspace."""

    def __init__(
        self,
        scope: Scope,
        emit: Callable[[Observation], Any],
        session_id: str,
        *,
        cdp_url: str = "http://127.0.0.1:9222",
        poll_interval: float = 0.4,
        focus_interval: float = 0.25,
        session_key: bytes | None = None,
        clipboard_reader: Callable[[], str | None] | None = None,
        frontmost_provider: Callable[[], tuple[str, str] | None] | None = None,
        pasteboard_count_provider: Callable[[], int] | None = None,
        excel_poller: Callable[[], ExcelLiveState | None] | None = None,
    ) -> None:
        self.scope = scope
        self._emit_cb = emit
        self.session_id = session_id
        self._cdp_url = cdp_url
        self._poll_interval = poll_interval
        self._focus_interval = focus_interval
        self._session_key = session_key or derive_session_key(session_id)

        self._custom_clipboard_reader = clipboard_reader
        self._frontmost_provider = frontmost_provider or get_frontmost_app
        self._pasteboard_count_provider = pasteboard_count_provider or get_pasteboard_change_count
        self._excel_poller = excel_poller

        self._agent_active = False
        self._running = False
        self._binding_name = f"__pet_emit_{uuid4().hex[:8]}"

        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._attached_pages: set[Page] = set()
        self._attached_contexts: set[BrowserContext] = set()
        self._page_context_ids: dict[Page, str] = {}
        self._next_tab_index = 1
        self._last_nav: dict[str, tuple[str, int]] = {}

        self._tasks: list[asyncio.Task[None]] = []
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._frontmost_bundle_id: str | None = None
        self._baseline_pb_count = 0
        # last poll that saw the scoped workbook in front: (state, monotonic time). A Cmd+C
        # followed by a quick switch to Chrome lands after that poll, with Chrome in front.
        # (state, monotonic time, wall ms when that poll read the pasteboard)
        self._last_excel_front: tuple[ExcelLiveState, float, int] | None = None
        self._last_pb_count = 0
        self._prev_excel_snapshot: SourceSnapshot | None = None
        self._last_excel_selection: tuple[str, int, int] | None = None

    @property
    def session_key(self) -> bytes:
        return self._session_key

    @property
    def actor(self) -> Literal["human", "agent"]:
        return "agent" if self._agent_active else "human"

    def set_agent_active(self, active: bool) -> None:
        """Mark subsequent observations with `actor='agent'` (`True`) or `actor='human'`."""
        self._agent_active = bool(active)

    def _spawn_bg(self, coro: Any) -> None:
        task: asyncio.Task[Any] = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    def _emit(self, obs: Observation) -> None:
        if not self._running:
            return
        res = self._emit_cb(obs)
        if inspect.isawaitable(res):
            self._spawn_bg(res)

    def _read_session_clipboard(self) -> str | None:
        """Read system clipboard only if an explicit reader was given or clipboard changed live."""
        if self._custom_clipboard_reader is not None:
            return self._custom_clipboard_reader()
        if self._pasteboard_count_provider() == self._baseline_pb_count:
            return None
        return read_pasteboard_text()

    def _allowlisted_app_ref(self, bundle_id: str, app_name: str) -> AppRef | None:
        if never_app(bundle_id):  # password managers: no event, not even the name
            return None
        if bundle_id in BROWSER_BUNDLE_IDS:
            return AppRef(
                bundle_id=bundle_id,
                name=app_name or "Google Chrome",
                app_class="browser",
            )
        if bundle_id == NOTES_BUNDLE_ID:  # T0018
            return NOTES_APP
        if bundle_id == PREVIEW_BUNDLE_ID:  # T0024
            return PDF_APP
        if bundle_id in EXCEL_BUNDLE_IDS:
            return AppRef(
                bundle_id=bundle_id,
                name=app_name or "Microsoft Excel",
                app_class="spreadsheet",
            )
        return AppRef(
            bundle_id=bundle_id,
            name=app_name or bundle_id,
            app_class="other",
        )

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._baseline_pb_count = self._pasteboard_count_provider()
        self._last_pb_count = self._baseline_pb_count

        await self._try_connect_browser()
        self._tasks.append(asyncio.create_task(self._browser_maintain_loop()))

        self._tasks.append(asyncio.create_task(self._focus_loop()))
        if is_notes_source(self.scope.workbook):  # T0018: Apple Notes folder as the source
            self._tasks.append(asyncio.create_task(self._notes_loop()))
        elif is_pdf_source(self.scope.workbook):  # T0024: a folder of invoice PDFs as the source
            self._tasks.append(asyncio.create_task(self._pdf_loop()))
        elif self.scope.workbook:
            self._tasks.append(asyncio.create_task(self._excel_loop()))

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False

        for task in list(self._bg_tasks):
            task.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)
        self._bg_tasks.clear()

        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

        for page in list(self._attached_pages):
            with contextlib.suppress(Exception):
                await page.evaluate("() => { window.__petActiveEmit = null; }")
        self._attached_pages.clear()
        self._attached_contexts.clear()
        self._page_context_ids.clear()

        if self._browser is not None:
            with contextlib.suppress(Exception):
                await self._browser.close()
            self._browser = None

        if self._pw is not None:
            with contextlib.suppress(Exception):
                await self._pw.stop()
            self._pw = None

    # ---- Browser CDP enricher ----

    async def _try_connect_browser(self) -> bool:
        if not self._running or not self.scope.origins:
            return False
        if self._browser is not None and self._browser.is_connected():
            return True

        try:
            if self._pw is None:
                self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.connect_over_cdp(self._cdp_url, timeout=2500)
        except Exception:
            self._browser = None
            return False

        self._browser.on(
            "disconnected",
            lambda _b: self._on_browser_disconnected(),
        )
        for ctx in list(self._browser.contexts):
            await self._attach_context(ctx)
        self._browser.on(
            "context",
            lambda ctx: self._spawn_bg(self._attach_context(ctx)),
        )
        return True

    def _on_browser_disconnected(self) -> None:
        self._browser = None
        self._attached_pages.clear()
        self._attached_contexts.clear()

    async def _browser_maintain_loop(self) -> None:
        while self._running:
            await asyncio.sleep(2.0)
            if self._browser is None or not self._browser.is_connected():
                await self._try_connect_browser()
            else:
                for ctx in list(self._browser.contexts):
                    if ctx not in self._attached_contexts:
                        await self._attach_context(ctx)
                    for page in list(ctx.pages):
                        if page not in self._attached_pages:
                            await self._attach_page(page)

    async def _attach_context(self, ctx: BrowserContext) -> None:
        if ctx in self._attached_contexts:
            return
        self._attached_contexts.add(ctx)
        ctx.on("page", lambda page: self._spawn_bg(self._attach_page(page)))
        for page in list(ctx.pages):
            await self._attach_page(page)

    async def _attach_page(self, page: Page) -> None:
        if not self._running or page in self._attached_pages:
            return
        self._attached_pages.add(page)

        context_id = f"tab-{self._next_tab_index}"
        self._next_tab_index += 1
        self._page_context_ids[page] = context_id

        script = build_dom_observer_script(self._binding_name, self.scope.origins)
        with contextlib.suppress(Exception):
            await page.expose_binding(self._binding_name, self._on_dom_binding)
        with contextlib.suppress(Exception):
            await page.add_init_script(script)

        page.on("framenavigated", lambda frame: self._on_frame_navigated(page, frame, script))

        if is_url_in_scope(page.url, self.scope.origins):
            with contextlib.suppress(Exception):
                await page.evaluate(script)

    def _on_frame_navigated(self, page: Page, frame: Frame, script: str) -> None:
        if not self._running or frame != page.main_frame:
            return
        url = frame.url
        if not is_url_in_scope(url, self.scope.origins):
            return
        context_id = self._page_context_ids.get(page, "tab-0")
        self._maybe_emit_navigate(context_id, url)
        self._spawn_bg(self._ensure_observer_evaluated(page, script))

    async def _ensure_observer_evaluated(self, page: Page, script: str) -> None:
        if not self._running or not is_url_in_scope(page.url, self.scope.origins):
            return
        with contextlib.suppress(Exception):
            await page.evaluate(script)

    def _maybe_emit_navigate(self, context_id: str, url: str) -> None:
        now_ms = int(time.time() * 1000)
        prev = self._last_nav.get(context_id)
        if prev is not None and prev[0] == url and (now_ms - prev[1]) < 250:
            return
        self._last_nav[context_id] = (url, now_ms)
        self._emit(
            Observation(
                id=f"obs-{uuid4().hex[:12]}",
                ts=now_ms,
                session_id=self.session_id,
                actor=self.actor,
                kind="navigate",
                app=CHROME_APP,
                context_id=context_id,
                url=url,
            )
        )

    def _on_dom_binding(self, source: dict[str, Any], payload: Any) -> None:
        if not self._running or not isinstance(payload, dict):
            return
        page: Page | None = source.get("page")
        frame: Frame | None = source.get("frame")
        if page is not None and frame is not None and frame != page.main_frame:
            return
        if page is not None and not is_url_in_scope(page.url, self.scope.origins):
            return

        context_id = self._page_context_ids.get(page, "tab-0") if page is not None else "tab-0"
        if payload.get("kind") == "navigate":
            url = str(payload.get("url") or (page.url if page else ""))
            if is_url_in_scope(url, self.scope.origins):
                self._maybe_emit_navigate(context_id, url)
            return

        clip_text = self._read_session_clipboard() if payload.get("kind") == "paste" else None
        obs = map_dom_payload_to_observation(
            payload,
            scope=self.scope,
            session_id=self.session_id,
            session_key=self._session_key,
            context_id=context_id,
            actor=self.actor,
            clipboard_text=clip_text,
        )
        if obs is not None:
            self._emit(obs)

    # ---- Focus watcher (NSWorkspace) ----

    def poll_focus_once(self) -> None:
        """Check frontmost macOS application and emit `focus` for allowlisted apps only."""
        front = self._frontmost_provider()
        if front is None:
            return
        bundle_id, app_name = front
        if bundle_id == self._frontmost_bundle_id:
            return
        self._frontmost_bundle_id = bundle_id

        app_ref = self._allowlisted_app_ref(bundle_id, app_name)
        if app_ref is None:
            return

        doc_ref = (
            Path(self.scope.workbook).name
            if (app_ref.app_class == "spreadsheet" and self.scope.workbook)
            else None
        )
        self._emit(
            Observation(
                id=f"obs-{uuid4().hex[:12]}",
                ts=int(time.time() * 1000),
                session_id=self.session_id,
                actor=self.actor,
                kind="focus",
                app=app_ref,
                context_id=f"app:{bundle_id}",
                doc_ref=doc_ref,
            )
        )

    async def _focus_loop(self) -> None:
        while self._running:
            self.poll_focus_once()
            await asyncio.sleep(self._focus_interval)

    # ---- Excel enricher (AppleScript + NSPasteboard) ----

    async def poll_excel_once(self) -> None:
        """Run one Excel poll step if Excel and the scoped workbook are frontmost."""
        if not self.scope.workbook:
            return

        poll_ms = int(time.time() * 1000)
        pb_now = self._pasteboard_count_provider()
        front = self._frontmost_provider()
        if front is None or front[0] not in EXCEL_BUNDLE_IDS:
            if pb_now != self._last_pb_count:
                self._late_excel_copy()
            # Keep pasteboard counter synced so out-of-scope copies never fire when returning.
            self._last_pb_count = pb_now
            return

        if self._excel_poller is not None:
            state = self._excel_poller()
        else:
            state = await asyncio.to_thread(
                poll_excel_live,
                self.scope.workbook,
                self.scope.sheet,
                require_frontmost_workbook=True,
            )

        if state is None or not state.is_front_workbook:
            self._last_pb_count = pb_now
            return

        self._last_excel_front = (state, time.monotonic(), poll_ms)
        snap = state.snapshot
        wb_name = state.workbook_name
        sh_name = state.sheet_name

        # 1. Selection changes
        if state.sel_row is not None and state.sel_col is not None:
            sel_key = (snap.source_id, state.sel_row, state.sel_col)
            if sel_key != self._last_excel_selection:
                self._last_excel_selection = sel_key
                rec_ref, cell_text = state.record_ref_at(state.sel_row, state.sel_col)
                header_name = state.col_headers.get(state.sel_col)
                if rec_ref is not None:
                    self._emit(
                        Observation(
                            id=f"obs-{uuid4().hex[:12]}",
                            ts=int(time.time() * 1000),
                            session_id=self.session_id,
                            actor=self.actor,
                            kind="selection",
                            app=EXCEL_APP,
                            context_id=snap.source_id,
                            doc_ref=wb_name,
                            target=Target(
                                role="cell",
                                label=header_name[:80] if header_name else None,
                                landmark=sh_name[:80] if sh_name else None,
                                hints={
                                    "field": header_name,
                                    "row": state.sel_row,
                                    "col": state.sel_col,
                                },
                                via="app",
                            ),
                            text=redact_text(cell_text) if cell_text else None,
                            value_shape=infer_value_shape(cell_text),
                            record_ref=rec_ref,
                        )
                    )

        # 2. Copy detection via NSPasteboard changeCount while scoped workbook is frontmost
        if pb_now != self._last_pb_count:
            self._last_pb_count = pb_now
            # stamped when the change was seen, before the ~0.45 s sheet read: by the time that read
            # returns the user may already be clicking in Chrome, and the copy must sort first
            self._emit_excel_copy(state, self._read_clip(), ts=poll_ms)

        # 3. Value edits (diff of the snapshot)
        if self._prev_excel_snapshot is not None:
            edits = diff_excel_snapshots(
                self._prev_excel_snapshot,
                snap,
                workbook_name=wb_name,
                sheet_name=sh_name,
                session_id=self.session_id,
                actor=self.actor,
            )
            for obs in edits:
                self._emit(obs)
        self._prev_excel_snapshot = snap

    def _read_clip(self) -> str | None:
        return (
            self._custom_clipboard_reader()
            if self._custom_clipboard_reader is not None
            else read_pasteboard_text()
        )

    def _late_excel_copy(self) -> None:
        """The clipboard changed after the user already left Excel (Cmd+C, then straight to Chrome,
        faster than one ~0.85 s poll). It still counts as an Excel copy when the scoped workbook was
        in front moments ago and the clipboard holds exactly the cell that was selected there."""
        last = self._last_excel_front
        if last is None or time.monotonic() - last[1] > EXCEL_LATE_COPY_S:
            return
        state, _, seen_ms = last
        _ref, cell_text = state.record_ref_at(state.sel_row, state.sel_col)
        clip = self._read_clip()
        if not clip or not cell_text or clip.strip() != cell_text.strip():
            return
        # The copy happened after that poll read the pasteboard and before the switch away, so it
        # is stamped just after that read: it sorts before the first click in Chrome, and the brain
        # keeps copy -> paste in one round.
        self._emit_excel_copy(state, clip, ts=seen_ms + 1)

    def _emit_excel_copy(
        self, state: ExcelLiveState, raw_clip: str | None, ts: int | None = None
    ) -> None:
        snap, wb_name, sh_name = state.snapshot, state.workbook_name, state.sheet_name
        rec_ref, cell_text = state.record_ref_at(state.sel_row, state.sel_col)
        header_name = state.col_headers.get(state.sel_col) if state.sel_col else None
        effective_clip = raw_clip if raw_clip else cell_text
        self._emit(
            Observation(
                id=f"obs-{uuid4().hex[:12]}",
                ts=ts if ts is not None else int(time.time() * 1000),
                session_id=self.session_id,
                actor=self.actor,
                kind="copy",
                app=EXCEL_APP,
                context_id=snap.source_id,
                doc_ref=wb_name,
                target=Target(
                    role="cell",
                    label=header_name[:80] if header_name else None,
                    landmark=sh_name[:80] if sh_name else None,
                    hints={
                        "field": header_name,
                        "row": state.sel_row,
                        "col": state.sel_col,
                    },
                    via="app",
                ),
                text=redact_text(effective_clip) if effective_clip else None,
                clip_hash=compute_clip_hash(self._session_key, effective_clip),
                value_shape=infer_value_shape(effective_clip),
                key="Cmd+C",
                record_ref=rec_ref,
            )
        )

    # ---- Apple Notes enricher (T0018): a copy in a note of the folder -> copy + record_ref ----

    async def poll_notes_once(self) -> None:
        pb_now = self._pasteboard_count_provider()
        front = self._frontmost_provider()
        if front is None or front[0] != NOTES_BUNDLE_ID or pb_now == self._last_pb_count:
            self._last_pb_count = pb_now  # out-of-scope copies never fire later
            return
        self._last_pb_count = pb_now
        clip = (
            self._custom_clipboard_reader()
            if self._custom_clipboard_reader is not None
            else read_pasteboard_text()
        )
        try:
            snap = await asyncio.to_thread(NotesSource(self.scope.workbook or "").snapshot)
        except Exception:
            return
        ref, value = match_clip(snap, clip)
        if ref is None:  # a copy from a note outside the allowed folder: not recorded
            return
        self._emit(
            Observation(
                id=f"obs-{uuid4().hex[:12]}",
                ts=int(time.time() * 1000),
                session_id=self.session_id,
                actor=self.actor,
                kind="copy",
                app=NOTES_APP,
                context_id=snap.source_id,
                doc_ref=snap.source_id,
                target=Target(
                    role="cell", label=ref["field"], hints={"field": ref["field"]}, via="app"
                ),
                text=redact_text(value) if value else None,
                clip_hash=compute_clip_hash(self._session_key, clip),
                value_shape=infer_value_shape(value),
                key="Cmd+C",
                record_ref=ref,
            )
        )

    async def _notes_loop(self) -> None:
        while self._running:
            await self.poll_notes_once()
            await asyncio.sleep(self._poll_interval)

    # ---- PDF invoice enricher (T0024): a copy from an invoice PDF -> copy + record_ref ----

    def _chrome_shows_pdf(self) -> bool:
        """Chrome's PDF viewer: some open tab is a .pdf (CDP cannot tell which tab is active)."""
        if self._browser is None:
            return False
        return any(
            urlsplit(pg.url).path.lower().endswith(".pdf")
            for ctx in self._browser.contexts
            for pg in ctx.pages
        )

    async def poll_pdf_once(self) -> None:
        pb_now = self._pasteboard_count_provider()
        front = self._frontmost_provider()
        viewer = front is not None and (
            front[0] == PREVIEW_BUNDLE_ID
            or (front[0] in BROWSER_BUNDLE_IDS and self._chrome_shows_pdf())
        )
        if not viewer or pb_now == self._last_pb_count:
            self._last_pb_count = pb_now  # out-of-scope copies never fire later
            return
        self._last_pb_count = pb_now
        clip = (
            self._custom_clipboard_reader()
            if self._custom_clipboard_reader is not None
            else read_pasteboard_text()
        )
        try:
            snap = await asyncio.to_thread(PdfSource(self.scope.workbook or "").snapshot)
        except Exception:
            return
        ref, value = match_pdf_clip(snap, clip)
        if ref is None:  # no invoice field, or a field shared by several invoices: not recorded
            return
        self._emit(
            Observation(
                id=f"obs-{uuid4().hex[:12]}",
                ts=int(time.time() * 1000),
                session_id=self.session_id,
                actor=self.actor,
                kind="copy",
                app=PDF_APP,  # the source, also when Chrome's viewer showed the PDF
                context_id=snap.source_id,
                doc_ref=snap.source_id,
                target=Target(
                    role="cell", label=ref["field"], hints={"field": ref["field"]}, via="app"
                ),
                text=redact_text(value) if value else None,
                clip_hash=compute_clip_hash(self._session_key, clip),
                value_shape=infer_value_shape(value),
                key="Cmd+C",
                record_ref=ref,
            )
        )

    async def _pdf_loop(self) -> None:
        while self._running:
            await self.poll_pdf_once()
            await asyncio.sleep(self._poll_interval)

    async def _excel_loop(self) -> None:
        while self._running:
            await self.poll_excel_once()
            await asyncio.sleep(self._poll_interval)
