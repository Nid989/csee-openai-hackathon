from executor.vision_lane import _flatten


def test_flatten_skips_plain_text_nodes():
    """Real aria_snapshot_json mixes strings ("Madrid") between elements; they must not hide
    the buttons (this emptied the vision lane's element list on every page)."""
    box = {"x": 10, "y": 20, "width": 40, "height": 10}
    button = {"role": "button", "name": "Start a chat", "box": box}
    snap = [{"role": "main", "box": {"x": 0, "y": 0, "width": 9, "height": 9},
             "children": ["SM", button, "Madrid"]}]
    got = [(e["role"], e["name"], e["x"], e["y"]) for e in _flatten(snap)]
    assert got == [("button", "Start a chat", 30, 25)]
