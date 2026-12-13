"""ERP app detection and invoice booking workflow (ACME Finanzen on :8792 / :3792).

Detects when the user is in the ERP web app in any browser (no CDP required, no allowlist),
reads unbooked invoice PDFs from `demo/invoices`, builds editable preflight entries, and books
the approved invoices into ACME Finanzen with verification and live browser refresh.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from brain.schema import Progress, RunPlan, RunReport, Sop, SopNode, Subgoal
from executor.api import RunHooks
from sensor.pdf import PdfSource, folder_of, is_pdf_source, parse_amount, write_status
from sensor.schema import SourceRecord

ERP_PORTS = {8792, 3792}
TAX_RATES = (0, 7, 8, 19, 20)

ERP_STEPS = [
    {"id": "read", "label": "Read invoice PDF", "app": "pdf"},
    {"id": "vendor", "label": "Match vendor & IBAN", "app": "browser"},
    {"id": "book", "label": "Book in ACME Finanzen", "app": "browser"},
    {"id": "verify", "label": "Verify booking", "app": "browser"},
]

_BROWSER_SCRIPTS: dict[str, tuple[str, str]] = {
    "com.google.Chrome": (
        'tell application "Google Chrome" to get URL of active tab of front window',
        'tell application "Google Chrome" to get title of active tab of front window',
    ),
    "com.google.Chrome.canary": (
        'tell application "Google Chrome Canary" to get URL of active tab of front window',
        'tell application "Google Chrome Canary" to get title of active tab of front window',
    ),
    "org.chromium.Chromium": (
        'tell application "Chromium" to get URL of active tab of front window',
        'tell application "Chromium" to get title of active tab of front window',
    ),
    "com.brave.Browser": (
        'tell application "Brave Browser" to get URL of active tab of front window',
        'tell application "Brave Browser" to get title of active tab of front window',
    ),
    "com.microsoft.edgemac": (
        'tell application "Microsoft Edge" to get URL of active tab of front window',
        'tell application "Microsoft Edge" to get title of active tab of front window',
    ),
    "company.thebrowser.Browser": (
        'tell application "Arc" to get URL of active tab of front window',
        'tell application "Arc" to get title of active tab of front window',
    ),
    "com.apple.Safari": (
        'tell application "Safari" to get URL of current tab of front window',
        'tell application "Safari" to get name of current tab of front window',
    ),
}

_BROWSER_RELOAD: dict[str, str] = {
    "com.google.Chrome": 'tell application "Google Chrome" to reload active tab of front window',
    "com.google.Chrome.canary": 'tell application "Google Chrome Canary" to reload active tab of front window',
    "org.chromium.Chromium": 'tell application "Chromium" to reload active tab of front window',
    "com.brave.Browser": 'tell application "Brave Browser" to reload active tab of front window',
    "com.microsoft.edgemac": 'tell application "Microsoft Edge" to reload active tab of front window',
    "company.thebrowser.Browser": 'tell application "Arc" to reload active tab of front window',
    "com.apple.Safari": 'tell application "Safari" to set URL of current tab of front window to (URL of current tab of front window)',
}


def _osascript(script: str, timeout: float = 1.5) -> str:
    try:
        p = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=timeout
        )
        return p.stdout.strip() if p.returncode == 0 else ""
    except Exception:
        return ""


def front_browser_tab(front_bundle: str | None) -> tuple[str, str]:
    """Return `(url, title)` of the active tab when `front_bundle` is a supported browser."""
    if not front_bundle or front_bundle not in _BROWSER_SCRIPTS:
        return "", ""
    url_script, title_script = _BROWSER_SCRIPTS[front_bundle]
    url = _osascript(url_script)
    title = _osascript(title_script) if url else ""
    return url, title


def erp_origin_from_url(url: str, title: str = "") -> str | None:
    """Return the ERP base origin if `(url, title)` points to ACME Finanzen (:8792 / :3792)."""
    env_origin = (os.getenv("PET_ERP_ORIGIN") or "").strip().rstrip("/")
    if url:
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.hostname:
            origin = f"{parts.scheme}://{parts.netloc}"
            if env_origin and origin.lower() == env_origin.lower():
                return origin
            if parts.hostname in ("127.0.0.1", "localhost") and parts.port in ERP_PORTS:
                return origin
            if "acme finanzen" in title.lower():
                return origin
    return None


def detect_erp_origin(front_bundle: str | None) -> str | None:
    """Detect whether the user is currently in the ERP web app and return its origin."""
    url, title = front_browser_tab(front_bundle)
    return erp_origin_from_url(url, title)


def _http_json(
    url: str, method: str = "GET", payload: dict | None = None, timeout: float = 4.0
) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as err:
        raw = err.read().decode() if err.fp else "{}"
        try:
            body = json.loads(raw)
        except Exception:
            body = {"error": raw}
        return err.code, body


def fetch_erp_state(origin: str) -> tuple[list[dict], list[dict]]:
    """Return `(booked_invoices, vendors)` from the live ERP API."""
    _, inv_body = _http_json(f"{origin.rstrip('/')}/api/invoices")
    _, ven_body = _http_json(f"{origin.rstrip('/')}/api/vendors")
    invoices = inv_body.get("invoices") if isinstance(inv_body, dict) else []
    vendors = ven_body.get("vendors") if isinstance(ven_body, dict) else []
    return list(invoices or []), list(vendors or [])


def _iban_key(s: str) -> str:
    return re.sub(r"\s+", "", s or "").upper()


def _parse_date_iso(raw: str) -> str:
    t = (raw or "").strip()
    if not t:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}$", t):
        return t
    for fmt in (
        "%d.%m.%Y",
        "%d/%m/%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(t, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return t


def _detect_currency(fields: dict[str, str], vendor: dict | None) -> str:
    blob = " ".join(fields.get(k, "") for k in ("Total", "Net", "VAT"))
    if "$" in blob or "USD" in blob.upper():
        return "USD"
    if "£" in blob or "GBP" in blob.upper():
        return "GBP"
    if "€" in blob or "EUR" in blob.upper():
        return "EUR"
    return str((vendor or {}).get("currency") or "EUR")


def _fmt_amount(raw: str) -> str:
    val = parse_amount(raw)
    return f"{val:.2f}" if val is not None else ""


def _guess_tax_rate(net_s: str, vat_s: str) -> str:
    try:
        net = float(net_s)
        vat = float(vat_s)
        if net <= 0:
            return "0"
        pct = round((vat / net) * 100)
        best = min(TAX_RATES, key=lambda r: abs(r - pct))
        return str(best)
    except (TypeError, ValueError):
        return "19"


def _match_vendor(name: str, iban: str, vendors: list[dict]) -> dict | None:
    target_iban = _iban_key(iban)
    if target_iban:
        for v in vendors:
            if _iban_key(str(v.get("iban") or "")) == target_iban:
                return v
    low = (name or "").strip().lower()
    if low:
        exact = [v for v in vendors if str(v.get("name") or "").strip().lower() == low]
        if exact:
            return exact[0]
        partial = [
            v
            for v in vendors
            if low in str(v.get("name") or "").lower() or str(v.get("name") or "").lower() in low
        ]
        if partial:
            return partial[0]
    return None


def build_erp_form(
    record: SourceRecord, vendors: list[dict], folder: Path
) -> tuple[dict[str, str], str | None]:
    """Map one PDF `SourceRecord` into the ERP `POST /api/invoices` payload + optional flag reason."""
    f = record.fields
    vendor = _match_vendor(f.get("Vendor", ""), f.get("IBAN", ""), vendors)
    net = _fmt_amount(f.get("Net", ""))
    vat = _fmt_amount(f.get("VAT", ""))
    total = _fmt_amount(f.get("Total", ""))
    currency = _detect_currency(f, vendor)
    tax_rate = _guess_tax_rate(net, vat)
    method = str((vendor or {}).get("method") or ("ACH" if not f.get("IBAN") else "SEPA"))
    terms = str((vendor or {}).get("terms") or "Net 30")
    gl = str((vendor or {}).get("gl") or "6300")
    iban = (f.get("IBAN") or str((vendor or {}).get("iban") or "")).strip()
    bic = str((vendor or {}).get("bic") or "")

    # Find matching PDF filename for attachment metadata
    attachment = ""
    if folder.is_dir():
        inv_no = (f.get("InvoiceNo") or record.id).lower()
        for p in sorted(folder.glob("*.pdf")):
            if inv_no in p.name.lower():
                attachment = p.name
                break

    payload = {
        "vendor_id": str((vendor or {}).get("id") or ""),
        "vendor": str((vendor or {}).get("name") or f.get("Vendor") or ""),
        "invoice_no": (f.get("InvoiceNo") or record.id).strip(),
        "date": _parse_date_iso(f.get("Date", "")),
        "due": _parse_date_iso(f.get("Due", "")),
        "description": f"Invoice {f.get('InvoiceNo') or record.id}",
        "currency": currency,
        "net": net,
        "tax_rate": tax_rate,
        "vat": vat,
        "total": total,
        "method": method,
        "terms": terms,
        "customer_no": "",
        "iban": iban,
        "bic": bic,
        "gl": gl,
        "attachment": attachment,
    }

    flag: str | None = None
    if not payload["vendor_id"]:
        flag = f"{payload['invoice_no']}: vendor not found"
    elif not payload["total"]:
        flag = f"{payload['invoice_no']}: total amount missing"
    elif method != "ACH" and not payload["iban"]:
        flag = f"{payload['invoice_no']}: IBAN missing"
    return payload, flag


def erp_sop(origin: str) -> Sop:
    return Sop(
        id="erp-book-invoices",
        version=1,
        name="Invoices → ERP",
        when_to_use="Book unbooked invoice PDFs into ACME Finanzen",
        not_for="Invoices with missing totals or mismatched IBANs",
        trigger_apps=["pdf", "browser"],
        trigger_prefix=["pdf|copy", "browser@erp|submit"],
        required_columns=["InvoiceNo", "Vendor", "Total"],
        params=[
            {"name": k}
            for k in ("InvoiceNo", "Vendor", "Date", "Due", "Net", "VAT", "Total", "IBAN")
        ],
        message_template="",
        workflow_key="pdf|erp",
        workflow_name="Invoices → ERP",
        status_field="Status",
        status_value="Booked",
        subgoals=[
            Subgoal(
                id="sg-erp",
                name="Book invoice in ACME Finanzen",
                nodes=[
                    SopNode(
                        id="n-read", type="EXECUTE", verb="read_field", goal="Read invoice PDF"
                    ),
                    SopNode(
                        id="n-book",
                        type="EXECUTE",
                        verb="submit",
                        goal=f"Book invoice in {origin}",
                        risk="irreversible",
                    ),
                ],
            )
        ],
    )


def prepare_erp_preflight(
    origin: str,
    source_id: str,
) -> tuple[list[SourceRecord], list[dict], list[dict], dict[str, dict[str, str]]]:
    """Read unbooked PDFs vs live ERP state and return `(records, drafts, flagged, payloads)`."""
    folder_str = folder_of(source_id) if is_pdf_source(source_id) else source_id
    snap = PdfSource(folder_str).snapshot()
    booked, vendors = fetch_erp_state(origin)
    booked_nos = {str(b.get("invoice_no") or "").strip().lower() for b in booked}

    records: list[SourceRecord] = []
    drafts: list[dict] = []
    flagged: list[dict] = []
    payloads: dict[str, dict[str, str]] = {}
    folder = Path(folder_str)

    for rec in snap.records:
        inv_no = (rec.fields.get("InvoiceNo") or rec.id).strip()
        if inv_no.lower() in booked_nos:
            continue
        payload, flag = build_erp_form(rec, vendors, folder)
        records.append(rec)
        payloads[rec.id] = payload
        ui_fields = {
            "Vendor": payload["vendor"],
            "Invoice No": payload["invoice_no"],
            "Date": payload["date"],
            "Due": payload["due"],
            "Currency": payload["currency"],
            "Net": payload["net"],
            "VAT": payload["vat"],
            "Total": payload["total"],
            "Method": payload["method"],
            "IBAN": payload["iban"],
        }
        drafts.append(
            {
                "rowId": rec.id,
                "name": f"{payload['invoice_no']} · {payload['vendor']}",
                "text": json.dumps(ui_fields),
                "fields": ui_fields,
            }
        )
        if flag:
            flagged.append({"rowId": rec.id, "issue": flag})
    return records, drafts, flagged, payloads


def _merge_edits(base: dict[str, str], edited_text: str) -> dict[str, str]:
    """Apply any user edits made in the preflight field table."""
    out = dict(base)
    try:
        edited = json.loads(edited_text)
    except Exception:
        return out
    if not isinstance(edited, dict):
        return out
    mapping = {
        "Vendor": "vendor",
        "Invoice No": "invoice_no",
        "Date": "date",
        "Due": "due",
        "Currency": "currency",
        "Net": "net",
        "VAT": "vat",
        "Total": "total",
        "Method": "method",
        "IBAN": "iban",
    }
    for ui_key, api_key in mapping.items():
        if ui_key in edited and edited[ui_key] is not None:
            out[api_key] = str(edited[ui_key]).strip()
    return out


def refresh_browser_erp(origin: str) -> None:
    """Reload the active tab if the frontmost browser is currently showing the ERP app."""
    for bundle, (url_script, _) in _BROWSER_SCRIPTS.items():
        url = _osascript(url_script, timeout=1.0)
        if url and url.lower().startswith(origin.lower()):
            reload_script = _BROWSER_RELOAD.get(bundle)
            if reload_script:
                _osascript(reload_script, timeout=1.5)
            return


class ErpBookRun:
    """Books approved invoice PDFs into ACME Finanzen via its API, verifies each booking,
    marks the PDF status Booked, and refreshes the browser tab."""

    def __init__(
        self,
        plan: RunPlan,
        hooks: RunHooks,
        *,
        origin: str,
        payloads: dict[str, dict[str, str]],
    ) -> None:
        self.plan = plan
        self.hooks = hooks
        self.origin = origin.rstrip("/")
        self.payloads = payloads
        self._paused = asyncio.Event()
        self._paused.set()
        self._cancelled = False

    def pause(self) -> None:
        self._paused.clear()

    def resume(self) -> None:
        self._paused.set()

    def cancel(self) -> None:
        self._cancelled = True
        self._paused.set()

    async def _wait_gate(self) -> bool:
        await self._paused.wait()
        return not self._cancelled

    async def _emit_progress(self, progress: Progress) -> None:
        res = self.hooks.on_progress(progress)
        if asyncio.iscoroutine(res):
            await res

    async def execute(self) -> RunReport:
        started = int(time.time() * 1000)
        verified: list[str] = []
        failed: list[str] = []
        skipped: list[str] = []
        handed_back: list[str] = []
        results: list[dict[str, Any]] = []
        folder = (
            folder_of(self.plan.source_id)
            if is_pdf_source(self.plan.source_id)
            else os.getenv("PET_INVOICES", "demo/invoices")
        )

        for idx, rec in enumerate(self.plan.records):
            if not await self._wait_gate():
                handed_back.extend(r.id for r in self.plan.records[idx:])
                break
            base = self.payloads.get(rec.id) or {}
            payload = _merge_edits(base, self.plan.drafts.get(rec.id, ""))
            inv_no = payload.get("invoice_no") or rec.id
            vendor = payload.get("vendor") or rec.fields.get("Vendor", "")

            for step_id, step_label in (
                ("read", f"Read PDF · {inv_no}"),
                ("vendor", f"Match vendor · {vendor}"),
                ("book", f"Book invoice · {inv_no}"),
            ):
                if not await self._wait_gate():
                    break
                await self._emit_progress(
                    Progress(
                        run_id=self.plan.run_id,
                        record_id=rec.id,
                        name=f"{inv_no} · {vendor}",
                        node_id=step_id,
                        label=step_label,
                        message=f"{vendor} · {payload.get('total', '')} {payload.get('currency', '')}".strip(
                            " ·"
                        ),
                    )
                )
                await asyncio.sleep(0.35)

            if self._cancelled:
                handed_back.extend(r.id for r in self.plan.records[idx:])
                break

            api_body = {k: v for k, v in payload.items() if k != "vendor"}
            status, body = await asyncio.to_thread(
                _http_json, f"{self.origin}/api/invoices", "POST", api_body
            )
            if status == 200 and body.get("ok"):
                # Verify via GET /api/invoices
                booked_list, _ = await asyncio.to_thread(fetch_erp_state, self.origin)
                found = any(
                    str(b.get("invoice_no") or "").strip().lower() == inv_no.lower()
                    for b in booked_list
                )
                if found:
                    with contextlib.suppress(Exception):
                        write_status(folder, inv_no, "Booked")
                    verified.append(rec.id)
                    results.append(
                        {
                            "record_id": rec.id,
                            "ok": True,
                            "via": "api",
                            "message": body.get("message"),
                        }
                    )
                else:
                    failed.append(rec.id)
                    results.append(
                        {
                            "record_id": rec.id,
                            "ok": False,
                            "via": "api",
                            "error": "not found after booking",
                        }
                    )
            elif status == 409:
                skipped.append(rec.id)
                results.append(
                    {"record_id": rec.id, "ok": True, "via": "api", "note": "already booked"}
                )
            else:
                failed.append(rec.id)
                results.append(
                    {
                        "record_id": rec.id,
                        "ok": False,
                        "via": "api",
                        "error": body.get("error", f"HTTP {status}"),
                    }
                )

            await self._emit_progress(
                Progress(
                    run_id=self.plan.run_id,
                    record_id=rec.id,
                    name=f"{inv_no} · {vendor}",
                    node_id="verify",
                    label=f"Verified · {inv_no}",
                    message=body.get("message") or body.get("error") or "",
                    verified=rec.id in verified,
                )
            )
            await asyncio.sleep(0.25)

        if verified:
            await asyncio.to_thread(refresh_browser_erp, self.origin)

        return RunReport(
            run_id=self.plan.run_id,
            origin=self.plan.origin,
            skill_id=self.plan.sop.id,
            started=started,
            finished=int(time.time() * 1000),
            verified_ids=verified,
            failed_ids=failed,
            skipped_ids=skipped,
            handed_back_ids=handed_back,
            results=results,
        )
