"""Offline tests for ai/llm.py: no keys, no network. Run: uv run pytest -q"""

from types import SimpleNamespace

from pydantic import BaseModel

from ai import llm


class Answer(BaseModel):
    city: str


def _fake_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(llm, "_ask_openai", lambda p, s: calls.append(p) or "Paris")
    monkeypatch.setattr(llm, "_json_openai", lambda p, sc, s: calls.append(p) or sc(city="Paris"))
    return calls


def test_cache_off_calls_every_time(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LLM_CACHE", raising=False)
    calls = _fake_calls(monkeypatch)
    assert llm.ask("capital of France?") == "Paris"
    assert llm.ask("capital of France?") == "Paris"
    assert len(calls) == 2


def test_cache_on_replays_text_and_json(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_CACHE", "on")
    calls = _fake_calls(monkeypatch)
    assert llm.ask("capital of France?") == "Paris"
    assert llm.ask("capital of France?") == "Paris"
    first = llm.ask_json("capital of France?", Answer)
    second = llm.ask_json("capital of France?", Answer)
    assert first == second == Answer(city="Paris")
    assert len(calls) == 2  # one live call per kind, repeats come from .llm-cache/


def test_unknown_provider_fails_clearly(monkeypatch):
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    try:
        llm.ask("hi")
    except RuntimeError as error:
        assert "gemini" in str(error)
    else:
        raise AssertionError("expected RuntimeError")


def test_generation_name_only_sent_when_tracing(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(llm, "TRACING", False)
    assert "name" not in llm._openai_kwargs(None, "ask")  # plain OpenAI client rejects it
    monkeypatch.setattr(llm, "TRACING", True)
    assert llm._openai_kwargs("be terse", "ask") == {
        "model": "test-model",
        "instructions": "be terse",
        "name": "ask",
    }


def test_claude_generation_gets_role_labeled_input(monkeypatch):
    updates = []
    client = SimpleNamespace(update_current_generation=lambda **kw: updates.append(kw))
    monkeypatch.setattr(llm, "TRACING", True)
    monkeypatch.setattr(llm, "get_client", lambda: client, raising=False)
    usage = SimpleNamespace(input_tokens=12, output_tokens=3)
    llm._trace_claude(SimpleNamespace(model="claude-x", usage=usage), "hi", "be terse")
    assert updates == [
        {
            "input": [
                {"role": "system", "content": "be terse"},
                {"role": "user", "content": "hi"},
            ],
            "model": "claude-x",
            "usage_details": {"input": 12, "output": 3},
        }
    ]


def test_score_maps_python_types_to_langfuse_types(monkeypatch):
    sent = []
    client = SimpleNamespace(create_score=lambda **kw: sent.append(kw))
    monkeypatch.setattr(llm, "TRACING", True)
    monkeypatch.setattr(llm, "get_client", lambda: client, raising=False)
    llm.score("message_edited", True, "t1")
    llm.score("user_choice", "do_all", "t1", comment="clicked")
    llm.score("edit_ratio", 0.25, "t1")
    assert [(s["name"], s["value"], s["data_type"]) for s in sent] == [
        ("message_edited", 1.0, "BOOLEAN"),
        ("user_choice", "do_all", "CATEGORICAL"),
        ("edit_ratio", 0.25, "NUMERIC"),
    ]
    assert sent[1]["trace_id"] == "t1" and sent[1]["comment"] == "clicked"


def test_tracing_helpers_are_no_ops_without_tracing(monkeypatch):
    monkeypatch.setattr(llm, "TRACING", False)
    llm.score("user_choice", "do_all", "t1")  # must not raise or call Langfuse
    assert llm.current_trace_id() is None
    with llm.trace_context(session_id="s1", user_id="demo-user"):
        pass
