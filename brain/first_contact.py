"""The first message to someone the recruiter added in Excel and has not contacted yet (T0030), or
the message in a connection request, built on her Notes in Excel.

The model only writes the text. Code checks it, the recruiter approves it, brain/forecast_live.py
sends it.
"""

import json
from pathlib import Path

from pydantic import BaseModel

from ai.guard import UNTRUSTED_RULE, check_draft, wrap_untrusted
from ai.llm import ask_json, observe
from brain.forecast import Case, company

PROMPTS = Path(__file__).resolve().parent.parent / "ai" / "prompts"
MAX_CONNECT = 300  # what the message box of the site takes (demo/hr/site.py)


class RawDraft(BaseModel):
    text: str


@observe(name="first-contact-draft")
def draft(case: Case, connect: bool = False) -> str:
    """The message, or "" if there is none that is safe to send. `connect`: for a connection
    request."""
    name = "connect_message.md" if connect else "first_contact.md"
    person = {"name": case.applicant, "company": case.current_company, "notes": case.notes}
    prompt = ((PROMPTS / name).read_text()
              .replace("{{role}}", json.dumps(company()["roles"][case.role], ensure_ascii=False))
              .replace("{{person}}", wrap_untrusted(person)))
    text = ask_json(prompt, RawDraft, system=UNTRUSTED_RULE).text.strip()
    ok, _why = check_draft(text, {"Name": case.applicant, "Company": case.current_company})
    return text if ok and not (connect and len(text) > MAX_CONNECT) else ""
