"""Provider and model settings, read once from .env."""

import os

from dotenv import load_dotenv

load_dotenv()

PROVIDER = os.getenv("LLM_PROVIDER", "openai")
# Product runtime defaults: the cheap tier. Sol/Astra are for coding agents (AGENTS.md).
DEFAULT_MODELS = {"openai": "gpt-6.1-terra", "anthropic": "claude-opus-5-5"}
# The Decisions API serves one model only.
DECISIONS_MODEL = "gpt-6-luna"


def model() -> str:
    """The model for ask/ask_json: LLM_MODEL, else the provider's default."""
    name = os.getenv("LLM_MODEL") or DEFAULT_MODELS.get(PROVIDER)
    if not name:
        raise RuntimeError(f"Set LLM_MODEL in .env (no default for provider '{PROVIDER}').")
    return name


def check_provider(provider: str) -> None:
    if provider not in ("openai", "anthropic"):
        raise RuntimeError(f"Unknown LLM_PROVIDER '{provider}' (use openai or anthropic).")
