"""Langfuse tracing. Everything here is a no-op unless LANGFUSE_SECRET_KEY is set.

@observe(name="extract-facts")            nest the calls of a pipeline step under it
with trace_context(session_id, user_id):  group traces into a session
score(name, value, trace_id)              attach feedback or a check result to a trace
"""

import contextlib
import os

from ai import config  # noqa: F401  (loads .env before TRACING is read)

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


def record_generation(*, model: str, input, output=None, input_tokens=0, output_tokens=0):
    """Fill the current Langfuse generation by hand, for calls no Langfuse wrapper covers."""
    if TRACING:
        get_client().update_current_generation(
            input=input,
            output=output,
            model=model,
            usage_details={"input": input_tokens, "output": output_tokens},
        )
