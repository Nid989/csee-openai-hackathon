import os

import pytest

# Executor tests never call a real model; tests that exercise decide() inject a stub.
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["BRAIN_LLM"] = "off"


@pytest.fixture(autouse=True)
def _no_model_keys(monkeypatch):
    """A test that lifts BRAIN_LLM=off must still not reach a real model through a key in .env."""
    import ai.llm  # noqa: F401  (loads .env first, so it cannot put the keys back)

    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
