"""T0030: anyone can apply, applicants answer, and an answer starts a new turn. No model call."""

import time

import pytest

from demo.hr import site


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(site, "REPLY_DELAY", 0)
    monkeypatch.setattr(site, "REPLIES", True)
    monkeypatch.setattr(site, "answer_fn", lambda _c, sent: f"Re: {sent[-1]}")
    site.reset()
    yield
    site.reset()


def until(cond):
    for _ in range(200):
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("timeout")


NEW = {"applicant": "Ada <b>Test</b>", "role": "R1", "message": "Hello", "cv": "line 1\nline 2"}


def test_an_application_lands_on_top_of_the_mail_and_is_escaped():
    i = site.apply(NEW)
    html = site.route("/mail", {})
    assert html.index(f"open-{i}") < html.index("open-A06")
    assert "<b>Test</b>" not in html and 'class="n"' in html
    site.route(f"/mail/{i}", {})
    assert not site.BY_ID[i]["unread"]
    assert "line 2" in site.route(f"/mail/{i}/cv", {})


def test_incomplete_applications_are_refused_and_the_public_page_shows_no_applicant():
    assert not site.apply({**NEW, "role": "R9"}) and not site.apply({**NEW, "message": " "})
    assert "Clara" not in site.route("/apply", {}) and "nav-" not in site.route("/apply", {})


def test_an_answer_starts_a_new_turn():
    assert site.act("A01", "reply_linkedin", "Tue 10:00?")
    until(lambda: site.BY_ID["A01"]["turn"] == 1)
    c = site.BY_ID["A01"]
    assert c["message"] == "Re: Tue 10:00?" and c["thread"][-1] == "Lea: Tue 10:00?"
    assert not site.done("A01", "reply_linkedin")  # she may write again
    assert "done-reply_linkedin" not in site.route("/messages/A01", {})


def test_no_answer_after_a_reset_or_to_an_outdated_message():
    site._typing["A01"] = "new"
    site.receive("A01", "late", "old")
    site.reset()
    site.receive("A01", "late", "new")
    assert site.BY_ID["A01"]["turn"] == 0


def test_polling_does_not_change_whom_lea_works_on():
    site.route("/messages/A03", {})
    site.route("/messages/A04", {}, poll=True)
    assert site._last["case"] == "A03"


def test_a_quiet_applicant_is_marked_until_lea_writes_again():
    assert "No reply for 8 days" in site.route("/mail", {})
    assert "No reply for 8 days" in site.route("/mail/A15", {})
    assert site.act("A15", "reply_email", "Hi Malik, still interested?")
    assert "No reply for" not in site.route("/mail", {})
    until(lambda: site.BY_ID["A15"]["turn"] == 1)
    assert "Malik: " not in site.BY_ID["A15"]["thread"]  # no empty line for the silence
    assert site.BY_ID["A15"]["thread"][-1] == "Lea: Hi Malik, still interested?"


def test_a_connection_request_may_carry_a_message():
    page = site.route("/people/A01", {})
    assert 'data-testid="connect-message"' in page
    assert not site.act("A01", "send_connection", "x" * (site.MAX_CONNECT + 1))
    assert site.act("A01", "send_connection", "Hi <Clara>")
    assert "Hi &lt;Clara&gt;" in site.route("/people/A01", {})
    assert site.act("A02", "send_connection", "")  # the message is optional
