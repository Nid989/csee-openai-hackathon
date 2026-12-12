"""Step screenshots for the notch offer, cut from a cua-driver recording of the `real` scenario.

    python3 extract_run_steps.py <recording.mp4> <recording_start_epoch_ms> [outdir=steps-marble]

scenario_real.js prints `STEP|<epoch ms>|<half>|<label>` at every step of the first example (Marble Cognition: google it,
open the website, copy the domain, fill + save the company, find the person on LinkedIn, fill + save the contact). The
run script stores each phase's console in /tmp/cua-replay-<phase>.json. Each marker becomes a frame (src = right half of the
screen, crm = left half) plus an entry in steps.json: {label, app, file, t_s}. The notch offer shows exactly these steps
(`node app/scripts/fake-brain.mjs --flow crm --steps <outdir>` or PET_STEP_SHOTS=<outdir> for the real brain). Needs ffmpeg.
"""
import json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent
video, t0 = Path(sys.argv[1]), int(sys.argv[2])
out = HERE / (sys.argv[3] if len(sys.argv) > 3 else "steps-marble")
out.mkdir(exist_ok=True)

marks = []
for phase in ("marble-company", "marble-felix"):          # the first example only
    f = Path(f"/tmp/cua-replay-{phase}.json")
    if f.is_file():
        for line in json.loads(f.read_text()).get("console") or []:
            if line.startswith("STEP|"):
                _, ms, half, label = line.split("|", 3)
                marks.append((int(ms), half, label))
seen, steps = set(), []
for ms, half, label in sorted(marks):
    if label not in seen:                                    # second person repeats the same steps
        seen.add(label); steps.append((ms, half, label))

probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", str(video)]))["streams"][0]
W, H = probe["width"], probe["height"]
meta = []
for i, (ms, half, label) in enumerate(steps, 1):
    t = max(0.0, (ms - t0) / 1000 - 0.2)
    x = W // 2 if half == "src" else 0
    name = f"{i:02d}.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                    "-vf", f"crop={W // 2}:{int(H * 0.8)}:{x}:{int(H * 0.05)},scale=420:-1", "-q:v", "6", str(out / name)], check=True)
    meta.append({"label": label, "app": "browser", "file": name, "t_s": round(t, 1)})
(out / "steps.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
print(f"{len(meta)} steps -> {out}")
