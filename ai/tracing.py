"""Langfuse tracing. Everything here is a no-op unless LANGFUSE_SECRET_KEY is set.

@observe(name="extract-facts")            nest the calls of a pipeline step under it
with trace_context(session_id, user_id, tags, metadata): group traces into a session, label them
score(name, value, trace_id)              attach feedback or a check result to a trace
mask(data=...)                            redacts keys, tokens, card numbers, e-mails (T0014 C7)
new_trace_id() / with_trace_id(id)        know a trace's id before it starts (score it later)
add_span(name, trace_id, parent_id, ...)  add a late child span to a finished trace
check_prompt(*texts)                      score secret_in_prompt on the current trace
"""

import contextlib
import os
import re

from ai import config  # noqa: F401  (loads .env before TRACING is read)

TRACING = bool(os.getenv("LANGFUSE_SECRET_KEY"))

_SECRETS = [  # (pattern, replacement): Langfuse is cloud storage outside our machine
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{12,}"), "[REDACTED]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"(?<![\w])(?:\d[ -]?){12,18}\d(?![\w])"), "[REDACTED_CARD]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
]


def _mask_text(text: str) -> str:
    for pattern, repl in _SECRETS:
        text = pattern.sub(repl, text)
    return text


def mask(*, data, **_kwargs):
    """Langfuse mask function: runs on every input, output and metadata before export."""
    if isinstance(data, str):
        return _mask_text(data)
    if isinstance(data, dict):
        # Responses API reasoning items carry an opaque encrypted blob: unreadable noise
        return {
            k: "[encrypted reasoning omitted]" if k == "encrypted_content" else mask(data=v)
            for k, v in data.items()
        }
    if isinstance(data, list | tuple):
        return [mask(data=v) for v in data]
    return data


if TRACING:
    from langfuse import Langfuse, get_client, observe, propagate_attributes

    Langfuse(mask=mask)  # registers the client that get_client() returns, with masking on
else:

    def observe(**_kwargs):
        return lambda fn: fn


def trace_context(
    session_id: str | None = None,
    user_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, str] | None = None,
):
    """Context manager: every trace and call inside carries this session, user, tags and metadata.

    tags: a few independent labels known upfront (immutable once set). metadata: named attributes
    such as {"prompt_version": "v2"}; values must be strings. Both are filterable in Langfuse.
    """
    if not TRACING:
        return contextlib.nullcontext()
    return propagate_attributes(
        session_id=session_id, user_id=user_id, tags=tags or None, metadata=metadata or None
    )


def _in_span() -> bool:
    """True inside a span. Asking Langfuse for ids outside one logs an error, so check first."""
    from opentelemetry import trace

    return trace.get_current_span().get_span_context().is_valid


def current_trace_id() -> str | None:
    """Id of the trace we are inside (send it to the UI, so feedback can score it later)."""
    return get_client().get_current_trace_id() if TRACING and _in_span() else None


def current_observation_id() -> str | None:
    """Id of the span we are inside (parent for `add_span`)."""
    return get_client().get_current_observation_id() if TRACING and _in_span() else None


def new_trace_id(seed: str | None = None) -> str | None:
    """A fresh trace id (None when tracing is off). Hand it to `with_trace_id`."""
    return get_client().create_trace_id(seed=seed) if TRACING else None


def with_trace_id(trace_id: str | None) -> dict:
    """Keyword for an @observe'd root function so it runs under `trace_id` (empty when off)."""
    return {"langfuse_trace_id": trace_id} if trace_id else {}


def add_span(
    name: str, trace_id: str | None, parent_id: str | None = None, as_type: str = "span", **fields
) -> None:
    """Attach a finished observation (input=, output=, metadata=, level=) to a trace that may have
    ended. as_type: span (default), tool, event, retriever, guardrail, ..."""
    if not (TRACING and trace_id):
        return
    context = {"trace_id": trace_id} | ({"parent_span_id": parent_id} if parent_id else {})
    client = get_client()
    if as_type == "event":
        client.create_event(name=name, trace_context=context, **fields)
        return
    client.start_observation(name=name, trace_context=context, as_type=as_type, **fields).end()


def score(
    name: str,
    value: bool | str | float,
    trace_id: str,
    comment: str | None = None,
    score_id: str | None = None,
):
    """Attach a score to a trace: bool -> BOOLEAN, str -> CATEGORICAL, number -> NUMERIC.

    The same `score_id` again overwrites the earlier score (use it for a value that can change).
    """
    if not TRACING:
        return
    if isinstance(value, bool):
        value, data_type = float(value), "BOOLEAN"
    elif isinstance(value, str):
        data_type = "CATEGORICAL"
    else:
        data_type = "NUMERIC"
    get_client().create_score(
        name=name,
        value=value,
        trace_id=trace_id,
        data_type=data_type,
        comment=comment,
        score_id=score_id,
    )


# ---- secret_in_prompt: code check on the prompt text, before the call ----------------------------

SECRET_PATTERNS = {
    "api_key": re.compile(
        r"\b(?:sk|pk|rk)-(?:lf-|proj-|ant-)?[A-Za-z0-9_-]{16,}"
        r"|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}|\bxox[baprs]-[A-Za-z0-9-]{10,}"
        r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
        r"|\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"
        r"|\b(?:api[_-]?key|secret|token|passw(?:or)?d)\b\s*[:=]\s*\S{8,}",
        re.IGNORECASE,
    ),
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "card_number": re.compile(r"\b(?:\d[ -]?){12,18}\d\b"),
}
_found: dict[str, set[str]] = {}  # trace id -> kinds already scored (bounded, see check_prompt)


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = sum(sum(divmod(d * 2, 10)) if i % 2 else d for i, d in enumerate(reversed(digits)))
    return total % 10 == 0


def find_secrets(*texts: str | None) -> list[str]:
    """Kinds of secret or personal data in the texts: api_key, email, card_number (never values)."""
    text = "\n".join(t for t in texts if t)
    kinds = [k for k in ("api_key", "email") if SECRET_PATTERNS[k].search(text)]
    if any(_luhn(m.group()) for m in SECRET_PATTERNS["card_number"].finditer(text)):
        kinds.append("card_number")
    return kinds


def check_prompt(*texts: str | None) -> list[str]:
    """Score `secret_in_prompt` (boolean) on the current trace; the comment names the kinds only.

    Call it with the prompt text before the LLM call. One score per trace, updated when a later
    call in the same trace adds a new kind. Returns the kinds found. Never raises.
    """
    kinds = find_secrets(*texts)
    if not TRACING:
        return kinds
    try:
        trace_id = current_trace_id()
        if not trace_id:
            return kinds
        known = _found.get(trace_id)
        if known is not None and set(kinds) <= known:
            return kinds
        known = _found[trace_id] = (known or set()) | set(kinds)
        if len(_found) > 500:
            _found.pop(next(iter(_found)))
        score(
            "secret_in_prompt",
            bool(known),
            trace_id,
            comment=", ".join(sorted(known)) or None,
            score_id=f"{trace_id}-secret_in_prompt",
        )
    except Exception:
        pass
    return kinds


def record_generation(
    *, model: str, input, output=None, input_tokens=0, output_tokens=0, metadata=None
):
    """Fill the current Langfuse generation by hand, for calls no Langfuse wrapper covers."""
    if TRACING:
        get_client().update_current_generation(
            input=input,
            output=output,
            model=model,
            usage_details={"input": input_tokens, "output": output_tokens},
            metadata=metadata,
        )
