from pathlib import Path

from sensor.schema import Observation, SourceSnapshot

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> tuple[list[Observation], SourceSnapshot]:
    obs = [
        Observation.model_validate_json(x)
        for x in (FIX / f"{name}.jsonl").read_text().splitlines()
        if x
    ]
    snap = SourceSnapshot.model_validate_json((FIX / f"{name}.snapshot.json").read_text())
    return obs, snap


def names(snap: SourceSnapshot) -> list[str]:
    return [r.fields["Name"] for r in snap.records]
