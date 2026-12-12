"""T0031: step screenshots for the notch offer, cut from the cua-driver recording of this workflow.

    uv run python "use cases/crm/workflow/extract_step_shots.py"

Reads video/cua-driver-run/recording.mp4 (1512 x 982, CRM on the left half, the source page on the
right half) and writes steps/NN.jpg plus steps/steps.json ([{label, app, file, t_s}]). The brain
(brain/step_shots.py) sends them as `steps` + `frames` on pet:suggest. Needs ffmpeg.
The times are where the cursor rests while the text is marked (from cursor.jsonl).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

HERE = Path(__file__).parent
VIDEO = HERE / "video" / "cua-driver-run" / "recording.mp4"
OUT = HERE / "steps"

# (seconds, half of the screen, label): "src" = source page (right half), "crm" = CRM (left half)
STEPS = [
    (14.5, "src", "Copy company name"),
    (21.0, "src", "Copy the city"),
    (27.0, "src", "Copy the industry"),
    (37.5, "src", "Copy the domain"),
    (47.0, "src", "Copy the headcount"),
    (57.0, "src", "Copy the phone"),
    (66.0, "crm", "Save the company"),
    (72.5, "src", "Copy contact name"),
    (81.0, "src", "Copy the e-mail"),
    (91.5, "src", "Copy the job title"),
    (136.0, "crm", "Save the contacts"),
]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    meta = []
    for i, (t, half, label) in enumerate(STEPS, 1):
        x = 756 if half == "src" else 0
        name = f"{i:02d}.jpg"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(VIDEO), "-frames:v", "1",
             "-vf", f"crop=756:426:{x}:56,scale=420:-1", "-q:v", "6", str(OUT / name)],
            check=True,
        )
        meta.append({"label": label, "app": "browser", "file": name, "t_s": t})
    (OUT / "steps.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(f"{len(meta)} step shots in {OUT}")


if __name__ == "__main__":
    main()
