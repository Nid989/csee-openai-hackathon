"""OpenAI Decisions API: pick, judge or rate instead of writing text (POST /decisions, gpt-6-luna).

    answers = decide("Results for Jan Weber ...", [
        Choice("profile", "Which result is the sheet's lead?", ["A", "B", "none"]),
        Predicate("popup", "A dialog blocks the page."),
    ], images=[png_bytes])
    answers["profile"].choice, answers["profile"].confidence, answers["popup"].probability

Questions are answered in one call, in order. Answers are keyed by question name.
"""

import base64
import json
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import BaseModel

from ai import config, tracing


@dataclass
class Choice:
    """Choose one of 2-255 values."""

    name: str
    instructions: str
    choices: list[str | bool]
    descriptions: dict[str, str] = field(default_factory=dict)

    def payload(self) -> dict:
        options = [
            {
                "value": c,
                **({"description": self.descriptions[c]} if c in self.descriptions else {}),
            }
            for c in self.choices
        ]
        return {
            "type": "choice",
            "name": self.name,
            "instructions": self.instructions,
            "choices": options,
        }


@dataclass
class Predicate:
    """How likely a statement about the input is true."""

    name: str
    instructions: str

    def payload(self) -> dict:
        return {"type": "predicate", "name": self.name, "instructions": self.instructions}


@dataclass
class Score:
    """Rate the input on 2-10 ordered levels (labels low to high)."""

    name: str
    instructions: str
    levels: list[str]

    def payload(self) -> dict:
        levels = [{"label": label} for label in self.levels]
        return {
            "type": "score",
            "name": self.name,
            "instructions": self.instructions,
            "levels": levels,
        }


Question = Choice | Predicate | Score


class Answer(BaseModel):
    """One answer. Fields that do not apply to the question type stay None."""

    type: Literal["choice", "predicate", "score", "refusal"]
    name: str | None = None
    choice: str | bool | None = None  # choice
    probability: float | None = None  # predicate
    score: float | None = None  # score
    confidence: float | None = None  # choice, score
    probabilities: list[dict] = []  # choice, score: [{value, probability, label?}]

    @property
    def refused(self) -> bool:
        return self.type == "refusal"


def _input(text: str, images: list[bytes]) -> str | list[dict]:
    if not images:
        return text
    parts = [{"type": "input_text", "text": text}]
    for png in images:
        url = "data:image/png;base64," + base64.b64encode(png).decode()
        parts.append({"type": "input_image", "image_url": url})
    return [{"type": "message", "role": "user", "content": parts}]


def _client():
    from openai import OpenAI  # config only: key and base URL, the SDK has no /decisions method

    return OpenAI()


@tracing.observe(name="decide", as_type="generation", capture_input=False)
def call(text: str, questions: list[Question], images: list[bytes]) -> list[dict]:
    """One live POST /decisions. Returns the raw answers, in question order."""
    body = {
        "model": config.DECISIONS_MODEL,
        "input": _input(text, images),
        "questions": [q.payload() for q in questions],
    }
    openai = _client()
    response = httpx.post(
        f"{str(openai.base_url).rstrip('/')}/decisions",
        json=body,
        headers={"Authorization": f"Bearer {openai.api_key}"},
        timeout=15,  # same budget as ask(): a stuck call must not stall a run step
    )
    if response.status_code != 200:
        raise RuntimeError(f"Decisions API {response.status_code}: {response.text[:200]}")
    data = response.json()
    usage = data.get("usage", {})
    tracing.record_generation(
        model=data.get("model", config.DECISIONS_MODEL),
        input={"text": text, "images": len(images), "questions": body["questions"]},
        output=data["answers"],
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
    )
    return data["answers"]


def parse(raw: str, questions: list[Question]) -> dict[str, Answer]:
    """Key answers by question name (answers come back in question order)."""
    answers = [Answer.model_validate(a) for a in json.loads(raw)]
    return {q.name: a for q, a in zip(questions, answers, strict=True)}
