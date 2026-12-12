"""LLM_CACHE=on stores every answer in .llm-cache/ and serves repeats from disk.

Rehearse the demo once with it on, and the stage demo runs offline with the same answers.
"""

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path

CACHE_DIR = Path(".llm-cache")


def cached(parts: list, call: Callable[[], str]) -> str:
    """Return the cached answer for these inputs, or call and store it (only if LLM_CACHE=on)."""
    if os.getenv("LLM_CACHE") != "on":
        return call()
    key = hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()[:24]
    path = CACHE_DIR / f"{key}.txt"
    if path.exists():
        return path.read_text()
    answer = call()
    CACHE_DIR.mkdir(exist_ok=True)
    path.write_text(answer)
    return answer
