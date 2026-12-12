"""Claude through the official SDK. Langfuse has no Claude wrapper, so calls are traced by hand."""

import base64

from pydantic import BaseModel

from ai import config, tracing

# Claude models that accept server-side refusal fallbacks ("default" routing).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}


def request_kwargs(system: str | None) -> dict:
    model = config.model()
    kwargs = {"model": model, "max_tokens": 16000}
    if system:
        kwargs["system"] = system
    if model in FALLBACK_MODELS:
        # On a policy decline the API re-runs the request on a fallback model in the same call.
        kwargs |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    return kwargs


def trace(response, prompt: str, system: str | None) -> None:
    """Role-labeled input like the OpenAI wrapper records, the model that answered, tokens."""
    messages = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": prompt})
    tracing.record_generation(
        model=response.model,
        input=messages,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        metadata={"provider": "anthropic"},
    )


def check_refusal(response) -> None:
    if response.stop_reason == "refusal":
        category = response.stop_details.category if response.stop_details else None
        raise RuntimeError(f"Claude declined the request (category: {category}).")


@tracing.observe(name="ask", as_type="generation", capture_input=False)
def ask(prompt: str, system: str | None) -> str:
    import anthropic

    response = anthropic.Anthropic().beta.messages.create(
        messages=[{"role": "user", "content": prompt}], **request_kwargs(system)
    )
    trace(response, prompt, system)
    check_refusal(response)
    return "".join(block.text for block in response.content if block.type == "text")


@tracing.observe(name="ask_json", as_type="generation", capture_input=False)
def ask_json[T: BaseModel](
    prompt: str, schema: type[T], system: str | None, images: list[bytes] | None = None
) -> T:
    import anthropic

    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}}
        for b64 in (base64.b64encode(i).decode() for i in images or [])
    ] + [{"type": "text", "text": prompt}]
    response = anthropic.Anthropic().beta.messages.parse(
        messages=[{"role": "user", "content": content if images else prompt}],
        output_format=schema,
        **request_kwargs(system),
    )
    trace(response, prompt, system)
    check_refusal(response)
    return response.parsed_output
