"""T0029: the 6 demo invoices (demo/make_invoices.py, one layout and locale each) are read with
regexes only, and copies of their values match the right invoice."""

from __future__ import annotations

from decimal import Decimal

import pytest

from demo.make_invoices import INVOICES, render
from sensor import pdf


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    pytest.importorskip("playwright.sync_api")
    out = tmp_path_factory.mktemp("invoices")
    try:
        render(out)
    except Exception as err:  # Chromium not installed
        pytest.skip(f"cannot render PDFs: {err}")
    return out


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    def fail(*_a, **_k):
        raise AssertionError("the regexes must read every demo invoice")
    monkeypatch.setattr(pdf, "_llm_extract", fail)


@pytest.fixture(scope="module")
def snap(folder):
    return pdf.PdfSource(pdf.PREFIX + str(folder)).snapshot()


def test_six_records_in_file_order(snap):
    assert [r.id for r in snap.records] == [inv.no for inv in INVOICES]


@pytest.mark.parametrize("inv", INVOICES, ids=lambda i: i.layout)
def test_fields_match_canonical_values(snap, inv):
    rec = next(r for r in snap.records if r.id == inv.no)
    want = inv.canonical()
    f = rec.fields
    assert f["InvoiceNo"] == want["InvoiceNo"]
    assert f["Vendor"] == want["Vendor"]
    assert f["IBAN"] == want["IBAN"]
    for k in ("Net", "VAT", "Total"):
        got = pdf.parse_amount(f[k]) if f[k] else None
        assert got == (Decimal(want[k]) if want[k] else None), (k, f[k])
    assert f["Date"] and f["Due"] and f["Date"] != f["Due"]


def test_flagged_invoice_has_no_total(snap):
    flagged = [r.id for r in snap.records if not r.fields["Total"]]
    assert flagged == [inv.no for inv in INVOICES if not inv.has_total]


@pytest.mark.parametrize("clip,record,field", [
    ("Kaffeerösterei Hansen KG", "RE-24817", "Vendor"),        # sender line, no label
    ("NL-2026-0458", "NL-2026-0458", "InvoiceNo"),
    ("2.951,20 €", "NL-2026-0458", "Total"),
    ("2951.20", "NL-2026-0458", "Total"),                       # same amount, other format
    ("1\u202f585,56\u00a0€", "F-2026-0093", "Total"),          # French narrow no-break space
    ("1 585,56 €", "F-2026-0093", "Total"),
    ("$415.80", "2026-0412", "Total"),
    ("GB00NWBK60161331926819", "INV-77031", "IBAN"),            # IBAN without spaces
    ("  Atelier Lumière\nSARL ", "F-2026-0093", "Vendor"),     # line break inside the copy
])
def test_copies_match_one_invoice(snap, clip, record, field):
    ref, _value = pdf.match_clip(snap, clip)
    assert ref and (ref["record_id"], ref["field"]) == (record, field)


def test_amounts_are_unique_across_invoices():
    """A copied amount must point at one invoice (match_clip drops ambiguous copies)."""
    amounts = [a for inv in INVOICES for a in (inv.net, inv.vat, inv.total) if a is not None]
    assert len(amounts) == len(set(amounts))
