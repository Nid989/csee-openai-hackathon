"""secret_in_prompt (code check before the LLM call). Offline: Langfuse is mocked."""

from types import SimpleNamespace

from ai import llm, tracing


def _client(sent, trace_id="t1"):
    return SimpleNamespace(
        create_score=lambda **kw: sent.append(kw), get_current_trace_id=lambda: trace_id
    )


def test_find_secrets_names_kinds_not_values():
    assert tracing.find_secrets("Hi Jan, worth a quick chat about Acme?") == []
    assert tracing.find_secrets("mail jan.weber@acme.de please") == ["email"]
    assert tracing.find_secrets("key sk-proj-abcdefghijklmnop1234") == ["api_key"]
    assert tracing.find_secrets("LANGFUSE_SECRET_KEY=sk-lf-0123456789abcdef") == ["api_key"]
    assert tracing.find_secrets("pay with 4111 1111 1111 1111") == ["card_number"]
    assert tracing.find_secrets("tel 0170 1234567, row id 1234567890123") == []  # fails Luhn


def test_check_prompt_scores_once_per_trace_and_updates_on_new_kind(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(tracing, "TRACING", True)
    monkeypatch.setattr(tracing, "get_client", lambda: _client(sent), raising=False)
    monkeypatch.setattr(tracing, "_in_span", lambda: True)  # the client mock stands in for a span
    tracing._found.clear()
    llm.check_prompt(None, "no secrets here")
    llm.check_prompt("still none")  # same state: no second score
    llm.check_prompt("write to anna@example.com")
    llm.check_prompt("again anna@example.com")  # nothing new
    llm.check_prompt("sk-proj-abcdefghijklmnop1234")
    assert [(s["name"], s["value"], s["comment"]) for s in sent] == [
        ("secret_in_prompt", 0.0, None),
        ("secret_in_prompt", 1.0, "email"),
        ("secret_in_prompt", 1.0, "api_key, email"),
    ]
    assert {s["score_id"] for s in sent} == {"t1-secret_in_prompt"}  # updates one score
    assert all("anna" not in str(s) and "sk-proj" not in str(s) for s in sent)


def test_check_prompt_is_silent_without_a_trace_or_tracing(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(tracing, "TRACING", False)
    assert llm.check_prompt("anna@example.com") == ["email"]  # still reports, scores nothing
    monkeypatch.setattr(tracing, "TRACING", True)
    monkeypatch.setattr(tracing, "get_client", lambda: _client(sent, None), raising=False)
    llm.check_prompt("anna@example.com")  # not inside a trace
    assert sent == []


def test_ask_checks_the_prompt_before_the_call(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "m")
    monkeypatch.delenv("LLM_CACHE", raising=False)
    monkeypatch.setattr(llm, "check_prompt", lambda *t: seen.append(t))
    from ai.providers import openai

    monkeypatch.setattr(openai, "ask", lambda p, s: "ok")
    llm.ask("hello anna@example.com", system="be terse")
    assert seen == [("be terse", "hello anna@example.com")]


def test_mask_drops_encrypted_reasoning_but_keeps_the_answer():
    item = [{"type": "reasoning", "summary": [], "encrypted_content": "gAAAA" + "x" * 3000}]
    out = tracing.mask(data=[*item, {"type": "message", "text": "mail anna@example.com"}])
    assert out[0]["encrypted_content"] == "[encrypted reasoning omitted]"
    assert out[1]["text"] == "mail [REDACTED_EMAIL]"


def test_ids_outside_a_span_do_not_ask_langfuse(monkeypatch):
    def boom():
        raise AssertionError("Langfuse logs an error when asked for ids outside a span")

    client = SimpleNamespace(get_current_trace_id=boom, get_current_observation_id=boom)
    monkeypatch.setattr(tracing, "TRACING", True)
    monkeypatch.setattr(tracing, "get_client", lambda: client, raising=False)
    assert tracing.current_trace_id() is None
    assert tracing.current_observation_id() is None
