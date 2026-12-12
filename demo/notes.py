"""Flow B data in Apple Notes (T0018): the post ideas of demo/feed.py as notes in one folder.

    uv run python -m demo.notes            # "Post ideas": 5 notes, 2 marked ✅ (posted)
    uv run python -m demo.notes --clean    # same, none marked

Only touches notes in that folder whose title is one of the demo topics; other notes stay.
Deleted notes go to Notes' "Recently Deleted".
"""

from __future__ import annotations

import argparse
import html
import os

from demo.feed import DONE_BY_HAND, IDEAS
from sensor.notes import DONE, _osa

FOLDER = os.getenv("PET_NOTES_FOLDER", "Post ideas")

_SEED = """on run argv
  set fname to item 1 of argv
  set n to (count of argv - 1) div 2
  tell application "Notes"
    if not (exists folder fname) then make new folder with properties {name:fname}
    set f to folder fname
    repeat with i from 1 to n
      set t to item (2 * i) of argv
      set b to item (2 * i + 1) of argv
      set oldIds to id of (notes of f whose name is t or name is ("✅ " & t))
      repeat with oid in oldIds
        delete note id oid
      end repeat
      make new note at f with properties {body:b}
    end repeat
  end tell
  return "ok"
end run"""


def seed(clean: bool = False) -> None:
    args: list[str] = []
    for i, (_pid, topic, text) in enumerate(reversed(IDEAS)):  # newest note shows first
        done = (len(IDEAS) - 1 - i) < DONE_BY_HAND and not clean
        title = f"{DONE} {topic}" if done else topic
        args += [topic, f"<div><h1>{html.escape(title)}</h1></div><div>{html.escape(text)}</div>"]
    _osa(_SEED, FOLDER, *args, timeout=30)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", action="store_true", help="no idea marked as posted")
    seed(ap.parse_args().clean)
    print(f'Notes folder "{FOLDER}": {len(IDEAS)} post ideas')
