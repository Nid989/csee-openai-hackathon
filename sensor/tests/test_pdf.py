"""Tests for `sensor/pdf.py` and `executor/pdf.py`: invoice PDFs as a record source."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest

import sensor.pdf as pdf
from executor.excel import ExcelError
from executor.pdf import PdfBook
from sensor.pdf import PdfSource, match_clip, parse_amount, parse_text

INVOICES = [
    ("INV-2026-001", "Acme GmbH", "2026-11-01", "2026-12-01",
     "1.037,81 €", "197,19 €", "1.235,00 €", "DE89 3704 0044 0532 0130 00"),
    ("INV-2026-002", "Acme GmbH", "2026-11-05", "2026-12-05",
     "100,00 €", "19,00 €", "119,00 €", "DE02 1203 0000 0000 2020 51"),
    ("INV-2026-003", "Globex AG", "2026-11-09", "2026-12-09",
     "2.000,00 €", "380,00 €", "2.380,00 €", "DE75 5121 0800 1245 1261 99"),
]


def _html(inv) -> str:
    labels = ["Invoice No", "Vendor", "Date", "Due", "Net", "VAT", "Total", "IBAN"]
    rows = "".join(f"<div>{lab}: {val}</div>" for lab, val in zip(labels, inv, strict=True))
    return f"<html><body><h1>Invoice</h1>{rows}</body></html>"


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise AssertionError("LLM fallback must not be used")

    monkeypatch.setattr(pdf, "_llm_extract", boom)
    monkeypatch.setattr(pdf, "CACHE_PATH", tmp_path / "cache.json")


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    sync_api = pytest.importorskip("playwright.sync_api")
    d = tmp_path_factory.mktemp("invoices")
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            for inv in INVOICES:
                page.set_content(_html(inv))
                page.pdf(path=str(d / f"{inv[0]}.pdf"))
            browser.close()
    except Exception as e:
        pytest.skip(f"Chromium not available: {e}")
    return str(d)


def test_snapshot(folder):
    snap = PdfSource("pdf:" + folder).snapshot()
    assert snap.source_id == "pdf:" + folder
    assert snap.columns == pdf.COLUMNS
    assert [r.id for r in snap.records] == [i[0] for i in INVOICES]
    assert [r.row for r in snap.records] == [2, 3, 4]
    for r, inv in zip(snap.records, INVOICES, strict=True):
        assert [r.fields[c] for c in pdf.FIELDS] == list(inv)
        assert r.fields["Status"] == "" and r.status is None


def test_match_clip(folder):
    snap = PdfSource(folder).snapshot()
    ref, val = match_clip(snap, "INV-2026-002")
    assert ref == {
        "source_id": snap.source_id, "record_id": "INV-2026-002", "field": "InvoiceNo", "row": 3,
    }
    assert val == "INV-2026-002"
    ref, _ = match_clip(snap, "Globex AG")
    assert ref["record_id"] == "INV-2026-003" and ref["field"] == "Vendor"
    ref, val = match_clip(snap, "2380.00")
    assert (ref["record_id"], ref["field"], val) == ("INV-2026-003", "Total", "2.380,00 €")
    ref, _ = match_clip(snap, "2.380,00 €")
    assert ref["record_id"] == "INV-2026-003" and ref["field"] == "Total"
    ref, _ = match_clip(snap, "  Globex\n  AG ")
    assert ref["record_id"] == "INV-2026-003"
    ref, _ = match_clip(snap, "DE75512108001245126199")
    assert ref["field"] == "IBAN"


def test_match_clip_none(folder):
    snap = PdfSource(folder).snapshot()
    assert match_clip(snap, "Acme GmbH") == (None, None)
    assert match_clip(snap, "zzz random") == (None, None)
    assert match_clip(snap, "") == (None, None)


def test_missing_folder(tmp_path):
    with pytest.raises(RuntimeError):
        PdfSource(str(tmp_path / "nope")).snapshot()


def test_book_write_status(folder, tmp_path):
    import shutil

    d = tmp_path / "copy"
    shutil.copytree(folder, d)
    book = PdfBook("pdf:" + str(d))
    assert book.last_backend == "pdf" and book.workbook == str(d)
    assert asyncio.run(book.write_field("INV-2026-001", "Status", "Booked")) == "Booked"
    snap = PdfSource(str(d)).snapshot()
    assert snap.records[0].fields["Status"] == "Booked" and snap.records[0].status == "Booked"
    assert json.loads((d / "status.json").read_text()) == {"INV-2026-001": "Booked"}
    assert asyncio.run(book.read_cell("INV-2026-001", "total")) == "1.235,00 €"
    with pytest.raises(ExcelError):
        asyncio.run(book.write_field("INV-2026-001", "Total", "1"))
    with pytest.raises(ExcelError):
        asyncio.run(book.write_field("INV-nope", "Status", "Booked"))


def test_parse_text_basic():
    text = "Invoice No: INV-1\nVendor:  Acme   GmbH\nDate: 2026-01-02\nDue date: 2026-02-01\n"
    text += "Subtotal: 10,00 €\nVAT (19%): 1,90 €\nTotal: 11,90 €\nIBAN: DE89 3704"
    assert parse_text(text) == {
        "InvoiceNo": "INV-1", "Vendor": "Acme GmbH", "Date": "2026-01-02", "Due": "2026-02-01",
        "Net": "10,00 €", "VAT": "1,90 €", "Total": "11,90 €", "IBAN": "DE89 3704",
    }


def test_parse_text_pitfalls():
    # Subtotal must not become Total, "Due date" must not become Date
    got = parse_text("Subtotal: 5,00\nDue date: 2026-02-01\nDate: 2026-01-01")
    assert got == {"Net": "5,00", "Due": "2026-02-01", "Date": "2026-01-01"}
    # label and value on separate lines, aliases
    got = parse_text("Invoice number:\nINV-9\nSupplier: X\nAmount due: 3")
    assert got == {"InvoiceNo": "INV-9", "Vendor": "X", "Total": "3"}
    assert parse_text("Invoice #: A-1")["InvoiceNo"] == "A-1"
    assert parse_text("nothing here") == {}


@pytest.mark.parametrize(
    ("s", "want"),
    [
        ("1.234,50 €", "1234.50"), ("1234.50", "1234.50"), ("1,234.50", "1234.50"),
        ("€ 1 234,50", "1234.50"), ("EUR 1234,5", "1234.5"), ("1234", "1234"),
        ("1.234", "1234"),
    ],
)
def test_parse_amount(s, want):
    assert parse_amount(s) == Decimal(want)


@pytest.mark.parametrize(
    "s", ["DE89 3704 0044 0532 0130 00", "2026-12-01", "INV-2026-001", "", None, "abc"]
)
def test_parse_amount_none(s):
    assert parse_amount(s) is None
