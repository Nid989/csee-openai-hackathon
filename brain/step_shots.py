"""T0031: real screenshots for the offer's step cards.

The notch offer shows each step as a card with a screenshot. They come from the cua-driver
recording of the CRM workflow (`use cases/crm/workflow/extract_step_shots.py` cuts them):
`steps/steps.json` + one JPEG per step. When that pack exists, the offer's steps become the
recorded steps and `frames` carries one data URL per step (same index).

PET_STEP_SHOTS=<dir> points at another pack, PET_STEP_SHOTS=off sends the mined chips as before.
"""

from __future__ import annotations

import base64
import json
import os
from functools import lru_cache
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "use cases" / "crm" / "workflow" / "steps"


@lru_cache(maxsize=4)
def _load(folder: str) -> tuple[tuple[dict, ...], tuple[str, ...]]:
    path = Path(folder)
    meta = path / "steps.json"
    if not meta.is_file():
        return (), ()
    steps, frames = [], []
    for s in json.loads(meta.read_text(encoding="utf-8")):
        img = path / s["file"]
        if not img.is_file():
            continue
        steps.append({"label": s["label"], "app": s.get("app", "browser")})
        frames.append("data:image/jpeg;base64," + base64.b64encode(img.read_bytes()).decode())
    return tuple(steps), tuple(frames)


def offer_shots(chips: list[dict]) -> tuple[list[dict], list[str]]:
    """(steps, frames) for pet:suggest: the recorded pack if there is one, else chips, no frames."""
    setting = os.environ.get("PET_STEP_SHOTS", "")
    if setting.lower() in {"off", "0", "no"}:
        return chips, []
    steps, frames = _load(setting or str(DEFAULT_DIR))
    return (list(steps), list(frames)) if steps else (chips, [])
