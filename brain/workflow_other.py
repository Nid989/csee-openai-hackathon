# ruff: noqa: E501  (as workflow_watch.py)
"""The "Other" field of the maybe list (T0034/T0035): the person says in their own words what to do.

One model call reads the words, the (at most two) workflows the pet shows right now and every stored workflow,
and decides:
  - existing: the words mean a stored workflow, maybe one on screen ("like the first one, only Nordlicht").
    The pet offers that workflow; `steer` carries the words that change it (empty = do it as stored).
  - new: no stored workflow fits, but the task can be done in one of the demo apps. The model writes a short
    step list and names the app (erp = ACME Finanzen with the invoice PDFs, hr = recruit.demo with the applicant sheet).
    The pet offers it as "New: <name>"; on yes the generic CUA runner (executor/cua_task.py) does it.
  - none: nothing that can run here. The pet says so and offers "Show me once".
Nothing is saved: the slow lane (Marble) learns a repeated new task later.

    route("book the Nordlicht invoice only", shown=[{"key": "invoice_to_erp", ...}], stored=[Item(...)])
      -> {"kind": "existing", "key": "invoice_to_erp", "steer": "only the Nordlicht invoice"}

Without a key, or when the call fails, the plain search decides: its best hit is offered as stored, else none.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from ai.guard import UNTRUSTED_RULE, wrap_untrusted
from ai.llm import ask_json, observe
from brain.search import Item, search

MAX_STEPS = 8
TARGETS = {"erp": "ACME Finanzen, the ERP in Chrome (supplier invoices; the invoice PDFs are in Finder and Preview)",
           "hr": "recruit.demo in Chrome (people, profiles, messages, calendar, applicants) with the applicant sheet in Excel"}


class _Routed(BaseModel):
    kind: Literal["existing", "new", "none"]
    key: str = ""  # existing: a key from the stored list
    steer: str = ""  # existing: what the words change about it, in the person's terms ("" = as stored)
    name: str = ""  # new: a short name for the task (max 6 words)
    target: Literal["erp", "hr", ""] = ""  # new: where it runs
    steps: list[str] = []  # new: short imperative labels, in order
    reason: str = ""  # none: one short line why it cannot run here


def route(text: str, shown: list[dict], stored: list[Item], use_model: bool = True) -> dict:
    """What to offer for the person's words. `shown`: the workflows on screen ({key, name}), best first."""
    text = text.strip()[:300]
    keys = {i.key for i in stored}
    if not text:
        return {"kind": "none", "reason": "Say what to do."}
    if use_model:
        try:
            out = _route_model(text, shown, stored)
            if out.kind == "existing" and out.key in keys:
                return {"kind": "existing", "key": out.key, "steer": out.steer.strip()}
            steps = [s.strip() for s in out.steps if s.strip()][:MAX_STEPS]
            if out.kind == "new" and out.target in TARGETS and steps:
                return {"kind": "new", "name": (out.name.strip() or text)[:60], "target": out.target, "steps": steps}
            if out.kind == "none":
                return {"kind": "none", "reason": out.reason.strip() or "That is not something I can do in these apps."}
        except Exception:  # no key, a timeout, a refusal: the plain search still answers
            pass
    hits = search(text, stored, use_model=False)
    if hits:
        return {"kind": "existing", "key": hits[0]["key"], "steer": ""}
    return {"kind": "none", "reason": "Nothing stored fits."}


@observe(name="other-route")
def _route_model(text: str, shown: list[dict], stored: list[Item]) -> _Routed:
    on_screen = "\n".join(f"{n}. {s['name']} (key {s['key']})" for n, s in enumerate(shown, 1)) or "(none)"
    listing = "\n".join(f"- key: {i.key} | name: {i.name} | about: {i.about[:200]}" for i in stored)
    apps = "\n".join(f"- {k}: {v}" for k, v in TARGETS.items())
    prompt = (
        "A desktop assistant watches a person work and offers to finish known workflows. The person typed what they "
        "want instead. Decide one of:\n"
        "- existing: the words mean one stored workflow (it may be one of the options on screen, e.g. 'the first one'). "
        "Give its key. If the words change it (only some items, a different order, a different text), put that change in "
        "`steer` in plain words; else leave `steer` empty.\n"
        f"- new: no stored workflow fits, but it can be done in one of these apps:\n{apps}\nGive a short `name`, the "
        f"`target` app and at most {MAX_STEPS} steps (short imperative labels, max 8 words each). Only steps the words ask "
        "for: never add a step that sends, books, deletes or pays something the person did not ask for.\n"
        "- none: it cannot be done in these apps, or it is unclear. One short `reason`.\n\n"
        f"Options on screen now:\n{on_screen}\n\nStored workflows:\n{listing}\n\n"
        f"The person's words:\n{wrap_untrusted(text)}"
    )
    return ask_json(prompt, _Routed, system=UNTRUSTED_RULE)
