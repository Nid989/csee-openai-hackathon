"""Shared LLM helper for review/ so all Luna calls go through ai/llm.py."""

from __future__ import annotations

import contextlib
import os
import threading
from collections.abc import Iterator

import ai.llm as llm
from brain.writer import llm_enabled

LUNA_MODEL = "gpt-6-luna"
_MODEL_LOCK = threading.Lock()


@contextlib.contextmanager
def luna_model() -> Iterator[None]:
    """Temporarily select gpt-6-luna for ai.llm calls when using the OpenAI provider."""
    if llm.PROVIDER != "openai":
        yield
        return
    with _MODEL_LOCK:
        prev = os.environ.get("LLM_MODEL")
        os.environ["LLM_MODEL"] = LUNA_MODEL
        try:
            yield
        finally:
            if prev is None:
                os.environ.pop("LLM_MODEL", None)
            else:
                os.environ["LLM_MODEL"] = prev


def ask_json_luna(prompt: str, schema, system: str | None = None):
    """Call ai.llm.ask_json with model gpt-6-luna."""
    with luna_model():
        return llm.ask_json(prompt, schema, system=system)


__all__ = ["LUNA_MODEL", "ask_json_luna", "llm_enabled"]
