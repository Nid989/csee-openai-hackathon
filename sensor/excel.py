"""Excel SourceAdapter + live AppleScript workbook reader (PLAN_Reconciled_V2 §5, §8 T0007).

Reads headers, rows, and active cell selection from an open Microsoft Excel workbook via
AppleScript (`osascript`), matching fields by header name and binding stable record IDs from
`LeadID` (falling back to 1-based Excel row numbers). When Excel is not running, the target
workbook is not open in Excel, or AppleScript automation is unavailable, falls back to reading
the `.xlsx` file from the given path or `demo/` via `openpyxl`.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import openpyxl

from sensor.schema import SourceRecord, SourceSnapshot

REPO_ROOT = Path(__file__).resolve().parent.parent

_GS = "\x1d"  # Group separator between metadata and grid
_RS = "\x1e"  # Row separator
_US = "\x1f"  # Cell / field separator

# Single bulk AppleEvent query (`string value of used range`) so polling takes ~25 ms.
_EXCEL_POLL_APPLESCRIPT = """
on run argv
    set targetWb to item 1 of argv
    set targetSheetName to item 2 of argv
    set requireFront to (item 3 of argv is "1")

    if not (application "Microsoft Excel" is running) then
        return ""
    end if

    set GS to character id 29
    set RS to character id 30
    set US to character id 31

    tell application "Microsoft Excel"
        if (count of workbooks) is 0 then return ""

        set activeWb to active workbook
        set activeWbName to ""
        if activeWb is not missing value then
            set activeWbName to name of activeWb
        end if

        set matchedWb to missing value
        if targetWb is "" then
            set matchedWb to activeWb
        else
            set targetStem to targetWb
            if targetStem ends with ".xlsx" then
                set targetStem to text 1 thru -6 of targetStem
            else if targetStem ends with ".xls" then
                set targetStem to text 1 thru -5 of targetStem
            end if

            ignoring case
                if activeWb is not missing value then
                    if (activeWbName is targetWb) or (activeWbName is targetStem) then
                        set matchedWb to activeWb
                    end if
                end if
                if (matchedWb is missing value) and (not requireFront) then
                    repeat with wb in workbooks
                        set n to name of wb
                        if (n is targetWb) or (n is targetStem) then
                            set matchedWb to wb
                            exit repeat
                        end if
                    end repeat
                end if
            end ignoring
        end if

        if matchedWb is missing value then return ""
        set wbName to name of matchedWb
        set isFrontWb to (activeWb is not missing value) and (wbName is activeWbName)
        if requireFront and (not isFrontWb) then return ""

        set activeSh to active sheet of matchedWb
        set activeShName to ""
        if activeSh is not missing value then
            set activeShName to name of activeSh
        end if

        set matchedSheet to missing value
        if targetSheetName is "" then
            set matchedSheet to activeSh
            if matchedSheet is missing value then
                set matchedSheet to worksheet 1 of matchedWb
            end if
        else
            ignoring case
                if (activeSh is not missing value) and (activeShName is targetSheetName) then
                    set matchedSheet to activeSh
                else if not requireFront then
                    repeat with sh in worksheets of matchedWb
                        if (name of sh) is targetSheetName then
                            set matchedSheet to sh
                            exit repeat
                        end if
                    end repeat
                end if
            end ignoring
        end if

        if matchedSheet is missing value then return ""
        set shName to name of matchedSheet
        if requireFront and (targetSheetName is not "") then
            ignoring case
                if activeShName is not targetSheetName then return ""
            end ignoring
        end if

        set selRow to 0
        set selCol to 0
        if isFrontWb and (shName is activeShName) then
            try
                set selObj to selection
                if selObj is not missing value then
                    set selRow to first row index of selObj
                    set selCol to first column index of selObj
                end if
            end try
        end if

        set ur to used range of matchedSheet
        set wbFullPath to ""
        try
            set rawFull to full name of matchedWb
            if rawFull is not missing value and rawFull is not "" then
                if rawFull starts with "/" then
                    set wbFullPath to rawFull
                else
                    set wbFullPath to POSIX path of rawFull
                end if
            end if
        end try
        if ur is missing value then
            set metaOnly to wbName & US & shName & US & "1" & US & "1"
            set metaOnly to metaOnly & US & (selRow as text) & US & (selCol as text)
            if isFrontWb then
                return metaOnly & US & "1" & US & wbFullPath & GS
            else
                return metaOnly & US & "0" & US & wbFullPath & GS
            end if
        end if

        set startRow to first row index of ur
        set startCol to first column index of ur
        set rowCount to count of rows of ur
        set colCount to count of columns of ur
        set vals to string value of ur

        set frontFlag to "0"
        if isFrontWb then set frontFlag to "1"
        set meta to wbName & US & shName & US & (startRow as text) & US & (startCol as text)
        set meta to meta & US & (selRow as text) & US & (selCol as text) & US & frontFlag
        set meta to meta & US & wbFullPath

        if (vals is missing value) or (rowCount is 0) or (colCount is 0) then
            return meta & GS
        end if

        set savedTID to AppleScript's text item delimiters
        set rowLines to {}
        if class of vals is not list then
            set end of rowLines to (vals as text)
        else if (count of vals) is 0 then
            -- leave empty
        else if class of (item 1 of vals) is not list then
            set cellTexts to {}
            repeat with c in vals
                if c is missing value then
                    set end of cellTexts to ""
                else
                    set end of cellTexts to (c as text)
                end if
            end repeat
            set AppleScript's text item delimiters to US
            set end of rowLines to (cellTexts as text)
        else
            repeat with r in vals
                set cellTexts to {}
                repeat with c in r
                    if c is missing value then
                        set end of cellTexts to ""
                    else
                        set end of cellTexts to (c as text)
                    end if
                end repeat
                set AppleScript's text item delimiters to US
                set end of rowLines to (cellTexts as text)
            end repeat
        end if

        set AppleScript's text item delimiters to RS
        set bodyText to (rowLines as text)
        set AppleScript's text item delimiters to savedTID
        return meta & GS & bodyText
    end tell
