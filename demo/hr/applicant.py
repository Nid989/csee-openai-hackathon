"""The other side of the HR demo (T0030): a fictional applicant answers what the recruiter sent."""

from pathlib import Path

from pydantic import BaseModel

from ai.guard import UNTRUSTED_RULE, wrap_untrusted
from ai.llm import ask_json, observe

PROMPT = Path(__file__).resolve().parents[2] / "ai" / "prompts" / "applicant.md"
MAX_ANSWER = 300


class Answer(BaseModel):
    text: str  # empty: nothing left to say


@observe(name="demo-applicant-answer")
def answer(case: dict, sent: list[str]) -> str:
    """What this applicant writes back after `sent`, or "" if the conversation rests."""
    about = {"name": case["applicant"], "works_at": case["current_company"], "cv": case["cv"]}
    first = case["applicant"].split()[0]
    thread = [*case["thread"], *([f"{first}: {case['message']}"] if case["message"] else []),
              *(f"Lea: {t}" for t in sent)]
    prompt = (PROMPT.read_text().replace("{{applicant}}", wrap_untrusted(about))
              .replace("{{thread}}", wrap_untrusted(thread)))
    return ask_json(prompt, Answer, system=UNTRUSTED_RULE).text.strip()[:MAX_ANSWER]
