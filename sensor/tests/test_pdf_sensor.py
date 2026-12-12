"""T0024 glue without Chromium: the PDF enricher in the observer, the allowlist and the status."""

import asyncio

import pytest

from brain.home import Allowlist
from executor.run import _done_status
from sensor import pdf
from sensor.observer import SensorImpl
from sensor.schema import Scope, SourceRecord, SourceSnapshot

PREVIEW = (pdf.PREVIEW_BUNDLE_ID, "Preview")


def snap() -> SourceSnapshot:
    def rec(i, no, vendor, total):
        f = {"InvoiceNo": no, "Vendor": vendor, "Date": "01.12.2026", "Due": "31.12.2026",
             "Net": "", "VAT": "", "Total": total, "IBAN": "DE89 3704 0044 0532 0130 00",
             "Status": ""}
        return SourceRecord(id=no, row=i + 2, fields=f)

    return SourceSnapshot(
        source_id="pdf:invoices", revision="1", columns=list(pdf.COLUMNS),
        records=[rec(0, "INV-1", "Acme GmbH", "1.234,50 €"),
                 rec(1, "INV-2", "Acme GmbH", "99,00 €"),
                 rec(2, "INV-3", "Blue Ltd", "10,00 €")],
    )


def sensor_with(monkeypatch, front, clip):
    monkeypatch.setattr(pdf.PdfSource, "snapshot", lambda self: snap())
    out, count = [], [1]
    s = SensorImpl(Scope(workbook="pdf:invoices"), out.append, "s-test",
                   clipboard_reader=lambda: clip[0], frontmost_provider=lambda: front[0],
                   pasteboard_count_provider=lambda: count[0])
    s._running = True
    return s, out, count


def test_preview_copy_becomes_copy_with_record_ref(monkeypatch):
    clip, front = ["1234.50"], [PREVIEW]
    s, out, count = sensor_with(monkeypatch, front, clip)
    count[0] = 2
    asyncio.run(s.poll_pdf_once())
    assert len(out) == 1
    o = out[0]
    assert (o.kind, o.app.bundle_id) == ("copy", pdf.PREVIEW_BUNDLE_ID)
    assert o.app.app_class == "spreadsheet"
    assert o.record_ref == {"source_id": "pdf:invoices", "record_id": "INV-1", "field": "Total",
                            "row": 2}

    clip[0], count[0] = "Acme GmbH", 3  # vendor of two invoices: ambiguous, not recorded
    asyncio.run(s.poll_pdf_once())
    clip[0], count[0] = "INV-3", 4
    front[0] = ("com.apple.Notes", "Notes")  # another app in front: not recorded
    asyncio.run(s.poll_pdf_once())
    assert len(out) == 1


def test_no_copy_without_a_pasteboard_change(monkeypatch):
    s, out, _ = sensor_with(monkeypatch, [PREVIEW], ["INV-3"])
    s._last_pb_count = 1  # what start() records
    asyncio.run(s.poll_pdf_once())  # count unchanged since start
    assert out == []


def test_allowlist_gates_pdf_folder_on_preview(tmp_path):
    wbs = ["leads.xlsx", "pdf:demo/invoices"]
    a = Allowlist(tmp_path, Scope(workbook="leads.xlsx"), wbs)
    assert "pdf:demo/invoices" in a.workbooks()
    assert pdf.PREVIEW_BUNDLE_ID in a.bundle_ids()
    a.set({"apps": {"chrome": True, "excel": True, "notes": True, "preview": False},
           "workbooks": wbs})
    assert a.workbooks() == ["leads.xlsx"]
    assert pdf.PREVIEW_BUNDLE_ID not in a.bundle_ids()
    for bad in ["pdf:", "pdf:../secrets", "pdf:demo/../../etc"]:
        with pytest.raises(ValueError):
            a.set({"workbooks": [bad]})


def test_done_status_per_source():
    assert _done_status("pdf:demo/invoices") == "Booked"
    assert _done_status("notes:Post ideas") == "Posted"
    assert _done_status("excel:leads.xlsx!Leads") == "Sent"
