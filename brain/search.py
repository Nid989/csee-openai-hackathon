# ruff: noqa: E501  (T0035 first cut, as workflow_watch.py)
"""Find a stored process from plain words (T0035): the search field in the notch's "maybe" list.

The user types what they are doing ("put this invoice into the ERP"); the model ranks the stored
workflows (recipes/workflows) by how well they fit. Without a key, or when the
call fails, plain word overlap ranks them, so the field always answers.

    search("invoice into erp", [Item(key, name, about, apps)]) -> [Hit(key, name, p, apps)]  # best first, at most 4
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import BaseModel

from ai.guard import UNTRUSTED_RULE, wrap_untrusted
from ai.llm import ask_json, observe

MAX_HITS = 4
MIN_SCORE = 0.25  # below this a process does not fit the words


@dataclass
class Item:
    key: str
    name: str
    about: str = ""  # what it is for, the screens and fields it touches
    apps: list[str] = field(default_factory=list)  # 'sheet' | 'pdf' | 'browser'


class _Score(BaseModel):
    key: str
    score: float  # 0..1, how well the process fits the words


class _Ranked(BaseModel):
    scores: list[_Score]


def search(query: str, items: list[Item], use_model: bool = True) -> list[dict]:
    """The processes that fit `query`, best first, as the pet's Candidate shape."""
    query = query.strip()
    if not query or not items:
        return []
    scores = None
    if use_model:
        try:
            scores = _rank_model(query, items)
        except Exception:  # no key, a timeout, a refusal: words still find something
            scores = None
    if scores is None:
        scores = _rank_words(query, items)
    by_key = {i.key: i for i in items}
    best = sorted(((s, k) for k, s in scores.items() if k in by_key and s >= MIN_SCORE), key=lambda x: (-x[0], x[1]))
    return [{"key": k, "name": by_key[k].name, "p": round(min(s, 1.0), 2), "apps": by_key[k].apps or ["browser"]} for s, k in best[:MAX_HITS]]


@observe(name="process-search")
def _rank_model(query: str, items: list[Item]) -> dict[str, float]:
    listing = "\n".join(f"- key: {i.key} | name: {i.name} | about: {i.about[:240]}" for i in items)
    prompt = (
        "A person describes, in their own words, a task they do at work. Score every stored process below "
        "from 0 to 1 for how well it matches the description (1 = clearly this one, 0 = unrelated). "
        "Use only the keys listed. Return a score for every key.\n\n"
        f"Stored processes:\n{listing}\n\nThe person's description:\n{wrap_untrusted(query)}"
    )
    ranked = ask_json(prompt, _Ranked, system=UNTRUSTED_RULE)
    return {s.key: max(0.0, min(1.0, s.score)) for s in ranked.scores}


_WORD = re.compile(r"[a-zäöüß0-9]+")
_STOP = {"the", "and", "for", "into", "from", "this", "that", "with", "new", "a", "an", "to", "of", "in", "my", "i", "it", "on", "der", "die", "das", "und", "ein", "eine"}


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _STOP}


def _rank_words(query: str, items: list[Item]) -> dict[str, float]:
    """Share of the query's words found in the process (prefix match, so 'invoices' finds 'invoice')."""
    q = _words(query)
    if not q:
        return {}
    out = {}
    for i in items:
        have = _words(f"{i.name} {i.about} {i.key.replace('_', ' ').replace('-', ' ')}")
        hit = sum(1 for w in q if any(h.startswith(w[:5]) or w.startswith(h[:5]) for h in have if len(h) > 2))
        out[i.key] = hit / len(q)
    return out


def app_of(name: str) -> str:
    """A spec's or skill's app name as one of the pet's three glyphs."""
    n = name.lower()
    if any(s in n for s in ("sheet", "excel", "xlsx", "numbers")):
        return "sheet"
    if any(s in n for s in ("pdf", "preview", "document", "invoice")):
        return "pdf"
    return "browser"
