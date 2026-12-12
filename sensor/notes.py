"""Apple Notes as a record source (T0018, Flow B): one folder of notes = one table of records.

    source_id   "notes:<folder>"            e.g. "notes:Post ideas"
    record      one note: id = last part of the note id ("p123"), fields Title, Text, Status
    Status      "Posted" when the title starts with ✅ (the executor writes it that way)

Notes is treated like a spreadsheet by brain/ and executor/ (app_class "spreadsheet", name
"Notes"): a copy in a note becomes a `copy` with a record_ref, so the miner, the SOP writer and
the executor need no Notes-specific code. Never launches Notes: every call checks pgrep first.
"""

from __future__ import annotations

import subprocess
import time

from sensor.schema import AppRef, SourceRecord, SourceSnapshot

NOTES_BUNDLE_ID = "com.apple.Notes"
NOTES_APP = AppRef(bundle_id=NOTES_BUNDLE_ID, name="Notes", app_class="spreadsheet")
PREFIX = "notes:"
DONE = "✅"
COLUMNS = ["Title", "Text", "Status"]
_US, _RS = "\x1f", "\x1e"

_READ = """on run argv
  set fname to item 1 of argv
  set US to (ASCII character 31)
  set RS to (ASCII character 30)
  tell application "Notes"
    if not (exists folder fname) then return ""
    set out to ""
    repeat with n in notes of folder fname
      set out to out & (id of n) & US & (name of n) & US & (plaintext of n) & RS
    end repeat
    return out
  end tell
end run"""

_RENAME = """on run argv
  set fname to item 1 of argv
  set nid to item 2 of argv
  set newname to item 3 of argv
  tell application "Notes"
    repeat with n in notes of folder fname
      if (id of n) ends with nid then
        set name of n to newname
        return "ok"
      end if
    end repeat
  end tell
  return "missing"
end run"""


def is_notes_source(name: str | None) -> bool:
    return bool(name) and name.startswith(PREFIX)


def folder_of(source: str) -> str:
    return source.removeprefix(PREFIX)


def notes_running() -> bool:
    return subprocess.run(["pgrep", "-x", "Notes"], capture_output=True).returncode == 0


def _osa(script: str, *args: str, timeout: float = 8.0) -> str:
    p = subprocess.run(
        ["osascript", "-", *args], input=script, capture_output=True, text=True, timeout=timeout
    )
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "osascript failed")
    return p.stdout.rstrip("\n")


def parse(raw: str, folder: str) -> SourceSnapshot:
    """AppleScript output -> SourceSnapshot (pure, tested without Notes)."""
    records = []
    for i, chunk in enumerate(c for c in raw.split(_RS) if c.strip()):
        nid, name, plain = [*chunk.split(_US), "", "", ""][:3]
        done = name.strip().startswith(DONE)
        title = name.strip().removeprefix(DONE).strip()
        lines = plain.replace("\r", "\n").split("\n")
        if lines and lines[0].strip().removeprefix(DONE).strip() == title:
            lines = lines[1:]  # the first line of a note is its title
        text = "\n".join(lines).strip()
        rid = nid.strip().rsplit("/", 1)[-1]
        status = "Posted" if done else ""
        fields = {"Title": title, "Text": text, "Status": status}
        records.append(SourceRecord(id=rid, row=i + 2, fields=fields, status=status or None))
    return SourceSnapshot(
        source_id=f"{PREFIX}{folder}",
        revision=str(time.time()),
        columns=list(COLUMNS),
        records=records,
    )


class NotesSource:
    def __init__(self, source: str) -> None:
        self.folder = folder_of(source) if is_notes_source(source) else source

    def snapshot(self) -> SourceSnapshot:
        if not notes_running():
            raise RuntimeError("Notes is not running")
        return parse(_osa(_READ, self.folder), self.folder)


def mark_done(folder: str, record_id: str, title: str) -> None:
    """Status "Posted" in Notes: prefix the note's title with ✅."""
    if _osa(_RENAME, folder, record_id, f"{DONE} {title}") != "ok":
        raise RuntimeError(f"note {record_id} not found in {folder}")


def norm(s: str | None) -> str:
    return " ".join((s or "").split()).lower()


def match_clip(snap: SourceSnapshot, clip: str | None) -> tuple[dict | None, str | None]:
    """Which note (and field) a copied text came from: exact field, then text inside the note."""
    c = norm(clip)
    if not c:
        return None, None
    hit = None
    for r in snap.records:
        for field in ("Text", "Title"):
            v = norm(r.fields.get(field))
            if v and v == c:
                hit = (r, field)
                break
            if v and c in v and hit is None:
                hit = (r, field)
        if hit and norm(hit[0].fields.get(hit[1])) == c:
            break
    if hit is None:
        return None, None
    r, field = hit
    ref = {"source_id": snap.source_id, "record_id": r.id, "field": field, "row": r.row}
    return ref, r.fields.get(field)
