# ruff: noqa: E501
"""Excel write-back by HEADER NAME, never by column letter.

Backends:
  AppleScriptBackend  real Microsoft Excel via osascript. Never `activate`s, so focus stays put.
  OpenpyxlBackend     edits the .xlsx file directly; used when Excel is not running or the workbook
                      is not open in it (and in tests).
`ExcelBook` picks one per call and does the header/row mapping, so both behave the same.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
from pathlib import Path

from openpyxl import load_workbook

from executor.rules import norm

DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"
ID_HEADERS = ("leadid", "id", "lead id", "record id")
OSA_TIMEOUT = 25.0  # a first-time Automation permission prompt would block osascript; fail instead


class ExcelError(RuntimeError):
    pass


def parse_source_id(source_id: str) -> tuple[str, str | None]:
    """'excel:leads.xlsx!Leads' -> ('leads.xlsx', 'Leads')."""
    body = re.sub(r"^[a-z]+:", "", source_id)
    wb, _, sheet = body.partition("!")
    return wb, (sheet or None)


def excel_running() -> bool:
    return subprocess.run(["pgrep", "-x", "Microsoft Excel"], capture_output=True).returncode == 0


# ---------------------------------------------------------------- AppleScript

_READ = """
on run argv
  set wbName to item 1 of argv
  set shName to item 2 of argv
  set TB to character id 9
  set LF to character id 10
  tell application "Microsoft Excel"
    set ws to worksheet shName of workbook wbName
    set v to value of used range of ws
    set out to ""
    repeat with r in v
      set line_ to ""
      repeat with c in r
        set x to c
        if x is missing value then set x to ""
        set line_ to line_ & (x as text) & TB
      end repeat
      set out to out & line_ & LF
    end repeat
    return out
  end tell
end run
"""

_WRITE = """
on run argv
  set wbName to item 1 of argv
  set shName to item 2 of argv
  set r to (item 3 of argv) as integer
  set c to (item 4 of argv) as integer
  set val to item 5 of argv
  set doSave to (item 6 of argv) is "1"
  tell application "Microsoft Excel"
    set wb to workbook wbName
    set ws to worksheet shName of wb
    set tgt to get offset (range "A1" of ws) row offset (r - 1) column offset (c - 1)
    set value of tgt to val
    set rb to value of tgt
    if rb is missing value then set rb to ""
    if doSave then
      try
        save wb
      end try
    end if
    return rb as text
  end tell
end run
"""

_WRITE_MANY = """
on run argv
  set wbName to item 1 of argv
  set shName to item 2 of argv
  tell application "Microsoft Excel"
    set wb to workbook wbName
    set ws to worksheet shName of wb
    repeat with i from 3 to (count of argv) by 3
      set r to (item i of argv) as integer
      set c to (item (i + 1) of argv) as integer
      set tgt to get offset (range "A1" of ws) row offset (r - 1) column offset (c - 1)
      set value of tgt to (item (i + 2) of argv)
    end repeat
    try
      save wb
    end try
    return "ok"
  end tell
