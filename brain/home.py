"""T0021: what the notch panel's home shows. Stats (time saved across runs), the app allowlist
the user edits, the saved routines, and a debug recorder that writes replayable sessions.

    <skills root>/stats.json      {runs, rowsDone, secondsSaved, since}
    <skills root>/allowlist.json  {apps: {chrome, excel, notes, preview}, origins, workbooks}
    recordings/<stamp>.jsonl      one Observation per line (PET_REPLAY plays it back)

Env only seeds the allowlist defaults; once the user edits it, allowlist.json wins.
"""

import json
import time
from pathlib import Path

from brain.skills import SkillStore, _nodes
from sensor.notes import NOTES_BUNDLE_ID, is_notes_source
from sensor.observer import BROWSER_BUNDLE_IDS, EXCEL_BUNDLE_IDS, normalize_origin
from sensor.pdf import PREFIX as PDF_PREFIX  # T0024
from sensor.pdf import PREVIEW_BUNDLE_ID, is_pdf_source
from sensor.schema import Observation, Scope, SourceSnapshot

PET_SECONDS_PER_ROW = 6  # measured: the live e2e run does 8 leads in ~45 s
DEFAULT_BY_HAND_S = 60.0  # a routine without a measured pace: a minute per row by hand
MAX_ITEMS = 10
APPS = ("chrome", "excel", "notes", "preview")  # T0024: preview = PDF invoices (Preview)


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def now_ms() -> int:
    return int(time.time() * 1000)


class Stats:
    """Totals across every run, kept between launches."""

    def __init__(self, root: Path) -> None:
        self.path = Path(root) / "stats.json"

    def get(self) -> dict:
        d = _read(self.path)
        return {
            "runs": int(d.get("runs", 0)),
            "rowsDone": int(d.get("rowsDone", 0)),
            "secondsSaved": float(d.get("secondsSaved", 0.0)),
            "since": int(d.get("since", 0)),
        }

    def record_run(self, verified: int, by_hand_s: float | None) -> dict:
        d = self.get()
        per_row = by_hand_s if by_hand_s and by_hand_s > 0 else DEFAULT_BY_HAND_S
        d["runs"] += 1
        d["rowsDone"] += max(0, verified)
        d["secondsSaved"] = round(
            d["secondsSaved"] + max(0, verified) * max(0.0, per_row - PET_SECONDS_PER_ROW), 1
        )
        d["since"] = d["since"] or now_ms()
        _write(self.path, d)
        return d


class Allowlist:
    """Which apps, websites and workbooks the pet may watch. Notes folders live in `workbooks`
    with the `notes:` prefix, the way PET_WORKBOOKS has them."""

    def __init__(self, root: Path, default_scope: Scope, default_workbooks: list[str]) -> None:
        self.path = Path(root) / "allowlist.json"
        self.preferred = default_scope.workbook  # PET_WORKBOOK: watched first while allowed
        extra = [default_scope.workbook] if default_scope.workbook else []
        wbs = list(dict.fromkeys([*default_workbooks, *extra]))
        self.defaults = {
            "apps": {a: True for a in APPS},
            "origins": list(default_scope.origins),
            "workbooks": wbs,
        }

    def get(self) -> dict:
        d = _read(self.path)
        if not d:
            return json.loads(json.dumps(self.defaults))
        return {
            "apps": {a: bool((d.get("apps") or {}).get(a, True)) for a in APPS},
            "origins": [str(o) for o in d.get("origins") or []],
            "workbooks": [str(w) for w in d.get("workbooks") or []],
        }

    def set(self, raw: dict) -> dict:
        """Validate and save. Raises ValueError on a bad entry, so nothing half-valid is stored."""
        clean = validate(raw)
        _write(self.path, clean)
        return clean

    def workbooks(self) -> list[str]:
        """Allowed sources whose app is switched on."""
        d = self.get()
        return [
            w for w in d["workbooks"]
            if (d["apps"]["notes"] if is_notes_source(w)
                else d["apps"]["preview"] if is_pdf_source(w)  # T0024
                else d["apps"]["excel"])
        ]

    def scope(self, sheet: str | None = None) -> Scope:
        d = self.get()
        wbs = self.workbooks()
        workbook = self.preferred if self.preferred in wbs else (wbs[0] if wbs else None)
        return Scope(
            workbook=workbook,
            sheet=sheet,
            origins=d["origins"] if d["apps"]["chrome"] else [],
        )

    def bundle_ids(self) -> set[str]:
        """Apps whose being in front keeps learning on (anything else pauses it)."""
        d = self.get()
        out: set[str] = set()
        if d["apps"]["chrome"]:
            out |= BROWSER_BUNDLE_IDS
        if d["apps"]["excel"]:
            out |= EXCEL_BUNDLE_IDS
        if d["apps"]["notes"]:
            out.add(NOTES_BUNDLE_ID)
        if d["apps"]["preview"]:  # T0024
            out.add(PREVIEW_BUNDLE_ID)
        return out