end run
"""


@dataclass(frozen=True)
class ExcelLiveState:
    workbook_name: str
    sheet_name: str
    is_front_workbook: bool
    sel_row: int | None
    sel_col: int | None
    header_row: int
    col_headers: dict[int, str]  # 1-based Excel col index -> header name
    snapshot: SourceSnapshot
    workbook_full_path: str | None = None

    def record_ref_at(self, row: int | None, col: int | None) -> tuple[dict[str, Any] | None, str]:
        """Resolve `(row, col)` (1-based) to `(record_ref, cell_text)`."""
        if row is None or col is None or row <= self.header_row:
            return None, ""
        field_name = self.col_headers.get(col)
        if not field_name:
            return None, ""
        for rec in self.snapshot.records:
            if rec.row == row:
                ref = {
                    "source_id": self.snapshot.source_id,
                    "record_id": rec.id,
                    "field": field_name,
                    "row": row,
                }
                return ref, rec.fields.get(field_name, "")
        ref = {
            "source_id": self.snapshot.source_id,
            "record_id": str(row),
            "field": field_name,
            "row": row,
        }
        return ref, ""


def is_excel_running() -> bool:
    """Check if Microsoft Excel is currently running without launching it."""
    try:
        from AppKit import NSWorkspace  # type: ignore[import-untyped]
        from CoreFoundation import (  # type: ignore[import-untyped]
            CFRunLoopRunInMode,
            kCFRunLoopDefaultMode,
        )

        CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.0, False)
        apps = NSWorkspace.sharedWorkspace().runningApplications()
        return any(app.bundleIdentifier() == "com.microsoft.Excel" for app in apps)
    except Exception:
        res = subprocess.run(
            ["pgrep", "-x", "Microsoft Excel"],
            capture_output=True,
            check=False,
        )
        return res.returncode == 0


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).replace("\r\n", "\n").replace("\r", "\n").strip()


def _find_lead_id_column(columns: list[str]) -> str | None:
    if "LeadID" in columns:
        return "LeadID"
    for col in columns:
        normalized = col.lower().replace("_", "").replace(" ", "").replace("-", "")
        if normalized == "leadid":
            return col
    return None


def _find_status_column(columns: list[str]) -> str | None:
    if "Status" in columns:
        return "Status"
    for col in columns:
        if col.lower() == "status":
            return col
    return None


def build_snapshot_from_grid(
    workbook_name: str,
    sheet_name: str,
    start_row: int,
    start_col: int,
    grid: list[list[str]],
) -> tuple[SourceSnapshot, int, dict[int, str]]:
    """Build a `SourceSnapshot` from a 2D cell string grid and its 1-based origin."""
    canonical_wb = Path(workbook_name).name
    if not canonical_wb.lower().endswith((".xlsx", ".xls", ".xlsm", ".csv")):
        canonical_wb = f"{canonical_wb}.xlsx"
    source_id = f"excel:{canonical_wb}!{sheet_name}"

    header_offset: int | None = None
    for idx, row in enumerate(grid):
        if any(cell.strip() for cell in row):
            header_offset = idx
            break

    if header_offset is None:
        empty_rev = hashlib.sha256(f"{source_id}:empty".encode()).hexdigest()[:12]
        snap = SourceSnapshot(source_id=source_id, revision=empty_rev, columns=[], records=[])
        return snap, start_row, {}

    header_excel_row = start_row + header_offset
    header_cells = grid[header_offset]

    col_pairs: list[tuple[int, str]] = []
    seen_headers: set[str] = set()
    for col_offset, raw_header in enumerate(header_cells):
        h = raw_header.strip()
        if not h or h in seen_headers:
            continue
        seen_headers.add(h)
        col_pairs.append((col_offset, h))

    columns = [h for _, h in col_pairs]
    col_headers = {start_col + col_offset: h for col_offset, h in col_pairs}
    lead_id_col = _find_lead_id_column(columns)
    status_col = _find_status_column(columns)

    records: list[SourceRecord] = []
    seen_ids: set[str] = set()
    for rel_idx, row in enumerate(grid[header_offset + 1 :], start=1):
        excel_row = header_excel_row + rel_idx
        fields: dict[str, str] = {}
        has_any_value = False
        for col_offset, header_name in col_pairs:
            cell_val = row[col_offset].strip() if col_offset < len(row) else ""
            fields[header_name] = cell_val
            if cell_val:
                has_any_value = True

        if not has_any_value:
            continue

        raw_id = fields.get(lead_id_col, "").strip() if lead_id_col else ""
        rec_id = raw_id if raw_id else str(excel_row)
        if rec_id in seen_ids:
            rec_id = f"{rec_id}#{excel_row}"
        seen_ids.add(rec_id)

        raw_status = fields.get(status_col, "").strip() if status_col else ""
        status = raw_status or None
        records.append(SourceRecord(id=rec_id, row=excel_row, fields=fields, status=status))

    digest_payload = json.dumps(
        {
            "source_id": source_id,
            "columns": columns,
            "records": [
                {"id": r.id, "row": r.row, "fields": r.fields, "status": r.status}
                for r in records
            ],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    revision = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()[:12]
    snap = SourceSnapshot(
        source_id=source_id,
        revision=revision,
        columns=columns,
        records=records,
    )
    return snap, header_excel_row, col_headers


def parse_applescript_output(raw: str, requested_workbook: str) -> ExcelLiveState | None:
    """Parse serialized output from `_EXCEL_POLL_APPLESCRIPT`."""
    cleaned = raw.strip("\r\n")
    if not cleaned or _GS not in cleaned:
        return None
    meta_part, body_part = cleaned.split(_GS, 1)
    meta_fields = meta_part.split(_US)
    if len(meta_fields) < 7:
        return None

    wb_name, sheet_name, start_row_s, start_col_s, sel_row_s, sel_col_s, front_s = meta_fields[:7]
    wb_full_path = (
        meta_fields[7].strip() if len(meta_fields) >= 8 and meta_fields[7].strip() else None
    )
    start_row = max(1, int(start_row_s or "1"))
    start_col = max(1, int(start_col_s or "1"))
    sel_row_num = int(sel_row_s or "0")
    sel_col_num = int(sel_col_s or "0")
    sel_row = sel_row_num if sel_row_num > 0 else None
    sel_col = sel_col_num if sel_col_num > 0 else None
    is_front = front_s == "1"

    grid: list[list[str]] = []
    if body_part:
        for row_line in body_part.split(_RS):
            grid.append([c.strip() for c in row_line.split(_US)])

    effective_wb = Path(requested_workbook).name if requested_workbook else wb_name
    snap, header_row, col_headers = build_snapshot_from_grid(
        workbook_name=effective_wb or wb_name,
        sheet_name=sheet_name,
        start_row=start_row,
        start_col=start_col,
        grid=grid,
    )
    return ExcelLiveState(
        workbook_name=Path(effective_wb or wb_name).name,
        sheet_name=sheet_name,
        is_front_workbook=is_front,
        sel_row=sel_row,
        sel_col=sel_col,
        header_row=header_row,
        col_headers=col_headers,
        snapshot=snap,
        workbook_full_path=wb_full_path,
    )


def poll_excel_live(
    workbook: str,
    sheet: str | None = None,
    *,
    require_frontmost_workbook: bool = False,
    timeout: float = 2.5,
) -> ExcelLiveState | None:
    """Query open Microsoft Excel via `osascript`. Returns `None` if not running/open/allowed."""
    if not is_excel_running():
        return None

    wb_basename = Path(workbook).name if workbook else ""
    sheet_arg = sheet or ""
    front_arg = "1" if require_frontmost_workbook else "0"
    try:
        proc = subprocess.run(
            [
                "osascript",
                "-e",
                _EXCEL_POLL_APPLESCRIPT,
                "--",
                wb_basename,
                sheet_arg,
                front_arg,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    if proc.returncode != 0 or not proc.stdout:
        return None
    state = parse_applescript_output(proc.stdout, workbook)
    if state is None:
        return None

    # If caller gave an explicit path to a file on disk, verify it's not a different file
    # that merely shares the same basename as an open Excel workbook.
    given = Path(workbook) if workbook else None
    if (
        given is not None
        and given.parent != Path(".")
        and given.is_file()
        and state.workbook_full_path
    ):
        try:
            if Path(state.workbook_full_path).resolve() != given.resolve():
                return None
        except OSError:
            pass
    return state


def resolve_workbook_path(workbook: str) -> Path:
    """Locate an `.xlsx` file at the given path or under `demo/`."""
    given = Path(workbook)
    basename = given.name
    candidates = [
        given,
        Path("demo") / basename,
        REPO_ROOT / "demo" / basename,
        REPO_ROOT / given,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"Workbook {workbook!r} is not open in Excel and was not found at "
        f"{[str(c) for c in candidates]}"
    )


def read_openpyxl_snapshot(workbook: str, sheet: str | None = None) -> SourceSnapshot:
    """Fallback `.xlsx` reader using `openpyxl`."""
    path = resolve_workbook_path(workbook)
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        if not wb.sheetnames:
            snap, _, _ = build_snapshot_from_grid(path.name, sheet or "Sheet1", 1, 1, [])
            return snap

        resolved_sheet: str | None = None
        if sheet:
            if sheet in wb.sheetnames:
                resolved_sheet = sheet
            else:
                lower_target = sheet.lower()
                for name in wb.sheetnames:
                    if name.lower() == lower_target:
                        resolved_sheet = name
                        break
            if resolved_sheet is None:
                raise KeyError(f"Sheet {sheet!r} not found in {path.name} ({wb.sheetnames})")
        else:
            resolved_sheet = wb.active.title if wb.active is not None else wb.sheetnames[0]

        ws = wb[resolved_sheet]
        raw_rows = list(ws.iter_rows(values_only=True))
        min_row = ws.min_row or 1
        min_col = ws.min_column or 1
        grid = [[_clean_cell(cell) for cell in row] for row in raw_rows]
    finally:
        wb.close()

    snap, _, _ = build_snapshot_from_grid(
        workbook_name=path.name,
        sheet_name=resolved_sheet,
        start_row=min_row,
        start_col=min_col,
        grid=grid,
    )
    return snap


class ExcelSourceImpl:
    """Excel `SourceAdapter`: reads live open workbook via AppleScript, fallback to `openpyxl`."""

    def __init__(self, workbook: str, sheet: str | None = None) -> None:
        self.workbook = workbook
        self.sheet = sheet

    def snapshot(self) -> SourceSnapshot:
        live = poll_excel_live(
            self.workbook,
            self.sheet,
            require_frontmost_workbook=False,
        )
        if live is not None:
            return live.snapshot
        return read_openpyxl_snapshot(self.workbook, self.sheet)
