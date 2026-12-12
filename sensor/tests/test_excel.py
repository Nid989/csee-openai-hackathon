"""Tests for `sensor/excel.py`: header mapping on reordered workbooks and AppleScript parsing."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from sensor.api import ExcelSource
from sensor.excel import parse_applescript_output


def _write_xlsx(path: Path, sheet_title: str, rows: list[list[object]]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = sheet_title
    for row in rows:
        ws.append(row)
    wb.save(path)
    wb.close()


def test_header_mapping_on_reordered_openpyxl_workbook(tmp_path: Path) -> None:
    orig_path = tmp_path / "leads.xlsx"
    reordered_path = tmp_path / "leads-fresh-reordered.xlsx"

    _write_xlsx(
        orig_path,
        "Leads",
        [
            ["LeadID", "Name", "Company", "Role", "Status"],
            ["L001", "Jan Weber", "Acme GmbH", "VP Sales", "Sent"],
            ["L002", "Lena Fischer", "Nordic AI", "Founder", ""],
            ["", "", "", "", ""],  # blank row should be ignored
            ["L003", "Max von Sydow", "", "Partner", None],
        ],
    )

    _write_xlsx(
        reordered_path,
        "Leads",
        [
            ["Status", "Company", "Role", "Name", "LeadID"],
            ["Sent", "Acme GmbH", "VP Sales", "Jan Weber", "L001"],
            ["", "Nordic AI", "Founder", "Lena Fischer", "L002"],
            [None, "", "Partner", "Max von Sydow", "L003"],
        ],
    )

    snap_orig = ExcelSource(str(orig_path), "Leads").snapshot()
    snap_reordered = ExcelSource(str(reordered_path), "Leads").snapshot()

    assert snap_orig.columns == ["LeadID", "Name", "Company", "Role", "Status"]
    assert snap_reordered.columns == ["Status", "Company", "Role", "Name", "LeadID"]

    assert len(snap_orig.records) == 3
    assert len(snap_reordered.records) == 3

    for rec_a, rec_b in zip(snap_orig.records, snap_reordered.records, strict=True):
        assert rec_a.id == rec_b.id
        assert rec_a.row == rec_b.row or rec_b.row in (2, 3, 4)
        assert rec_a.fields == rec_b.fields
        assert rec_a.status == rec_b.status

    assert snap_reordered.records[0].id == "L001"
    assert snap_reordered.records[0].status == "Sent"
    assert snap_reordered.records[1].id == "L002"
    assert snap_reordered.records[1].status is None
    assert snap_reordered.records[2].fields["Company"] == ""


def test_openpyxl_fallback_uses_row_number_without_lead_id(tmp_path: Path) -> None:
    wb_path = tmp_path / "contacts.xlsx"
    _write_xlsx(
        wb_path,
        "Sheet1",
        [
            ["Company", "Contact"],
            ["Marble", "Alice Example"],
            ["Langfuse", "Bob Example"],
        ],
    )

    snap = ExcelSource(str(wb_path)).snapshot()
    assert snap.source_id == "excel:contacts.xlsx!Sheet1"
    assert [r.id for r in snap.records] == ["2", "3"]
    assert snap.records[0].fields == {"Company": "Marble", "Contact": "Alice Example"}


def test_parse_applescript_output_and_record_ref() -> None:
    gs, rs, us = "\x1d", "\x1e", "\x1f"
    meta = us.join(["leads.xlsx", "Leads", "1", "1", "3", "2", "1"])
    rows = rs.join(
        [
            us.join(["Status", "Name", "LeadID", "Company"]),
            us.join(["Sent", "Jan Weber", "L10", "Acme"]),
            us.join(["", "Lena Fischer", "L11", "Beta"]),
        ]
    )
    state = parse_applescript_output(f"{meta}{gs}{rows}\n", "leads.xlsx")
    assert state is not None
    assert state.is_front_workbook is True
    assert state.sel_row == 3
    assert state.sel_col == 2

    ref, cell_text = state.record_ref_at(state.sel_row, state.sel_col)
    assert cell_text == "Lena Fischer"
    assert ref == {
        "source_id": "excel:leads.xlsx!Leads",
        "record_id": "L11",
        "field": "Name",
        "row": 3,
    }
