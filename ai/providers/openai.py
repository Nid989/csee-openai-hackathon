"""OpenAI through the Responses API. Langfuse's drop-in client records tokens and cost."""

from pydantic import BaseModel

from ai import config, decisions, tracing


def client():
    if tracing.TRACING:
        from langfuse.openai import OpenAI
    else:
        from openai import OpenAI
    # 15 s, one retry: a stalled call must not freeze the pet (the demo cache covers the rest)
    return OpenAI(timeout=15.0, max_retries=1)


def request_kwargs(system: str | None, name: str) -> dict:
    kwargs = {"model": config.model()}
    if system:
        kwargs["instructions"] = system
    if config.REASONING_SUMMARY:
        kwargs["reasoning"] = {"summary": config.REASONING_SUMMARY}  # readable thinking in Langfuse
    if tracing.TRACING:
        kwargs["name"] = name  # generation name in Langfuse; the plain client rejects it
        kwargs["metadata"] = {"provider": "openai"}  # filter generations by provider after a switch
    return kwargs


def messages(prompt: str) -> list[dict]:
    """Role-labeled input: Langfuse renders it as a user message (a bare string has no role)."""
    return [{"role": "user", "content": prompt}]


def ask(prompt: str, system: str | None) -> str:
    return (
        client()
        .responses.create(input=messages(prompt), **request_kwargs(system, "ask"))
        .output_text
    )


def ask_json[T: BaseModel](
    prompt: str, schema: type[T], system: str | None, images: list[bytes] | None = None
) -> T:
    response = client().responses.parse(
        input=decisions._input(prompt, images or []),  # text, or text + input_image parts
        text_format=schema,
        **request_kwargs(system, "ask_json"),
    )
    if response.output_parsed is None:
        raise RuntimeError("OpenAI returned no parsable output (refusal or empty answer).")
    return response.output_parsed