end run
"""

_LIST = 'tell application "Microsoft Excel" to return name of every workbook'
_FULLNAME = 'on run argv\ntell application "Microsoft Excel" to return full name of workbook (item 1 of argv)\nend run'


async def _osa(script: str, *args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "osascript", "-", *args,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(script.encode()), OSA_TIMEOUT)
    except TimeoutError as e:
        proc.kill()
        raise ExcelError(
            "osascript timed out: Excel may be waiting for an Automation permission prompt "
            "(System Settings > Privacy & Security > Automation)"
        ) from e
    if proc.returncode != 0:
        raise ExcelError(err.decode().strip() or "osascript failed")
    return out.decode().rstrip("\n")


def _split_table(text: str) -> list[list[str]]:
    rows = [line.split("\t")[:-1] for line in text.split("\n")]
    return [r for r in rows if r]


class AppleScriptBackend:
    name = "applescript"

    def __init__(self, workbook: str, sheet: str, save: bool = True) -> None:
        self.workbook, self.sheet, self.save = workbook, sheet, save

    @staticmethod
    async def available(workbook: str) -> bool:
        if not excel_running():
            return False
        try:
            names = await _osa(_LIST)
        except ExcelError:
            return False
        return workbook in [n.strip() for n in names.split(",")]

    async def read(self) -> list[list[str]]:
        return _split_table(await _osa(_READ, self.workbook, self.sheet))

    async def write(self, row: int, col: int, value: str) -> str:
        return await _osa(_WRITE, self.workbook, self.sheet, str(row), str(col), value, "1" if self.save else "0")

    async def write_many(self, cells: list[tuple[int, int, str]]) -> None:
        flat = [x for r, c, v in cells for x in (str(r), str(c), v)]
        await _osa(_WRITE_MANY, self.workbook, self.sheet, *flat)


# ---------------------------------------------------------------- openpyxl

class OpenpyxlBackend:
    name = "openpyxl"

    def __init__(self, path: Path, sheet: str) -> None:
        self.path, self.sheet = Path(path), sheet

    async def read(self) -> list[list[str]]:
        wb = load_workbook(self.path, read_only=True)
        try:
            ws = wb[self.sheet]
            return [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
        finally:
            wb.close()

    async def write(self, row: int, col: int, value: str) -> str:
        wb = load_workbook(self.path)
        try:
            ws = wb[self.sheet]
            ws.cell(row=row, column=col, value=value)
            wb.save(self.path)
            return str(ws.cell(row=row, column=col).value or "")
        finally:
            wb.close()


    async def write_many(self, cells: list[tuple[int, int, str]]) -> None:
        wb = load_workbook(self.path)
        try:
            ws = wb[self.sheet]
            for r, c, v in cells:
                ws.cell(row=r, column=c, value=v)
            wb.save(self.path)
        finally:
            wb.close()


# ---------------------------------------------------------------- header mapping

def header_index(table: list[list[str]], header: str) -> int:
    """1-based column of `header` in the first row, matched by name (case/space-insensitive)."""
    if not table:
        raise ExcelError("sheet is empty")
    want = norm(header)
    for i, h in enumerate(table[0]):
        if norm(h) == want:
            return i + 1
    raise ExcelError(f"no column named {header!r} (have: {', '.join(table[0])})")


def find_row(table: list[list[str]], record_id: str, fallback_row: int | None = None,
             name: str | None = None) -> int:
    """1-based sheet row of a record: by its ID column, else by the recorded row if the name agrees."""
    head = [norm(h) for h in table[0]] if table else []
    id_col = next((i for i, h in enumerate(head) if h in ID_HEADERS), None)
    if id_col is not None:
        for r, row in enumerate(table[1:], start=2):
            if id_col < len(row) and row[id_col].strip() == record_id:
                return r
        raise ExcelError(f"record {record_id!r} not found in the ID column")
    if fallback_row and 1 < fallback_row <= len(table):
        if name is None:
            return fallback_row
        name_col = head.index("name") if "name" in head else None
        if name_col is not None and norm(table[fallback_row - 1][name_col]) == norm(name):
            return fallback_row
    raise ExcelError(f"cannot locate record {record_id!r}")


class ExcelBook:
    def __init__(self, source_id: str, path: str | Path | None = None, prefer_excel: bool = True) -> None:
        self.workbook, sheet = parse_source_id(source_id)
        self.sheet = sheet or "Sheet1"
        self.path = Path(path) if path else None
        self.prefer_excel = prefer_excel
        self.last_backend = ""

    def _file(self) -> Path:
        if self.path:
            return self.path
        extra = [Path(os.environ["PET_WORKBOOK_DIR"])] if os.environ.get("PET_WORKBOOK_DIR") else []
        for base in (*extra, Path.cwd(), DEMO_DIR, Path.cwd() / "demo"):
            if (base / self.workbook).is_file():
                return base / self.workbook
        raise ExcelError(f"cannot find {self.workbook}: pass its path or put it in demo/")

    async def backend(self):
        if self.prefer_excel and await AppleScriptBackend.available(self.workbook):
            self.last_backend = "applescript"
            return AppleScriptBackend(self.workbook, self.sheet)
        self.last_backend = "openpyxl"
        return OpenpyxlBackend(self._file(), self.sheet)

    async def read_cell(self, record_id: str, header: str, row_hint: int | None = None) -> str:
        be = await self.backend()
        table = await be.read()
        col = header_index(table, header)
        row = find_row(table, record_id, row_hint)
        return table[row - 1][col - 1] if col <= len(table[row - 1]) else ""

    async def write_field(self, record_id: str, header: str, value: str, row_hint: int | None = None,
                          name: str | None = None) -> str:
        """Write `value` into the `header` column of the record's row; return the read-back text."""
        be = await self.backend()
        table = await be.read()
        col = header_index(table, header)
        row = find_row(table, record_id, row_hint, name)
        back = await be.write(row, col, value)
        if back != value:
            raise ExcelError(f"wrote {value!r} but read back {back!r}")
        return back

    async def set_column(self, header: str, values_by_id: dict[str, str], default: str = "") -> None:
        """Set `header` for every data row in one pass: the value for its ID, else `default`."""
        be = await self.backend()
        table = await be.read()
        col = header_index(table, header)
        head = [norm(h) for h in table[0]]
        id_col = next(i for i, h in enumerate(head) if h in ID_HEADERS)
        cells = []
        for r, row in enumerate(table[1:], start=2):
            rid = row[id_col].strip() if id_col < len(row) else ""
            if rid:
                cells.append((r, col, values_by_id.get(rid, default)))
        await be.write_many(cells)
