"""T0031: recorded step screenshots on the offer."""

import json

import pytest

from brain import step_shots

CHIPS = [{"label": "Copy Name", "app": "sheet"}]


def _pack(tmp_path):
    (tmp_path / "01.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "02.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "steps.json").write_text(
        json.dumps(
            [
                {"label": "Copy company name", "app": "browser", "file": "01.jpg"},
                {"label": "Save the company", "app": "browser", "file": "02.jpg"},
                {"label": "Missing image", "app": "browser", "file": "03.jpg"},
            ]
        )
    )


def test_pack_replaces_chips_with_recorded_steps(tmp_path, monkeypatch):
    _pack(tmp_path)
    monkeypatch.setenv("PET_STEP_SHOTS", str(tmp_path))
    steps, frames = step_shots.offer_shots(CHIPS)
    assert [s["label"] for s in steps] == ["Copy company name", "Save the company"]
    assert len(frames) == 2 and frames[0].startswith("data:image/jpeg;base64,")


def test_off_or_no_pack_keeps_chips(tmp_path, monkeypatch):
    monkeypatch.setenv("PET_STEP_SHOTS", "off")
    assert step_shots.offer_shots(CHIPS) == (CHIPS, [])
    monkeypatch.setenv("PET_STEP_SHOTS", str(tmp_path / "nothing"))
    assert step_shots.offer_shots(CHIPS) == (CHIPS, [])


def test_shipped_pack_has_a_frame_per_step(monkeypatch):
    if not (step_shots.DEFAULT_DIR / "steps.json").exists():
        pytest.skip("no shipped step pack (removed in 70a34a6); offers use the mined chips")
    monkeypatch.delenv("PET_STEP_SHOTS", raising=False)
    steps, frames = step_shots.offer_shots(CHIPS)
    assert len(steps) == len(frames) >= 5
