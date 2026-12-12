"""The first message to someone the recruiter added in Excel and has not contacted yet (T0030).

The model only writes the text. Code checks it, the recruiter approves it, brain/forecast_live.py
sends it.
"""

import json
from pathlib import Path

from pydantic import BaseModel

from ai.guard import UNTRUSTED_RULE, check_draft, wrap_untrusted
from ai.llm import ask_json, observe
from brain.forecast import Case, company

PROMPT = Path(__file__).resolve().parent.parent / "ai" / "prompts" / "first_contact.md"


class RawDraft(BaseModel):
    text: str


@observe(name="first-contact-draft")
def draft(case: Case) -> str:
    """The message, or "" if there is none that is safe to send."""
    person = {"name": case.applicant, "company": case.current_company, "notes": case.notes}
    prompt = (PROMPT.read_text()
              .replace("{{role}}", json.dumps(company()["roles"][case.role], ensure_ascii=False))
              .replace("{{person}}", wrap_untrusted(person)))
    text = ask_json(prompt, RawDraft, system=UNTRUSTED_RULE).text.strip()
    ok, _why = check_draft(text, {"Name": case.applicant, "Company": case.current_company})
    return text if ok else ""
