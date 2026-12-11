"""One LLM entry point for the whole team.

    ask(prompt, system=None) -> str
    ask_json(prompt, Schema, system=None) -> Schema   (Schema = a pydantic BaseModel)

Provider via LLM_PROVIDER (openai | anthropic), model via LLM_MODEL, keys from .env.
Every call is traced in Langfuse when LANGFUSE_SECRET_KEY is set; otherwise tracing is off.
Each call is a `generation` with model, tokens and cost. Wrap a pipeline step in
`@observe(name="extract-facts")` (imported from here) to nest its calls under that step.
`trace_context(session_id, user_id)` groups traces into a session; `score()` attaches
feedback or check results to a trace (`current_trace_id()` gives its id).
LLM_CACHE=on stores every answer in .llm-cache/ and serves repeats from disk: rehearse the
demo once with it on, and the stage demo runs offline and returns the same answers.
"""

import contextlib
import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

PROVIDER = os.getenv("LLM_PROVIDER", "openai")
# Product runtime defaults: the cheap tier. Sol/Astra are for coding agents (AGENTS.md).
DEFAULT_MODELS = {"openai": "gpt-6.1-terra", "anthropic": "claude-opus-5-5"}
# Claude models that accept server-side refusal fallbacks ("default" routing).
CLAUDE_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}
CACHE_DIR = Path(".llm-cache")

TRACING = bool(os.getenv("LANGFUSE_SECRET_KEY"))

if TRACING:
    from langfuse import get_client, observe, propagate_attributes
else:

    def observe(**_kwargs):
        return lambda fn: fn


def trace_context(session_id: str | None = None, user_id: str | None = None):
    """Context manager: every trace and call inside carries this session and user."""
    if not TRACING:
        return contextlib.nullcontext()
    return propagate_attributes(session_id=session_id, user_id=user_id)


def current_trace_id() -> str | None:
    """Id of the trace we are inside (send it to the UI, so feedback can score it later)."""
    return get_client().get_current_trace_id() if TRACING else None


def score(name: str, value: bool | str | float, trace_id: str, comment: str | None = None):
    """Attach a score to a trace: bool -> BOOLEAN, str -> CATEGORICAL, number -> NUMERIC."""
    if not TRACING:
        return
    if isinstance(value, bool):
        value, data_type = float(value), "BOOLEAN"
    elif isinstance(value, str):
        data_type = "CATEGORICAL"
    else:
        data_type = "NUMERIC"
    get_client().create_score(
        name=name, value=value, trace_id=trace_id, data_type=data_type, comment=comment
    )


def _model() -> str:
    model = os.getenv("LLM_MODEL") or DEFAULT_MODELS.get(PROVIDER)
    if not model:
        raise RuntimeError(f"Set LLM_MODEL in .env (no default for provider '{PROVIDER}').")
    return model


def _check_provider() -> None:
    if PROVIDER not in ("openai", "anthropic"):
        raise RuntimeError(f"Unknown LLM_PROVIDER '{PROVIDER}' (use openai or anthropic).")


def _cached(parts: list, call: Callable[[], str]) -> str:
    """Return the cached answer for these inputs, or call and store it (only if LLM_CACHE=on)."""
    if os.getenv("LLM_CACHE") != "on":
        return call()
    key = hashlib.sha256(json.dumps([PROVIDER, _model(), *parts]).encode()).hexdigest()[:24]
    path = CACHE_DIR / f"{key}.txt"
    if path.exists():
        return path.read_text()
    answer = call()
    CACHE_DIR.mkdir(exist_ok=True)
    path.write_text(answer)
    return answer


def ask(prompt: str, system: str | None = None) -> str:
    """Send one prompt, return the text answer."""
    _check_provider()
    call = _ask_openai if PROVIDER == "openai" else _ask_anthropic
    return _cached(["text", system, prompt], lambda: call(prompt, system))


def ask_json[T: BaseModel](prompt: str, schema: type[T], system: str | None = None) -> T:
    """Send one prompt, return a validated instance of `schema` (structured output)."""
    _check_provider()
    call = _json_openai if PROVIDER == "openai" else _json_anthropic
    parts = ["json", schema.__name__, schema.model_json_schema(), system, prompt]
    raw = _cached(parts, lambda: call(prompt, schema, system).model_dump_json())
    return schema.model_validate_json(raw)


# --- OpenAI (Responses API) -------------------------------------------------


def _openai():
    if TRACING:  # Langfuse drop-in: records model, tokens, cost, latency and errors
        from langfuse.openai import OpenAI
    else:
        from openai import OpenAI
    return OpenAI()


def _openai_kwargs(system: str | None, name: str) -> dict:
    kwargs = {"model": _model()}
    if system:
        kwargs["instructions"] = system
    if TRACING:
        kwargs["name"] = name  # generation name in Langfuse; the plain client rejects it
    return kwargs


def _ask_openai(prompt: str, system: str | None) -> str:
    return _openai().responses.create(input=prompt, **_openai_kwargs(system, "ask")).output_text


def _json_openai[T: BaseModel](prompt: str, schema: type[T], system: str | None) -> T:
    kwargs = _openai_kwargs(system, "ask_json")
    response = _openai().responses.parse(input=prompt, text_format=schema, **kwargs)
    if response.output_parsed is None:
        raise RuntimeError("OpenAI returned no parsable output (refusal or empty answer).")
    return response.output_parsed


# --- Anthropic (official SDK) -----------------------------------------------


def _claude_kwargs(system: str | None) -> dict:
    model = _model()
    kwargs = {"model": model, "max_tokens": 16000}
    if system:
        kwargs["system"] = system
    if model in CLAUDE_FALLBACK_MODELS:
        # On a policy decline the API re-runs the request on a fallback model in the same call.
        kwargs |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    return kwargs


def _trace_claude(response, prompt: str, system: str | None) -> None:
    """Fill the current Langfuse generation by hand (Langfuse has no Claude wrapper):
    role-labeled input like the OpenAI wrapper records, the model that answered, and tokens."""
    if TRACING:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        usage = {"input": response.usage.input_tokens, "output": response.usage.output_tokens}
        get_client().update_current_generation(
            input=messages, model=response.model, usage_details=usage
        )


def _check_refusal(response) -> None:
    if response.stop_reason == "refusal":
        category = response.stop_details.category if response.stop_details else None
        raise RuntimeError(f"Claude declined the request (category: {category}).")


@observe(name="ask", as_type="generation", capture_input=False)
def _ask_anthropic(prompt: str, system: str | None) -> str:
    import anthropic

    response = anthropic.Anthropic().beta.messages.create(
        messages=[{"role": "user", "content": prompt}], **_claude_kwargs(system)
    )
    _trace_claude(response, prompt, system)
    _check_refusal(response)
    return "".join(block.text for block in response.content if block.type == "text")


@observe(name="ask_json", as_type="generation", capture_input=False)
def _json_anthropic[T: BaseModel](prompt: str, schema: type[T], system: str | None) -> T:
    import anthropic

    response = anthropic.Anthropic().beta.messages.parse(
        messages=[{"role": "user", "content": prompt}],
        output_format=schema,
        **_claude_kwargs(system),
    )
    _trace_claude(response, prompt, system)
    _check_refusal(response)
    return response.parsed_output
