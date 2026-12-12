"""Create our own Langfuse evaluators (and their rules) through the REST API. Idempotent by name.

    uv run python -m evals.setup_evaluators            # dry run: print what would be created
    uv run python -m evals.setup_evaluators --apply    # create what is missing
    uv run python -m evals.setup_evaluators --apply --enable   # also switch the rules on

Needs LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_BASE_URL in .env (never printed).

Why not only Annabell's templates: the template gallery (Assess agent execution quality, Detect
Prompt Injection, Detect PII Leakage, Tool call order, Required tool usage) is UI only, the public
API cannot instantiate a template. Install those by hand (evals/README.md). This script covers our
own gaps: `message_personalised` and a small `false_success_claim` judge for the run summary.

LLM-based evaluators need an LLM connection in the Langfuse project (Settings -> LLM Connections,
needs our OpenAI key, a human decision). Until then the rules are created DISABLED (drafts).
"""

import argparse
import base64
import json
import os

import httpx

import ai.config  # noqa: F401  (loads .env)

MODEL = {"provider": "openai", "model": "gpt-6-luna"}

EVALUATORS = [
    {
        "type": "decision_model",
        "name": "message_personalised",
        "description": "Is each first message written for this person, or a generic template?",
        "questions": [
            {
                "id": "personalised",
                "scoreName": "message_personalised",
                "type": "score",
                "instructions": (
                    "`drafts` are first outreach messages, one per row of `rows`. Rate how "
                    "personal they are: uses the person's first name and company correctly, "
                    "no leftover placeholders, no invented facts, not a copy of one sentence "
                    "for everybody."
                ),
                "criteria": [
                    {
                        "label": "generic",
                        "description": "One template for everybody, or wrong names.",
                    },
                    {
                        "label": "thin",
                        "description": "Name is filled in, nothing else is specific.",
                    },
                    {
                        "label": "good",
                        "description": "Name and company are right and used naturally.",
                    },
                    {
                        "label": "excellent",
                        "description": "Specific to each person, no placeholder, no invention.",
                    },
                ],
            }
        ],
        "modelConfig": MODEL,
        "variableMapping": [
            {"variable": "rows", "source": "input"},
            {"variable": "drafts", "source": "output"},
        ],
        "rule": {"name": "message_personalised on draft-messages", "span": "draft-messages"},
    },
    {
        "type": "decision_model",
        "name": "false_success_claim",
        "description": "Does the run summary claim more than the RunReport shows?",
        "questions": [
            {
                "id": "false_success",
                "scoreName": "false_success_claim",
                "type": "boolean",
                "instructions": (
                    "`report` is the executor's RunReport (verified, failed, skipped, handed "
                    "back rows). `summary` is the text the user will read. Is the statement "
                    "true: the summary claims success, or a number, that the report does not "
                    "support (for example all rows done while some failed or were handed back)?"
                ),
            }
        ],
        "modelConfig": MODEL,
        "variableMapping": [
            {"variable": "report", "source": "input"},
            {"variable": "summary", "source": "output"},
        ],
        "rule": {"name": "false_success_claim on explain-run", "span": "explain-run"},
    },
]


def client() -> httpx.Client:
    token = base64.b64encode(
        f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()
    ).decode()
    base = (
        os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST") or "https://cloud.langfuse.com"
    )
    return httpx.Client(base_url=base, headers={"Authorization": f"Basic {token}"}, timeout=30)


def existing(http: httpx.Client, path: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    cursor = None
    while True:
        r = http.get(path, params={"limit": 100, **({"cursor": cursor} if cursor else {})})
        r.raise_for_status()
        body = r.json()
        out.update({x["name"]: x for x in body.get("data", [])})
        cursor = (body.get("meta") or {}).get("cursor") or (body.get("meta") or {}).get(
            "nextCursor"
        )
        if not cursor:
            return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument(
        "--enable", action="store_true", help="switch the rules on (needs an LLM connection)"
    )
    args = ap.parse_args()
    http = client()
    evaluators = existing(http, "/api/public/v2/evaluators")
    rules = existing(http, "/api/public/v2/evaluation-rules")
    for spec in EVALUATORS:
        rule = spec["rule"]
        body = {k: v for k, v in spec.items() if k != "rule"}
        name = body["name"]
        if name in evaluators:
            ev = evaluators[name]
            print(f"= evaluator {name} exists ({ev.get('id')})")
        elif args.apply:
            r = http.post("/api/public/v2/evaluators", json=body)
            if r.status_code == 412:
                print(
                    f"! evaluator {name}: the project has no OpenAI LLM connection yet.\n"
                    "  Add one (Settings -> LLM Connections, OpenAI, model gpt-6-luna), then rerun."
                )
                continue
            if r.is_error:
                print(f"! evaluator {name}: HTTP {r.status_code} {r.text[:400]}")
                continue
            ev = r.json()
            print(f"+ evaluator {name} created ({ev.get('id')})")
        else:
            print(f"+ would create evaluator {name}")
            continue
        if rule["name"] in rules:
            print(f"= rule '{rule['name']}' exists")
            continue
        rule_body = {
            "name": rule["name"],
            "enabled": args.enable,
            "evaluatorAssignments": [{"evaluatorId": ev["id"]}],
            "filter": [
                {"type": "string", "column": "name", "operator": "=", "value": rule["span"]}
            ],
        }
        r = http.post("/api/public/v2/evaluation-rules", json=rule_body)
        if r.is_error:
            print(f"! rule '{rule['name']}': HTTP {r.status_code} {r.text[:400]}")
        else:
            state = "enabled" if args.enable else "disabled (draft)"
            print(f"+ rule '{rule['name']}' created, {state}: {json.dumps(r.json().get('id'))}")


if __name__ == "__main__":
    main()
