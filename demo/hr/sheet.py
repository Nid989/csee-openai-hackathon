"""The applicant sheet of the recruiting site as a real Excel file (T0030).

The site starts this by itself and creates demo/applicants.xlsx if it is missing. Once a second:
a status Lea typed in Excel shows on the site, and what changed on the site goes into Excel, but
only after her OK (site.allow_excel; the pet asks, or the button on the Applicants page). Until
then it is listed in `site._excel["pending"]` and Excel stays untouched. If both changed, the site
wins once it may write; before that, what Lea typed wins. Works in the open workbook when Excel
has it open, else in the file. Columns are found by name, so they may be moved; rows may be sorted.
New people: type a name and an open role in a free row and leave ID empty. They become applicants
with the status "Not contacted"; Marble offers to write to them. Someone who is already known is
not added twice.
After Lea contacted someone from the sheet, what she did not fill in herself (Status, Last contact,
and a follow-up day behind her Notes) is offered the same way. What she typed stays.
After a restart of the site the statuses in Excel stay; `__reset` sets the sheet back too.
Env: DEMO_HR_SHEET=off, or a path to another .xlsx.
"""

from __future__ import annotations

import asyncio
import os
import re
import threading
import time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from executor.excel import ExcelBook, ExcelError, excel_running, header_index
from executor.rules import norm

PATH = Path(__file__).resolve().parent.parent / "applicants.xlsx"
SHEET = "Applicants"
COLUMNS = {"ID": 8, "Name": 22, "Company": 22, "Role": 20, "Channel": 12, "Status": 40,
           "Last contact": 20, "Notes": 34}
NEEDED = ("ID", "Name", "Role", "Status")  # the others may be missing
TYPED = re.compile(r"E\d+$")  # ids of people who came from Excel
CHANNELS = {"linkedin_chat": "LinkedIn", "email": "Email", "team_chat": "Referral"}
EVERY_S = 1.0
NEXT = re.compile(r"(^| · )Follow up on [^·]* if no reply$")  # what we add to Notes


def plain(value: str) -> str:
    """One line of text, never a formula: names come from the public application page."""
    return " ".join(value.split()).lstrip("=+-@' ")


