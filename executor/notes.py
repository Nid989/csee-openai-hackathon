"""NotesBook (T0018): the ExcelBook interface over an Apple Notes folder (sensor/notes.py).

ExcelDriver and the Excel API adapter work on it unchanged: reads come from the note, the only
write is Status, which puts ✅ in front of the note's title ("Posted").
"""

from __future__ import annotations

import asyncio

from executor.excel import ExcelError
from sensor.notes import PREFIX, NotesSource, folder_of, mark_done


class NotesBook:
    def __init__(self, source_id: str) -> None:
        self.folder = folder_of(source_id)
        self.workbook = self.folder  # never an open Excel workbook: the API lane steps aside
        self.last_backend = "notes"

    async def _record(self, record_id: str):
        try:
            snap = await asyncio.to_thread(NotesSource(PREFIX + self.folder).snapshot)
        except Exception as e:
            raise ExcelError(f"Notes not readable: {e}") from e
        rec = next((r for r in snap.records if r.id == record_id), None)
        if rec is None:
            raise ExcelError(f"note {record_id} not in {self.folder}")
        return rec

    async def read_cell(self, record_id: str, header: str, row_hint: int | None = None) -> str:
        rec = await self._record(record_id)
        return next((v for k, v in rec.fields.items() if k.lower() == header.lower()), "")

    async def write_field(
        self,
        record_id: str,
        header: str,
        value: str,
        row_hint: int | None = None,
        name: str | None = None,
    ) -> str:
        if header.lower() != "status":
            raise ExcelError(f"Notes: only Status can be written, not {header}")
        rec = await self._record(record_id)
        if rec.status:  # already ✅
            return rec.status
        try:
            await asyncio.to_thread(mark_done, self.folder, record_id, rec.fields.get("Title", ""))
        except Exception as e:
            raise ExcelError(f"Notes write failed: {e}") from e
        back = await self.read_cell(record_id, "Status")
        if not back:
            raise ExcelError("wrote Status but the note shows no ✅")
        return back
