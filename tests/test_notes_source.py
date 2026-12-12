"""Apple Notes as a record source (T0018), without Notes: AppleScript output is faked."""

import asyncio

import pytest

from executor import notes as exnotes
from executor.excel import ExcelError
from sensor import notes
from sensor.observer import SensorImpl
from sensor.schema import Scope

US, RS = "\x1f", "\x1e"
RAW = (
    f"x-coredata://A/ICNote/p12{US}✅ Hiring{US}✅ Hiring\nWe are hiring a data engineer.{RS}"
    f"x-coredata://A/ICNote/p13{US}Tip{US}Tip\nWrite the steps down the second time.{RS}"
)


def snap():
    return notes.parse(RAW, "Post ideas")


def test_parse_notes_as_records():
    s = snap()
    assert s.source_id == "notes:Post ideas" and s.columns == ["Title", "Text", "Status"]
    assert [(r.id, r.status, r.fields["Title"]) for r in s.records] == [
        ("p12", "Posted", "Hiring"),
        ("p13", None, "Tip"),
    ]
    assert s.records[1].fields["Text"] == "Write the steps down the second time."


def test_match_clip_finds_note_and_field():
    ref, value = notes.match_clip(snap(), "  Write the steps down the second time. ")
    assert ref == {"source_id": "notes:Post ideas", "record_id": "p13", "field": "Text", "row": 3}
    assert value == "Write the steps down the second time."
    assert notes.match_clip(snap(), "my private diary")[0] is None


def test_sensor_emits_copy_with_record_ref_only_for_the_allowed_folder(monkeypatch):
    monkeypatch.setattr(notes.NotesSource, "snapshot", lambda self: snap())
    out, clip, count = [], ["Write the steps down the second time."], [1]
    sensor = SensorImpl(
        Scope(workbook="notes:Post ideas"),
        out.append,
        "s-test",
        clipboard_reader=lambda: clip[0],
        frontmost_provider=lambda: (notes.NOTES_BUNDLE_ID, "Notes"),
        pasteboard_count_provider=lambda: count[0],
    )
    sensor._running = True
    count[0] = 2
    asyncio.run(sensor.poll_notes_once())
    assert len(out) == 1
    o = out[0]
    assert (o.kind, o.app.name, o.app.app_class) == ("copy", "Notes", "spreadsheet")
    assert o.record_ref["record_id"] == "p13" and o.record_ref["field"] == "Text"
    assert o.clip_hash

    clip[0], count[0] = "my private diary", 3  # a note outside the folder: nothing recorded
    asyncio.run(sensor.poll_notes_once())
    assert len(out) == 1


def test_notes_book_reads_and_marks_posted(monkeypatch):
    marked = []
    state = {"raw": RAW}
    monkeypatch.setattr(
        notes.NotesSource, "snapshot", lambda self: notes.parse(state["raw"], "Post ideas")
    )

    def fake_mark(folder, rid, title):
        marked.append((folder, rid, title))
        state["raw"] = state["raw"].replace(f"p13{US}Tip", f"p13{US}✅ Tip")

    monkeypatch.setattr(exnotes, "mark_done", fake_mark)
    book = exnotes.NotesBook("notes:Post ideas")
    assert asyncio.run(book.read_cell("p13", "Text")) == "Write the steps down the second time."
    assert asyncio.run(book.write_field("p13", "Status", "Posted")) == "Posted"
    assert marked == [("Post ideas", "p13", "Tip")]
    with pytest.raises(ExcelError):
        asyncio.run(book.write_field("p13", "Text", "changed"))
