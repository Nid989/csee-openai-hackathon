"""PdfBook (T0024): the ExcelBook interface over a folder of PDF invoices (sensor/pdf.py).

Reads come from the parsed PDF; the only write is Status, stored in `<folder>/status.json`.
"""

from __future__ import annotations

import asyncio

from executor.excel import ExcelError
from sensor.pdf import PREFIX, PdfSource, folder_of, write_status


class PdfBook:
    def __init__(self, source_id: str) -> None:
        self.folder = folder_of(source_id)
        self.workbook = self.folder  # never an open Excel workbook: the API lane steps aside
        self.last_backend = "pdf"

    async def _record(self, record_id: str):
        try:
            snap = await asyncio.to_thread(PdfSource(PREFIX + self.folder).snapshot)
        except Exception as e:
            raise ExcelError(f"PDF folder not readable: {e}") from e
        rec = next((r for r in snap.records if r.id == record_id), None)
        if rec is None:
            raise ExcelError(f"invoice {record_id} not in {self.folder}")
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
            raise ExcelError(f"PDF: only Status can be written, not {header}")
        await self._record(record_id)
        try:
            await asyncio.to_thread(write_status, self.folder, record_id, value)
        except Exception as e:
            raise ExcelError(f"PDF status write failed: {e}") from e
        back = await self.read_cell(record_id, "Status")
        if back != value:
            raise ExcelError(f"wrote Status but the invoice shows {back!r}")
        return back
