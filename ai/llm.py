"""One LLM entry point for the whole team. Import from here, never from the modules behind it.

    ask(prompt, system=None) -> str
    ask_json(prompt, Schema, system=None) -> Schema     (Schema = a pydantic BaseModel)
    decide(text, [Choice | Predicate | Score], images=[]) -> {name: Answer}

ask / ask_json: provider via LLM_PROVIDER (openai | anthropic), model via LLM_MODEL.
decide: OpenAI Decisions API on gpt-6-luna, needs OPENAI_API_KEY whatever the provider.
Keys come from .env.

Tracing (no-op unless LANGFUSE_SECRET_KEY is set): every call is a Langfuse generation.
`@observe(name=...)` nests a step's calls, `trace_context(session_id, user_id)` groups them into
a session, `score()` attaches feedback, `current_trace_id()` gives the trace to score later.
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
from ai.tracing import TRACING, current_trace_id, mask, observe, score, trace_context

__all__ = [
    "PROVIDER",
    "TRACING",
    "Answer",
    "Choice",
    "Predicate",
    "Question",
    "Score",
    "ask",
    "ask_json",
    "current_trace_id",
    "decide",
    "mask",
    "observe",
    "score",
    "trace_context",
]


def _provider():
    config.check_provider(PROVIDER)
    return openai if PROVIDER == "openai" else anthropic


def ask(prompt: str, system: str | None = None) -> str:
    """Send one prompt, return the text answer."""
    provider = _provider()
    parts = [PROVIDER, config.model(), "text", system, prompt]
    return cache.cached(parts, lambda: provider.ask(prompt, system))


def ask_json[T: BaseModel](prompt: str, schema: type[T], system: str | None = None) -> T:
    """Send one prompt, return a validated instance of `schema` (structured output).

    OpenAI strict mode needs every field typed: no bare `dict` or `list[dict]` in the schema.
    """
    provider = _provider()
    parts = [
        PROVIDER,
        config.model(),
        "json",
        schema.__name__,
        schema.model_json_schema(),
        system,
        prompt,
    ]
    raw = cache.cached(parts, lambda: provider.ask_json(prompt, schema, system).model_dump_json())
    return schema.model_validate_json(raw)


def decide(
    text: str, questions: list[Question], images: list[bytes] | None = None
) -> dict[str, Answer]:
    """Answer bounded questions about `text` (and optional PNG screenshots) in one fast call.

    Use it to pick, judge or rate, never to write text. Answers are keyed by question name.
    """
    images = images or []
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
