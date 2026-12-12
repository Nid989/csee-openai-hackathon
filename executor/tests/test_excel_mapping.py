# ruff: noqa: E501
import asyncio

import pytest
from openpyxl import load_workbook

from demo import data
from executor.excel import ExcelBook, ExcelError, find_row, header_index, parse_source_id


def test_parse_source_id():
    assert parse_source_id("excel:leads.xlsx!Leads") == ("leads.xlsx", "Leads")
    assert parse_source_id("leads.xlsx") == ("leads.xlsx", None)


def test_header_index_by_name_case_insensitive():
    table = [["Status", "Role", "Name", "LeadID", "Company"], ["", "CTO", "Yuki", "N005", "Kite"]]
    assert header_index(table, "Status") == 1
    assert header_index(table, "name") == 3
    with pytest.raises(ExcelError):
        header_index(table, "Missing")


def test_find_row_uses_the_id_column_not_the_position():
    table = [["Status", "Name", "LeadID"], ["", "A", "N002"], ["", "B", "N001"]]
    assert find_row(table, "N001", fallback_row=2) == 3  # fallback row is wrong; the ID wins
    with pytest.raises(ExcelError):
        find_row(table, "N999")


def test_write_status_into_reordered_columns(tmp_path):
    data.build(out_dir=tmp_path)
    path = tmp_path / "leads-fresh-reordered.xlsx"  # Status is column A here, LeadID column D
    book = ExcelBook("excel:leads-fresh-reordered.xlsx!Leads", path=path, prefer_excel=False)
    back = asyncio.run(book.write_field("N003", "Status", "Sent"))
    assert back == "Sent" and book.last_backend == "openpyxl"
    ws = load_workbook(path)["Leads"]
    rows = {r[3]: r for r in ws.iter_rows(min_row=2, values_only=True)}
    assert rows["N003"][0] == "Sent"
    assert all(rows[k][0] in (None, "") for k in rows if k != "N003")
    assert asyncio.run(book.read_cell("N003", "Name")) == "Clara Dubois"


def test_write_status_in_the_demo_layout(tmp_path):
    data.build(out_dir=tmp_path)
    book = ExcelBook("excel:leads.xlsx!Leads", path=tmp_path / "leads.xlsx", prefer_excel=False)
    asyncio.run(book.write_field("L009", "Status", "Sent", row_hint=10, name="Mia Hartmann"))
    ws = load_workbook(tmp_path / "leads.xlsx")["Leads"]
    assert ws["E10"].value == "Sent" and ws["B10"].value == "Mia Hartmann"
    assert ws["E3"].value == "Sent"  # the two rows done by hand stay Sent


def test_shipped_workbooks_have_the_contract():
    ws = load_workbook(data.DEMO_DIR / "leads.xlsx")["Leads"]
    assert [c.value for c in ws[1]] == ["LeadID", "Name", "Company", "Role", "Status", "Notes",
                                        "Email", "CRM"]  # Notes: T0014; Email, CRM: T0023
    names = [r[1] for r in ws.iter_rows(min_row=2, values_only=True)]
    assert len(names) == 10 and names.count("Jan Weber") == 1 and names.count("Lena Fischer") == 1
    assert any(not r[2] for r in ws.iter_rows(min_row=2, values_only=True))  # one row has no company
    fresh = load_workbook(data.DEMO_DIR / "leads-fresh-reordered.xlsx")["Leads"]
    assert [c.value for c in fresh[1]] != [c.value for c in ws[1]] and fresh.max_row == 6
