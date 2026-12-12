"""The message in a connection request is built on the Notes in Excel. No model call."""

from brain import first_contact
from brain.forecast import load


def test_connect_message_uses_the_notes_and_fits_the_box(monkeypatch):
    case = load("open_cases")[0].model_copy(update={
        "applicant": "Nina Vogel", "notes": "met at a data meetup"})
    prompts, answer = [], {"text": "Hi Nina, good to meet you at the meetup. Connect? Lea"}

    def ask(prompt, schema, **_kw):
        prompts.append(prompt)
        return schema(**answer)

    monkeypatch.setattr(first_contact, "ask_json", ask)
    assert first_contact.draft(case, connect=True) == answer["text"]
    assert "met at a data meetup" in prompts[0] and "connection request" in prompts[0]
    answer["text"] = "Hi Nina, " + "x" * first_contact.MAX_CONNECT
    assert first_contact.draft(case, connect=True) == ""
    first_contact.draft(case)
    assert "connection request" not in prompts[-1]
