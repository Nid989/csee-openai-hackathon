# ruff: noqa: E501
"""Action ledger: a JSON file keyed by run_id + record_id that prevents a second send.

Entries carry `source` + `record_id`, so `sent_elsewhere` blocks a send that ANY earlier run
verified (not only the same run_id).

States: pending (about to click Send) -> verified | unknown. A record that is pending or unknown is
never sent again blindly; the executor reconciles it against the page first. `status_written` marks
that "Sent" reached the spreadsheet, so a resumed run only writes the missing cell.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

DEFAULT_PATH = Path(os.environ.get("PET_LEDGER", Path(__file__).parent / ".state" / "ledger.json"))


class Ledger:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else DEFAULT_PATH
        self._lock = threading.Lock()
        self._data: dict[str, dict] = {}
        try:
            self._data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self._data = {}

    @staticmethod
    def key(run_id: str, record_id: str) -> str:
        return f"{run_id}:{record_id}"

    def get(self, run_id: str, record_id: str) -> dict | None:
        with self._lock:
            entry = self._data.get(self.key(run_id, record_id))
            return dict(entry) if entry else None

    def can_send(self, run_id: str, record_id: str) -> bool:
        """True only when this record has no entry: pending/unknown/verified all block a send."""
        return self.get(run_id, record_id) is None

    def sent_elsewhere(self, source_id: str, record_id: str, run_id: str | None = None) -> bool:
        """True when another run already has a verified send for this record of this source: a
        new run must skip it, even if that run's Status write failed."""
        with self._lock:
            return any(
                e.get("state") == "verified" and e.get("source") == source_id
                and e.get("record") == record_id and k != self.key(run_id or "", record_id)
                for k, e in self._data.items()
            )

    def mark(self, run_id: str, record_id: str, state: str, **extra: object) -> dict:
        with self._lock:
            k = self.key(run_id, record_id)
            entry = {**self._data.get(k, {}), **extra, "state": state, "ts": int(time.time() * 1000)}
            self._data[k] = entry
            self._flush()
            return dict(entry)

    def discard(self, run_id: str, record_id: str) -> None:
        """Forget an entry (only for 'the click never happened')."""
        with self._lock:
            if self._data.pop(self.key(run_id, record_id), None) is not None:
                self._flush()

    def _flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w") as f:
            json.dump(self._data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.path)