def validate(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("allowlist must be an object")
    apps_in = raw.get("apps") or {}
    if not isinstance(apps_in, dict):
        raise ValueError("apps must be an object")
    apps = {a: bool(apps_in.get(a, True)) for a in APPS}

    origins: list[str] = []
    for o in raw.get("origins") or []:
        norm = normalize_origin(str(o))
        if not norm.startswith(("http://", "https://")):
            raise ValueError(f"not a website: {o!r}")
        origins.append(norm)
    workbooks = [str(w).strip() for w in raw.get("workbooks") or [] if str(w).strip()]
    for w in workbooks:
        if is_pdf_source(w):  # T0024: a PDF folder path, e.g. "pdf:demo/invoices"
            if w == PDF_PREFIX or len(w) > 240 or ".." in w.removeprefix(PDF_PREFIX).split("/"):
                raise ValueError(f"not an invoice folder: {w!r}")
            continue
        if len(w) > 120 or w == "notes:" or "/" in w.removeprefix("notes:"):
            raise ValueError(f"not a workbook or notes folder: {w!r}")
    origins, workbooks = list(dict.fromkeys(origins)), list(dict.fromkeys(workbooks))
    if len(origins) > MAX_ITEMS or len(workbooks) > MAX_ITEMS:
        raise ValueError(f"at most {MAX_ITEMS} websites and {MAX_ITEMS} workbooks")
    return {"apps": apps, "origins": origins, "workbooks": workbooks}


def routines(store: SkillStore) -> list[dict]:
    """The saved skills, newest first, as the notch panel lists them."""
    out = []
    for sop in store.load_all():
        path = store.root / sop.id / "sop.json"
        try:
            saved_at = int(path.stat().st_mtime * 1000)
        except OSError:
            saved_at = 0
        out.append({
            "id": sop.id,
            "name": sop.name,
            "whenToUse": sop.when_to_use,
            "version": sop.version,
            "steps": sum(1 for _ in _nodes(sop)),
            "apps": list(dict.fromkeys(sop.trigger_apps)),
            "savedAt": saved_at,
            # T0025/T0027: the Routines tab groups by workflowKey under workflowName
            **({"workflowKey": sop.workflow_key} if sop.workflow_key else {}),
            **({"workflowName": sop.workflow_name} if sop.workflow_name else {}),
        })
    return sorted(out, key=lambda r: r["savedAt"], reverse=True)


class Recorder:
    """Debug: every ingested observation to recordings/<stamp>.jsonl, in the format PET_REPLAY
    reads, plus the source snapshot next to it."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.path: Path | None = None  # open recording
        self.last: Path | None = None  # last finished one
        self.since = 0
        self.count = 0

    @property
    def on(self) -> bool:
        return self.path is not None

    def start(self) -> Path:
        if self.path:
            return self.path
        self.root.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path, n = self.root / f"{stamp}.jsonl", 1
        while path.exists():
            n += 1
            path = self.root / f"{stamp}-{n}.jsonl"
        path.touch()
        self.path, self.since, self.count = path, now_ms(), 0
        return path

    def add(self, obs: Observation) -> None:
        if not self.path:
            return
        with self.path.open("a") as f:
            f.write(obs.model_dump_json(by_alias=True) + "\n")
        self.count += 1

    def snapshot(self, snap: SourceSnapshot | None) -> None:
        if self.path and snap:
            self.path.with_suffix(".snapshot.json").write_text(snap.model_dump_json(by_alias=True))

    def stop(self) -> Path | None:
        path, self.path = self.path, None
        if path:
            self.last = path
        return path

    def state(self) -> dict:
        shown = self.path or self.last
        out: dict = {"on": self.on, "count": self.count}
        if self.on:
            out["since"] = self.since
        if shown:
            out["path"] = _display(shown)
        return out


def _display(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)
