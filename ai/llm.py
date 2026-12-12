"""One LLM entry point for the whole team. Import from here, never from the modules behind it.

    ask(prompt, system=None) -> str
    ask_json(prompt, Schema, system=None, images=None) -> Schema   (Schema = a pydantic BaseModel,
                                                     images = PNG bytes, e.g. Learning Mode frames)
    decide(text, [Choice | Predicate | Score], images=[]) -> {name: Answer}

ask / ask_json: provider via LLM_PROVIDER (openai | anthropic), model via LLM_MODEL.
decide: OpenAI Decisions API on gpt-6-luna, needs OPENAI_API_KEY whatever the provider.
Keys come from .env.

Tracing (no-op unless LANGFUSE_SECRET_KEY is set): every call is a Langfuse generation.
`@observe(name=...)` nests a step's calls, `trace_context(session_id, user_id)` groups them into
a session, `score()` attaches feedback, `current_trace_id()` gives the trace to score later
(or `new_trace_id()` + `with_trace_id()` to know it before the step runs). Every prompt is checked
for keys, emails and card numbers: score `secret_in_prompt` (kinds only, never the values).
LLM_CACHE=on replays answers from .llm-cache/ (rehearse once, then the demo runs offline).

Layout: config.py (provider, models), tracing.py, cache.py, providers/{openai,anthropic}.py,
decisions.py.
"""

import hashlib
import json

from pydantic import BaseModel

from ai import cache, config, decisions
from ai.config import PROVIDER
from ai.decisions import Answer, Choice, Predicate, Question, Score
from ai.providers import anthropic, openai
from ai.tracing import (
    TRACING,
    add_span,
    check_prompt,
    current_observation_id,
    current_trace_id,
    mask,
    new_trace_id,
    observe,
    score,
    trace_context,
    with_trace_id,
)

__all__ = [
    "PROVIDER",
    "TRACING",
    "Answer",
    "Choice",
    "Predicate",
    "Question",
    "Score",
    "add_span",
    "ask",
    "ask_json",
    "check_prompt",
    "current_observation_id",
    "current_trace_id",
    "decide",
    "mask",
    "new_trace_id",
    "observe",
    "score",
    "trace_context",
    "with_trace_id",
]


def _provider():
    config.check_provider(PROVIDER)
    return openai if PROVIDER == "openai" else anthropic


def ask(prompt: str, system: str | None = None) -> str:
    """Send one prompt, return the text answer."""
    provider = _provider()
    check_prompt(system, prompt)
    parts = [PROVIDER, config.model(), "text", system, prompt]
    return cache.cached(parts, lambda: provider.ask(prompt, system))


def ask_json[T: BaseModel](
    prompt: str, schema: type[T], system: str | None = None, images: list[bytes] | None = None
) -> T:
    """Send one prompt (and optional PNG images), return a validated instance of `schema`.

    OpenAI strict mode needs every field typed: no bare `dict` or `list[dict]` in the schema.
    """
    provider = _provider()
    check_prompt(system, prompt)
    parts = [
        PROVIDER,
        config.model(),
        "json",
        schema.__name__,
        schema.model_json_schema(),
        system,
        prompt,
    ]
    if images:  # only then: cache keys of text-only calls stay as they were (demo cache)
        parts.append([hashlib.sha256(i).hexdigest() for i in images])

    def call() -> str:
        if images:
            return provider.ask_json(prompt, schema, system, images=images).model_dump_json()
        return provider.ask_json(prompt, schema, system).model_dump_json()

    raw = cache.cached(parts, call)
    return schema.model_validate_json(raw)


def decide(
    text: str, questions: list[Question], images: list[bytes] | None = None
) -> dict[str, Answer]:
    """Answer bounded questions about `text` (and optional PNG screenshots) in one fast call.

    Use it to pick, judge or rate, never to write text. Answers are keyed by question name.
    """
    images = images or []
    check_prompt(text)
    payloads = [q.payload() for q in questions]
    parts = [
        config.DECISIONS_MODEL,
        "decide",
        text,
        payloads,
        [hashlib.sha256(i).hexdigest() for i in images],
    ]
    raw = cache.cached(parts, lambda: json.dumps(decisions.call(text, questions, images)))
    return decisions.parse(raw, questions)
