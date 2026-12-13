# ruff: noqa: E501  (test tables)
"""The generic CUA runner (executor/cua_task.py): its tools, its task text and its results, without a screen."""

from executor import cua_task


def test_tools_take_the_task_steps_and_generic_outcomes():
    steps = [{"id": "s1", "label": "Open the invoice list"}, {"id": "s2", "label": "Find INV-77031"}]
    _screen, tools, _emit = cua_task.setup("erp", steps)
    by_name = {t["name"]: t for t in tools}
    assert by_name["click"]["parameters"]["properties"]["step"]["enum"] == ["s1", "s2"]
    outcome = by_name["finish"]["parameters"]["properties"]["rows"]["items"]["properties"]["outcome"]
    assert outcome["enum"] == ["done", "skipped", "asked", "unverified"]
    text = cua_task.task_text({"name": "Check INV-77031", "said": ["is it booked?"]}, steps)
    assert "s2. Find INV-77031" in text and "- is it booked?" in text


def test_results_come_from_the_last_finish_call():
    history = [
        {"type": "function_call", "name": "finish", "arguments": '{"summary": "x", "rows": [{"row_id": "old", "outcome": "asked"}]}'},
        {"type": "function_call", "name": "click", "arguments": "{}"},
        {"type": "function_call", "name": "finish", "arguments": '{"summary": "y", "rows": [{"row_id": "INV-77031", "outcome": "done"}]}'},
    ]
    assert cua_task.finish_rows(history) == [{"row_id": "INV-77031", "outcome": "done"}]
    assert cua_task.finish_rows([]) == []
