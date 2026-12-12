"""PDF invoices in a folder as a record source (T0024), the same way Apple Notes is one (T0018).

    source_id   "pdf:<folder>"              e.g. "pdf:demo/invoices"
    record      one PDF: id = InvoiceNo, fields = COLUMNS (text as printed), Status from status.json
    Status      written by the executor into `<folder>/status.json`, never into the PDF

Treated like a spreadsheet by brain/ and executor/ (app_class "spreadsheet", name "Preview"): a copy
from an invoice becomes a `copy` with a record_ref. Fields are read with label regexes
("Label: value" per line); only if no invoice number is found, one LLM call (cached by file hash).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sensor.schema import AppRef, SourceRecord, SourceSnapshot

PREFIX = "pdf:"
PREVIEW_BUNDLE_ID = "com.apple.Preview"
PDF_APP = AppRef(bundle_id=PREVIEW_BUNDLE_ID, name="Preview", app_class="spreadsheet")
COLUMNS = ["InvoiceNo", "Vendor", "Date", "Due", "Net", "VAT", "Total", "IBAN", "Status"]
FIELDS = COLUMNS[:-1]
STATUS_FILE = "status.json"
CACHE_PATH = Path(tempfile.gettempdir()) / "pet-pdf-extract-cache.json"
_REPO = Path(__file__).resolve().parents[1]

_LABELS: dict[str, list[str]] = {
    "InvoiceNo": [r"invoice\s*(?:no\.?|number|nr\.?)", r"invoice\s*#", r"invoiceno"],
    "Vendor": [r"vendor", r"from", r"supplier"],
    "Date": [r"date", r"invoice\s*date"],
    "Due": [r"due", r"due\s*date"],
    "Net": [r"net", r"net\s*amount", r"subtotal"],
    "VAT": [r"vat", r"tax"],
    "Total": [r"total", r"total\s*due", r"amount\s*due"],
    "IBAN": [r"iban"],
}
# label at line start, optional "(19%)", then a colon (or just after "#"); value = rest of line
_PATTERNS = [
    (f, re.compile(rf"^\s*(?:{'|'.join(labels)})\s*(?:\([^)]*\))?\s*(?::|(?<=#))\s*(.*)$", re.I))
    for f, labels in _LABELS.items()
]


def is_pdf_source(name: str | None) -> bool:
    return bool(name) and name.startswith(PREFIX)


def folder_of(source: str) -> str:
    return source.removeprefix(PREFIX)


def resolve_folder(folder: str) -> Path:
    p = Path(folder).expanduser()
    return p if p.is_absolute() else _REPO / p


def _clean(s: str) -> str:
    return " ".join(s.split())


def _label_of(line: str) -> str | None:
    return next((f for f, rx in _PATTERNS if rx.match(line)), None)


def parse_text(text: str) -> dict[str, str]:
    """Label regexes over extracted PDF text. A label with an empty value takes the next line."""
    lines = [ln.replace("\xa0", " ") for ln in text.replace("\r", "\n").split("\n")]
    out: dict[str, str] = {}
    for i, line in enumerate(lines):
        for field, rx in _PATTERNS:
            m = rx.match(line)
            if not m or field in out:
                continue
            value = _clean(m.group(1))
            if not value and i + 1 < len(lines):
                nxt = lines[i + 1]
                if nxt.strip() and _label_of(nxt) is None:
                    value = _clean(nxt)
            if value:
                out[field] = value
            break
    return out


# --- LLM fallback -------------------------------------------------------------------------------

def _load_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text())
    except Exception:
        return {}


def _llm_extract(text: str, digest: str) -> dict[str, str] | None:
    try:
        cache = _load_cache()
        if digest in cache:
            return cache[digest]
        from pydantic import BaseModel

        from ai.llm import ask_json

        class Invoice(BaseModel):
            InvoiceNo: str
            Vendor: str
            Date: str
            Due: str
            Net: str
            VAT: str
            Total: str
            IBAN: str

        res = ask_json(
            "Extract the invoice fields from this text. Copy values exactly as printed; "
            "use an empty string when a field is missing.\n\n" + text,
            Invoice,
            system="You extract structured data from invoices.",
        )
        data = {k: _clean(str(v)) for k, v in res.model_dump().items()}
        cache[digest] = data
        tmp = CACHE_PATH.with_name(CACHE_PATH.name + ".tmp")
        tmp.write_text(json.dumps(cache))
        os.replace(tmp, CACHE_PATH)
        return data
    except Exception:
        return None


def extract_fields(path: Path) -> dict[str, str] | None:
    """The 8 invoice fields of one PDF, or None when no invoice number can be found."""
    from pypdf import PdfReader

    raw = path.read_bytes()
    try:
        text = "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
    except Exception:
        return None
    fields = parse_text(text)
    if not fields.get("InvoiceNo"):
        fields = _llm_extract(text, hashlib.sha256(raw).hexdigest()) or {}
        if not fields.get("InvoiceNo"):
            return None
    return {f: fields.get(f, "") for f in FIELDS}


# --- status.json --------------------------------------------------------------------------------

def read_status(folder: str) -> dict[str, str]:
    try:
        data = json.loads((resolve_folder(folder) / STATUS_FILE).read_text())
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_status(folder: str, invoice_no: str, value: str) -> None:
    d = resolve_folder(folder)
    data = read_status(folder)
    data[invoice_no] = value
    tmp = d / (STATUS_FILE + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    os.replace(tmp, d / STATUS_FILE)


# --- source -------------------------------------------------------------------------------------

_parsed: dict[tuple[str, float, int], dict[str, str] | None] = {}


class PdfSource:
    def __init__(self, source: str) -> None:
        self.folder = folder_of(source) if is_pdf_source(source) else source

    def snapshot(self) -> SourceSnapshot:
        d = resolve_folder(self.folder)
        if not d.is_dir():
            raise RuntimeError(f"PDF folder not found: {d}")
        status = read_status(self.folder)
        records: list[SourceRecord] = []
        for path in sorted(d.glob("*.pdf"), key=lambda p: p.name):
            st = path.stat()
            key = (str(path), st.st_mtime, st.st_size)
            if key not in _parsed:
                _parsed[key] = extract_fields(path)
            fields = _parsed[key]
            if not fields:
                continue
            s = status.get(fields["InvoiceNo"], "")
            records.append(
                SourceRecord(
                    id=fields["InvoiceNo"],
                    row=len(records) + 2,
                    fields={**fields, "Status": s},
                    status=s or None,
                )
            )
        return SourceSnapshot(
            source_id=f"{PREFIX}{self.folder}",
            revision=str(time.time()),
            columns=list(COLUMNS),
            records=records,
        )


# --- matching -----------------------------------------------------------------------------------

def norm_text(s: str | None) -> str:
    return " ".join((s or "").replace("\xa0", " ").split()).casefold()


_CURRENCY = re.compile(r"€|\$|£|\b(?:eur|usd|gbp)\b", re.I)


def parse_amount(s: str | None) -> Decimal | None:
    t = _CURRENCY.sub("", (s or "").replace("\xa0", " "))
    t = re.sub(r"\s+", "", t)
    if not re.fullmatch(r"[+-]?\d[\d.,]*", t):
        return None
    m = re.search(r"[.,](\d{1,2})$", t)
    if m:
        whole, frac = t[: m.start()], m.group(1)
        # a lone separator followed by 3 digits is a thousands separator (handled by no match above)
    else:
        whole, frac = t, ""
    whole = re.sub(r"[.,]", "", whole)
    try:
        return Decimal(f"{whole}.{frac}" if frac else whole)
    except InvalidOperation:
        return None


_AMOUNT_FIELDS = {"Net", "VAT", "Total"}


def _field_matches(field: str, value: str, clip: str, amount: Decimal | None) -> bool:
    if not value:
        return False
    if norm_text(value) == norm_text(clip):
        return True
    if field == "IBAN" and norm_text(value).replace(" ", "") == norm_text(clip).replace(" ", ""):
        return True
    if field in _AMOUNT_FIELDS and amount is not None:
        return parse_amount(value) == amount
    return False


def match_clip(snap: SourceSnapshot, clip: str | None) -> tuple[dict | None, str | None]:
    """Which invoice (and field) a copied text came from; ambiguous (several invoices) -> none."""
    if not norm_text(clip):
        return None, None
    amount = parse_amount(clip)
    hits = []
    for r in snap.records:
        for field in FIELDS:
            if _field_matches(field, r.fields.get(field, ""), clip or "", amount):
                hits.append((r, field))
                break
    if len(hits) != 1:
        return None, None
    r, field = hits[0]
    ref = {"source_id": snap.source_id, "record_id": r.id, "field": field, "row": r.row}
    return ref, r.fields.get(field)