def create(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.append(list(COLUMNS))
    for cell, width in zip(ws[1], COLUMNS.values(), strict=True):
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A2"
    wb.save(path)


class Sync:
    def __init__(self, site, path: Path = PATH, prefer_excel: bool = True) -> None:
        self.site, self.path = site, Path(path)
        self.book = ExcelBook(f"excel:{self.path.name}!{SHEET}", self.path, prefer_excel)
        self.run = ""
        self.seen: set[tuple[str, ...]] = set()  # new rows of the last look: still being typed?
        self.first: dict[str, str] = {}  # status of people from Excel when we first saw them
        self.problems: list[str] = []
        self.typed: dict[str, str] = {}  # name -> id, for rows whose ID is not in Excel yet
        # case id -> the status both sides had last. None = the site's value must go out first.
        self.base: dict[str, str | None] = {}
        # (case id, column) -> what we wrote there: once, if Lea deletes it that is her choice
        self.wrote: dict[tuple[str, str], str] = {}

    async def once(self) -> None:
        if time.time() < self.site._excel["hold"]:
            return
        created = not self.path.exists()
        if created:
            create(self.path)
        run, people = self.site.sheet_rows()
        backend = await self.book.backend()
        lock = self.path.with_name(f"~${self.path.name}")
        maybe_open = self.book.prefer_excel and lock.exists() and excel_running()
        if backend.name == "openpyxl" and maybe_open:
            raise ExcelError("Excel is busy")  # open there but not answering: never write behind it
        table = await backend.read()
        if any(len(row) != len(table[0]) for row in table):
            raise ExcelError("a cell has a line break")  # the rows could not be told apart safely
        have = {norm(h) for h in table[0]}
        col = {name: header_index(table, name) for name in COLUMNS
               if name in NEEDED or norm(name) in have}

        def cell(row: int, name: str) -> str:
            return table[row - 1][col[name] - 1].strip() if name in col else ""

        cells: list[tuple[int, int, str]] = []
        excel = [list(row) for row in table]  # as it really is; `table` is how we read it

        def put(row: int, name: str, value: str) -> None:
            if name in col:
                cells.append((row, col[name], value))
                if row <= len(table):
                    table[row - 1][col[name] - 1] = value

        rows = range(2, len(table) + 1)
        blank = [r for r in rows if not any(v.strip() for v in table[r - 1])]
        if self.run and run != self.run:  # the site was reset: the sheet goes back to the start too
            self.base = {i: None for i, p in people.items() if p["status"] is not None}
            self.wrote.clear()
            for r in rows:
                i = cell(r, "ID")
                if TYPED.match(i):  # Lea's own rows stay, as they were at the start
                    put(r, "Status", self.first.get(i, cell(r, "Status")))
                    put(r, "Notes", NEXT.sub("", cell(r, "Notes")))
                    put(r, "Last contact", "")
                elif i in self.base:
                    put(r, "Last contact", "")
                elif i in people or (i[:1] == "N" and i[1:].isdigit()):
                    cells += [(r, c, "") for c in col.values()]
                    table[r - 1] = [""] * len(table[0])
                    blank.append(r)
        self.run = run
        self.table, self.col = table, col
        self._new_people(people, rows, cell)
        now, people = self.site.sheet_rows()
        if now != run:
            return  # reset just now: the next look handles it
        blank.sort()
        end = len(table)
        auto, granted = self.site._excel["auto"], set(self.site._excel["ok"])
        pending, wrote = [], {}
        for i, p in people.items():
            row = self._row(i, p, rows, cell)
            status = None if p["status"] is None else plain(p["status"])
            if row is None:
                if status is None:
                    continue
                if not (auto or created or i in granted):
                    pending.append({"case": i, "name": p["name"], "to": status,
                                    "status": status, "fields": {"Status": status}})
                    continue
                if blank:
                    row = blank.pop(0)
                else:
                    row = end = end + 1
                new = {"ID": i, "Name": p["name"], "Company": p["company"], "Role": p["role"],
                       "Channel": CHANNELS.get(p["channel"], p["channel"]),
                       "Status": status, "Last contact": p["contact"]}
                for name, v in new.items():
                    put(row, name, plain(v))
                continue
            missing: dict[str, str] = {}
            there = cell(row, "Status")
            base = self.base.get(i, status)
            # after a reset the site's start value goes out without a question
            may = auto or i in granted or (i in self.base and base is None)
            if there == status:
                self.base[i] = status
            elif status is None or base == status or (not may and there != base):
                self.site.set_status(run, i, p["status"], there)  # Lea changed it in Excel
                self.base[i] = there
            elif may:
                put(row, "Status", status)
            else:
                missing["Status"] = status
            missing |= self._left_open(i, p, row, cell)
            if not may:
                if "Status" in missing or (missing and TYPED.match(i)):
                    pending.append({"case": i, "name": p["name"], "status": status,
                                    "to": next(iter(missing.values())), "fields": missing})
                continue
            for name, value in missing.items():
                put(row, name, value)
                wrote[i, name] = value
            for name in ("ID", "Channel", "Status"):  # what we only noted in our copy so far
                if name in col and excel[row - 1][col[name] - 1].strip() != cell(row, name):
                    put(row, name, cell(row, name))
            if i in granted and not any(r == row for r, _, _ in cells):
                self.site._excel["ok"].discard(i)  # done: the next change needs a new OK
        self.site._excel["pending"] = pending
        if cells:
            # in Excel a leading ' means text, so nothing turns into a date or a number
            mark = "'" if backend.name == "applescript" else ""
            await backend.write_many([(r, c, v and mark + v) for r, c, v in cells])
        self.wrote |= wrote

    def _left_open(self, i: str, p: dict, row: int, cell) -> dict[str, str]:
        """What a contact should have left in this row, but Lea has not filled in."""
        out = {}
        when, then, notes = cell(row, "Last contact"), p["next"], cell(row, "Notes")
        ours = self.wrote.get((i, "Last contact"))
        if p["contact"] and p["contact"] not in (when, ours) and when in ("", ours):
            out["Last contact"] = p["contact"]
        if then and (i, "Notes") not in self.wrote and not NEXT.search(notes):
            out["Notes"] = f"{notes} · {then}" if notes else then
        return {k: v for k, v in out.items() if k in self.col}

    def _new_people(self, people: dict, rows, cell) -> None:
        """Rows Lea typed herself become applicants. Their ID goes into Excel with the first
        change she allows; until then we know them by name."""
        def note(row: int, name: str, value: str) -> None:
            if name in self.col:
                self.table[row - 1][self.col[name] - 1] = value

        roles = self.site.INFO["roles"]
        by_name = {norm(k): k for k in roles} | {norm(v["title"]): k for k, v in roles.items()}
        known = {norm(p["name"]): i for i, p in people.items()}
        ids = [cell(r, "ID") for r in rows] + list(people) + list(self.typed.values())
        last = max((int(i[1:]) for i in ids if TYPED.match(i)), default=0)
        seen, self.problems = set(), []
        here = set()
        for r in rows:
            i, name = cell(r, "ID"), cell(r, "Name")
            if name and not i and norm(name) not in here:
                i = self.typed.get(norm(name), "")
            if not name or (i and not TYPED.match(i)):
                continue
            role = by_name.get(norm(cell(r, "Role")))
            if role is None:
                if cell(r, "Role"):
                    self.problems.append(f"row {r}: “{cell(r, 'Role')}” is not an open role")
                continue
            if known.get(norm(name), i or None) != (i or None):
                self.problems.append(f"row {r}: {name} is already an applicant")
                continue
            if not i:
                row = (name, cell(r, "Company"), role, cell(r, "Channel"), cell(r, "Notes"))
                seen.add(row)
                if row not in self.seen:
                    continue  # maybe still being typed: take it at the next look
                last += 1
                i = f"E{last:02}"
                self.typed[norm(name)] = i
            here.add(norm(name))
            known[norm(name)] = i
            note(r, "ID", i)
            if not cell(r, "Status"):
                note(r, "Status", self.site.NOT_CONTACTED)
            mail = "mail" in norm(cell(r, "Channel"))
            if not cell(r, "Channel"):
                note(r, "Channel", CHANNELS["linkedin_chat"])
            self.first.setdefault(i, cell(r, "Status"))
            self.site.lead(i, {"applicant": name, "current_company": cell(r, "Company"),
                               "notes": cell(r, "Notes"), "role": role,
                               "channel": "email" if mail else "linkedin_chat"}, cell(r, "Status"))
        self.seen = seen
        for name in [n for n in self.typed if n not in here]:  # renamed or deleted in Excel
            self.site.forget(self.typed.pop(name))

    def _row(self, i: str, p: dict, rows, cell) -> int | None:
        mine = [r for r in rows if cell(r, "ID") == i]
        for r in mine:
            if cell(r, "Name") == plain(p["name"]):
                return r
        # N01 is given out again after a restart: another name there is another person
        return mine[0] if mine and (i in self.base or i[0] != "N") else None

    def loop(self) -> None:
        said = ""
        while True:
            try:
                asyncio.run(self.once())
                note = "; ".join([f"In step with {self.path.name}", *self.problems])
            except Exception as err:  # Excel closed, a cell being edited, a column gone: try again
                note = f"Not in step with {self.path.name}: {err}"
            self.site._sheet["note"] = note
            if note != said:
                print(note, flush=True)
                said = note
            time.sleep(EVERY_S)


def start() -> None:
    import sys

    from demo.hr import site

    # `python -m demo.hr.site` runs as __main__: that copy holds the state, not the imported one
    main = sys.modules["__main__"]
    live = main if getattr(main, "sheet_rows", None) else site
    path = os.environ.get("DEMO_HR_SHEET", "on")
    sync = Sync(live, PATH if path == "on" else Path(path))
    threading.Thread(target=sync.loop, daemon=True).start()
