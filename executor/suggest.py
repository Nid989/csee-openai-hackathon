# ruff: noqa: E501
"""Profile suggestion for a parked DECIDE (Decisions API): which search result is the sheet's lead?

The executor never picks by itself: with several candidates left and no single rule match, the row is
parked and the pet asks. This only fills `Question.suggested_option_id` so the pet can pre-select one;
the human still confirms. Falls back to "no suggestion" (the old behaviour) when decide() is off, fails,
refuses, answers "none" or has confidence < 0.6.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from typing import Any

from ai.guard import UNTRUSTED_RULE, wrap_untrusted
from executor.rules import header_value
from sensor.schema import SourceRecord

MIN_CONFIDENCE = 0.6
NONE = "none"
LEAD_HEADERS = ("Name", "Company", "Role")  # never the free-text columns (notes are untrusted prose)
UNSET: Any = object()


def default_decide() -> Callable | None:
    """ai.llm.decide when the Decisions API can be called, else None (BRAIN_LLM=off, no key)."""
    if os.getenv("BRAIN_LLM", "").lower() in ("off", "0", "false", "no") or not os.getenv("OPENAI_API_KEY"):
        return None
    try:
        from ai import llm
    except Exception:
        return None
    return llm.decide


async def suggest_profile(decide: Callable | None, rec: SourceRecord, options: list[dict]) -> str | None:
    """The option id the model is confident about, or None. Never raises."""
    if decide is None or len(options) < 2:
        return None
    try:
        from ai.llm import Choice

        ids = [str(o["id"]) for o in options]
        lead = {h: header_value(rec, h) for h in LEAD_HEADERS if header_value(rec, h)}
        results = [{"id": o["id"], "title": o.get("title", ""), "detail": o.get("detail", "")}
                   for o in options]
        text = (f"{UNTRUSTED_RULE}\n\nSeveral search results could be the person from the sheet row below. "
                "Which result is that person? Compare name, company and role. Answer none if you are not sure "
                "or no result fits.\n" + wrap_untrusted({"sheet_lead": lead, "results": results}))
        q = Choice("profile", "Which search result is the sheet's lead?", [*ids, NONE])
        answer = (await asyncio.to_thread(decide, text, [q], []))["profile"]
        if answer.refused or (answer.confidence or 0) < MIN_CONFIDENCE:
            return None
        return str(answer.choice) if str(answer.choice) in ids else None
    except Exception:
        return None
