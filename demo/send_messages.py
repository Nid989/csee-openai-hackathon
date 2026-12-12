"""Send the generated messages into network.demo (the mock networking site).

Reads demo/leads-messages.xlsx (output of generate_messages.py), maps each lead to a profile in
demo/mock-linkedin/people.json by exact Name + Company, and posts the Message via the site's
API. Then reads /api/state back to verify each text arrived.

    uv run python demo/send_messages.py --dry-run   # show what would be sent
    uv run python demo/send_messages.py             # send and verify

Skipped, never sent:
- rows flagged for review (Status starts with REVIEW)
- rows without a message, or without a company (cannot map to a profile)
- messages still containing a [placeholder]
- profiles that already have a conversation on the site
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = ROOT / "demo" / "leads-messages.xlsx"
PEOPLE = ROOT / "demo" / "mock-linkedin" / "people.json"
BASE = "http://127.0.0.1:8790"


def get_state() -> dict:
    with urllib.request.urlopen(f"{BASE}/api/state", timeout=5) as r:
        return json.load(r)["conversations"]


def post_send(profile_id: str, text: str) -> None:
    req = urllib.request.Request(
        f"{BASE}/api/send",
        data=json.dumps({"profile_id": profile_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        r.read()


def profile_index() -> dict[tuple[str, str], str]:
    people = json.loads(PEOPLE.read_text(encoding="utf-8"))
    return {(p["name"], p["company"]): p["id"] for p in people}


def main() -> None:
    dry = "--dry-run" in sys.argv
    index = profile_index()
    conversations = get_state()
    ws = openpyxl.load_workbook(WORKBOOK).active
    header = [c.value for c in ws[1]]
    col = {name: header.index(name) for name in header if name}

    plan = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        lead_id = row[col["LeadID"]]
        name = row[col["Name"]]
        company = row[col["Company"]]
        status = row[col["Status"]] or ""
        message = row[col["Message"]] or ""
        if not name:
            continue
        if str(status).startswith("REVIEW"):
            plan.append((lead_id, "skip: flagged for review", None, None))
            continue
        if not company:
            plan.append((lead_id, "skip: no company, cannot map to a profile", None, None))
            continue
        if not message:
            plan.append((lead_id, "skip: no message", None, None))
            continue
        if re.search(r"\[[^\]]+\]", message):
            plan.append((lead_id, "skip: message still has a [placeholder]", None, None))
            continue
        pid = index.get((name, company))
        if pid is None:
            plan.append((lead_id, "skip: no matching profile", None, None))
            continue
        if pid in conversations:
            plan.append((lead_id, "skip: already has a conversation on the site", pid, None))
            continue
        plan.append((lead_id, "send", pid, message))

    for lead_id, action, pid, _ in plan:
        print(f"{lead_id}: {action}" + (f"  [{pid}]" if pid else ""))

    to_send = [(lead_id, pid, msg) for lead_id, action, pid, msg in plan if action == "send"]
    if dry:
        print(f"Dry run: {len(to_send)} message(s) would be sent. Nothing sent.")
        return

    for lead_id, pid, msg in to_send:
        post_send(pid, msg)
        print(f"{lead_id}: sent to {pid}")

    after = get_state()
    ok = 0
    for lead_id, pid, msg in to_send:
        texts = [m["text"] for m in after.get(pid, [])]
        if msg in texts:
            ok += 1
        else:
            print(f"{lead_id}: NOT verified in /api/state")
    print(f"Verified {ok}/{len(to_send)} in network.demo state.")


if __name__ == "__main__":
    main()
