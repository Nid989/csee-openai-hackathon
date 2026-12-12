"""Offline tests for ai/llm.py: no keys, no network. Run: uv run pytest -q"""

from types import SimpleNamespace

from pydantic import BaseModel

from ai import llm, tracing
from ai.providers import anthropic, openai


class Answer(BaseModel):
    city: str


def _fake_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(openai, "ask", lambda p, s: calls.append(p) or "Paris")
    monkeypatch.setattr(openai, "ask_json", lambda p, sc, s: calls.append(p) or sc(city="Paris"))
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
    monkeypatch.setattr(tracing, "TRACING", False)
    assert "name" not in openai.request_kwargs(None, "ask")  # plain OpenAI client rejects it
    monkeypatch.setattr(tracing, "TRACING", True)
    assert openai.request_kwargs("be terse", "ask") == {
        "model": "test-model",
        "instructions": "be terse",
        "name": "ask",
        "metadata": {"provider": "openai"},
    }


def test_reasoning_summary_is_opt_in(monkeypatch):
    from ai import config

    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(tracing, "TRACING", False)
    monkeypatch.setattr(config, "REASONING_SUMMARY", None)
    assert "reasoning" not in openai.request_kwargs(None, "ask")  # non-reasoning models reject it
    monkeypatch.setattr(config, "REASONING_SUMMARY", "auto")
    assert openai.request_kwargs(None, "ask")["reasoning"] == {"summary": "auto"}


def test_openai_input_is_role_labeled():
    assert openai.messages("hi") == [{"role": "user", "content": "hi"}]


def test_claude_generation_gets_role_labeled_input(monkeypatch):
    updates = []
    client = SimpleNamespace(update_current_generation=lambda **kw: updates.append(kw))
    monkeypatch.setattr(tracing, "TRACING", True)
    monkeypatch.setattr(tracing, "get_client", lambda: client, raising=False)
    usage = SimpleNamespace(input_tokens=12, output_tokens=3)
    anthropic.trace(SimpleNamespace(model="claude-x", usage=usage), "hi", "be terse")
    assert updates == [
        {
            "input": [
                {"role": "system", "content": "be terse"},
                {"role": "user", "content": "hi"},
            ],
            "output": None,
            "model": "claude-x",
            "usage_details": {"input": 12, "output": 3},
            "metadata": {"provider": "anthropic"},
        }
    ]


def test_score_maps_python_types_to_langfuse_types(monkeypatch):
    sent = []
    client = SimpleNamespace(create_score=lambda **kw: sent.append(kw))
    monkeypatch.setattr(tracing, "TRACING", True)
    monkeypatch.setattr(tracing, "get_client", lambda: client, raising=False)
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
    monkeypatch.setattr(tracing, "TRACING", False)
    llm.score("user_choice", "do_all", "t1")  # must not raise or call Langfuse
    assert llm.current_trace_id() is None
    with llm.trace_context(session_id="s1", user_id="demo-user"):
        pass


# --- decide(): OpenAI Decisions API ------------------------------------------

from ai import decisions  # noqa: E402

PROFILE = llm.Choice("profile", "Which result is the sheet's lead?", ["A", "B", "none"])
POPUP = llm.Predicate("popup", "A dialog blocks the page.")
RAW = [
    {
        "type": "choice",
        "name": "profile",
        "choice": "B",
        "confidence": 0.97,
        "probabilities": [{"value": "A", "probability": 0.03}, {"value": "B", "probability": 0.97}],
    },
    {"type": "predicate", "name": "popup", "probability": 0.1},
]


def test_question_payloads_match_the_api():
    assert PROFILE.payload() == {
        "type": "choice",
        "name": "profile",
        "instructions": "Which result is the sheet's lead?",
        "choices": [{"value": "A"}, {"value": "B"}, {"value": "none"}],
    }
    levels = llm.Score("tone", "How formal?", ["casual", "formal"]).payload()["levels"]
    assert levels == [{"label": "casual"}, {"label": "formal"}]


def test_decide_keys_answers_by_name_and_caches(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_CACHE", "on")
    calls = []
    monkeypatch.setattr(decisions, "call", lambda t, q, i: calls.append(t) or RAW)
    first = llm.decide("Jan Weber results", [PROFILE, POPUP], images=[b"png"])
    second = llm.decide("Jan Weber results", [PROFILE, POPUP], images=[b"png"])
    assert first["profile"].choice == "B" and first["profile"].confidence == 0.97
    assert first["popup"].probability == 0.1 and not first["popup"].refused
    assert first == second and len(calls) == 1


def test_decide_sends_images_as_input_parts():
    parts = decisions._input("look", [b"\x89PNG"])[0]["content"]
    assert parts[0] == {"type": "input_text", "text": "look"}
    assert parts[1]["image_url"].startswith("data:image/png;base64,")
    assert decisions._input("plain", []) == "plain"


def test_ask_json_passes_images_and_caches_per_image(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_CACHE", "on")
    monkeypatch.setattr(llm, "PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    seen = []

    def fake(prompt, schema, system, images=None):
        seen.append(images)
        return schema(city="Paris")

    monkeypatch.setattr(openai, "ask_json", fake)
    llm.ask_json("where?", Answer)
    llm.ask_json("where?", Answer, images=[b"png-1"])
    llm.ask_json("where?", Answer, images=[b"png-1"])  # cached
    llm.ask_json("where?", Answer, images=[b"png-2"])  # other image, new call
    assert seen == [None, [b"png-1"], [b"png-2"]]


def test_openai_ask_json_sends_images_as_input_parts(monkeypatch):
    sent = {}

    class Responses:
        def parse(self, **kw):
            sent.update(kw)
            return SimpleNamespace(output_parsed=Answer(city="Paris"))

    monkeypatch.setattr(openai, "client", lambda: SimpleNamespace(responses=Responses()))
    openai.ask_json("where?", Answer, None, images=[b"\x89PNG"])
    parts = sent["input"][0]["content"]
    assert parts[0] == {"type": "input_text", "text": "where?"}
    assert parts[1]["type"] == "input_image"
    openai.ask_json("plain", Answer, None)
    assert sent["input"] == "plain"
