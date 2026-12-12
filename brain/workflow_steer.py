# ruff: noqa: E501  (as workflow_watch.py)
"""The person steers an offer in their own words before the agent runs (T0034 follow-up).

The offer card has a text field: "only the first two", "skip Jonas", "write the messages in German".
The model gets the offered workflow (name and steps) and every instruction so far, and returns the
adjusted steps. The pet shows them on the card; on accept the agent gets the instructions and the
adjusted steps on top of its SOP (env PET_STEER, see `agent_note`). The SOP and the agent's safety
rules stay in force: an instruction can narrow or reword the work, it cannot lift a rule.

    steer("LinkedIn outreach", ["Open the applicant sheet", ...], ["only the first two"])
      -> {"steps": ["Open the applicant sheet", ..., "Stop after two people"], "note": "Only the first two people"}

Without a key, or when the call fails, the steps stay as they were and the note is the typed text.
"""

from __future__ import annotations

from pydantic import BaseModel

from ai.llm import ask_json, observe

MAX_STEPS = 12


class _Steered(BaseModel):
    steps: list[str]  # the adjusted steps, short imperative labels, in order
    note: str  # one short line for the card: what changed


def steer(name: str, steps: list[str], instructions: list[str]) -> dict:
    """The offer's steps adjusted to the person's instructions (newest last)."""
    try:
        out = _steer_model(name, steps, instructions)
        new = [s.strip() for s in out.steps if s.strip()][:MAX_STEPS]
        if new:
            return {"steps": new, "note": out.note.strip() or instructions[-1]}
    except Exception:  # no key, a timeout, a refusal: keep the steps, the agent still gets the words
        pass
    return {"steps": steps, "note": instructions[-1]}


@observe(name="offer-steer")
def _steer_model(name: str, steps: list[str], instructions: list[str]) -> _Steered:
    listing = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    said = "\n".join(f"- {t[:300]}" for t in instructions)
    prompt = (
        f"An assistant offered to do the workflow '{name}' for a person, with these steps:\n{listing}\n\n"
        f"Before it starts, the person adjusts the work:\n{said}\n\n"
        "Return the steps as they should run now: keep the steps that still apply, change or add steps the "
        "adjustment asks for, drop the ones it rules out. Short imperative labels (max 8 words), in order, "
        f"at most {MAX_STEPS}. Never add a step that sends, books, deletes or pays something the original steps "
        "did not. `note` says in one short line (max 10 words) what changed."
    )
    return ask_json(prompt, _Steered)


def agent_note(instructions: list[str], steps: list[str]) -> str:
    """What the agent gets on top of its SOP (env PET_STEER)."""
    said = "\n".join(f"- {t}" for t in instructions)
    plan = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    return f"The person said, before this run:\n{said}\nThe steps as adjusted:\n{plan}"
