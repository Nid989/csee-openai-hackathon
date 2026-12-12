"""CV check (T0030): for every must-have of the role, what the CV shows, with the line as evidence.

    uv run python -m brain.cv_check A13

The model finds the passages; code makes sure that each one really is in the CV. "Met" without a
line from the CV is shown as "unclear". No score and no verdict: the recruiter decides.
"""

import argparse
import json
from datetime import date
from typing import Literal

from pydantic import BaseModel

from ai.guard import UNTRUSTED_RULE, reveal, wrap_untrusted
from ai.llm import ask_json, observe
from brain.forecast import ROOT, Case, company, load, whole

PROMPT = ROOT / "ai" / "prompts" / "cv_check.md"
MAX_EVIDENCE = 160


class Finding(BaseModel):
    need: str
    status: Literal["met", "missing", "unclear"]
    evidence: str  # copied from the CV, or ""


class RawCheck(BaseModel):  # what the model returns
    findings: list[Finding]


def must_haves(role: str) -> list[str]:
    return [n.strip() for n in company()["roles"][role]["must_have"].split(",")]


def _plain(text: str) -> str:
    return " ".join(reveal(text).split()).casefold()


def verify(raw: RawCheck, needs: list[str], cv: str) -> list[Finding]:
    """One finding per must-have, in the role's order; evidence only if the CV contains it."""
    by_need = {_plain(f.need): f for f in raw.findings}
    out = []
    for need in needs:
        f = by_need.get(_plain(need))
        if f is None:
            out.append(Finding(need=need, status="unclear", evidence=""))
            continue
        quote = " ".join(f.evidence.split()).strip("\"'“”„…")
        if not quote or len(quote) > MAX_EVIDENCE or _plain(quote) not in _plain(cv):
            quote = ""
        status = "unclear" if f.status == "met" and not quote else f.status
        out.append(Finding(need=need, status=status, evidence=quote))
    return out


@observe(name="cv-check")
def check_cv(case: Case) -> list[Finding]:
    needs = must_haves(case.role)
    prompt = (PROMPT.read_text().replace("{{today}}", date.today().isoformat())
              .replace("{{needs}}", json.dumps(needs, ensure_ascii=False))
              .replace("{{cv}}", wrap_untrusted({"cv": whole(case.cv)})))
    return verify(ask_json(prompt, RawCheck, system=UNTRUSTED_RULE), needs, case.cv)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id")
    case_id = ap.parse_args().case_id
    case = next((c for c in load("open_cases") + load("past_cases") if c.id == case_id), None)
    if case is None or not case.cv:
        ap.error(f"no CV for {case_id}")
    print(f"{case.applicant}: {case.cv}\n")
    for f in check_cv(case):
        print(f"  {f.status:8} {f.need}" + (f": “{f.evidence}”" if f.evidence else ""))


if __name__ == "__main__":
    main()
