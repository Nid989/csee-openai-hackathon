# ruff: noqa: E501
"""T0034: put a few invented people into the applicant sheet, so the HR outreach has someone to contact.

    uv run python -m demo.seed_applicants [path to the .xlsx]     # default demo/applicants.xlsx

Writes Name, Company, Role and the status "Not contacted" into the first free rows of the FILE (close the workbook in Excel first).
The site (demo/hr/sheet.py) then takes each one as a new applicant (E01...). It does not write the
status into Excel by itself, so the status is written here: the outreach looks for it in the sheet.
A name that is already in the sheet is not added again.
"""

import sys
from pathlib import Path

from openpyxl import load_workbook

PEOPLE = [("Mara Lindt", "Kupferwerk Data", "Data Engineer"), ("Tobias Renner", "Formfabrik", "Product Designer"),
          ("Selin Aksoy", "Nordvertrieb", "Account Executive"), ("Jakob Stein", "Datenhafen", "Data Engineer")]


def seed(path: Path) -> int:
    wb = load_workbook(path)
    ws = wb["Applicants"]
    col = {str(c.value): i for i, c in enumerate(ws[1], 1) if c.value}
    names = [str(ws.cell(r, col["Name"]).value or "").strip() for r in range(2, ws.max_row + 1)]
    row = max((r for r, n in enumerate(names, 2) if n), default=1)
    added = 0
    for name, company, role in PEOPLE:
        if name in names:  # contacted in an earlier run: back to the start, so every run has the same four
            r = names.index(name) + 2
            for header, value in (("Status", "Not contacted"), ("Last contact", None), ("Notes", None)):
                if header in col:
                    ws.cell(r, col[header], value)
        else:
            row, added = row + 1, added + 1
            for header, value in (("Name", name), ("Company", company), ("Role", role), ("Status", "Not contacted")):
                if header in col:
                    ws.cell(row, col[header], value)
    wb.save(path)
    return added


if __name__ == "__main__":
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "applicants.xlsx"
    print(f"    {seed(p)} people added to {p.name}")
