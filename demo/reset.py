# ruff: noqa: E501
"""Reset the demo to a known state.

    uv run python -m demo.reset            # rehearsal state: leads 1 and 2 already done by hand
    uv run python -m demo.reset --clean    # nothing done: you do the first two live on stage

Clears the mock site's conversations and the ERP's invoices (T0028), and rewrites the Status column of both workbooks by header
name (in Excel when the workbook is open there, in the file otherwise). Also drops the executor
ledger for a clean run: pass --keep-ledger to leave it. --clean also empties the skill store the
brain uses (skills/, or PET_SKILLS_DIR), so the first routine is a discovery again: pass
--keep-skills to leave it.
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import urllib.error
import urllib.request

from brain.skills import SkillStore
from demo import data, site
from executor.excel import ExcelBook
from executor.ledger import DEFAULT_PATH


def reset_site(seed: bool) -> str:
    url = f"http://{site.HOST}:{site.PORT}/__reset?seed={int(seed)}"
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="POST"), timeout=2)
        return "running site reset"
    except (urllib.error.URLError, OSError):
        site.reset_state(seed=seed)
        return "site not running: wrote a fresh state file"


ERP_URL = "http://127.0.0.1:8792"  # T0028: the Next.js mock ERP in demo/erp/
ERP_STATE = data.DEMO_DIR / "erp" / ".erp-state.json"


def reset_erp(seed: bool) -> str:  # T0028
    try:
        req = urllib.request.Request(f"{ERP_URL}/__reset?seed={int(seed)}", method="POST")
        urllib.request.urlopen(req, timeout=2)
        return "running ERP reset"
    except (urllib.error.URLError, OSError):
        # not running: no state file means the seeded start; an empty list means nothing booked
        if seed:
            ERP_STATE.unlink(missing_ok=True)
        else:
            ERP_STATE.write_text('{"invoices": [], "just_booked": null, "log": ["Demo zurückgesetzt · 0 Rechnungen bereits gebucht"]}', encoding="utf-8")
        return "ERP not running: reset its state file"


async def reset_status(clean: bool) -> list[str]:
    notes = []
    done = {} if clean else {lid: "Sent" for lid, *_ in data.LEADS[: data.DONE_BY_HAND]}
    for fname, done_by_id in (("leads.xlsx", done), ("leads-fresh-reordered.xlsx", {})):
        book = ExcelBook(f"excel:{fname}!Leads", path=data.DEMO_DIR / fname)
        await book.set_column("Status", done_by_id)
        notes.append(f"{fname}: Status reset via {book.last_backend}")
    return notes


def clear_skills(root=None) -> list[str]:
    """Remove saved skills (dirs with a sop.json) and the "never" list from the brain's store."""
    store = SkillStore(root)
    removed = []
    for sop in sorted(store.root.glob("*/sop.json")):
        shutil.rmtree(sop.parent)
        removed.append(sop.parent.name)
    sup = store.root / "suppressed.json"
    if sup.exists():
        sup.unlink()
        removed.append("suppressed.json")
    return removed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clean", action="store_true", help="no lead is done yet")
    ap.add_argument("--keep-ledger", action="store_true")
    ap.add_argument("--keep-skills", action="store_true", help="with --clean: keep saved skills")
    args = ap.parse_args()
    print(reset_site(seed=not args.clean))
    print(reset_erp(seed=not args.clean))  # T0028
    for line in asyncio.run(reset_status(args.clean)):
        print(line)
    if not args.keep_ledger and DEFAULT_PATH.exists():
        DEFAULT_PATH.unlink()
        print("executor ledger cleared")
    if args.clean and not args.keep_skills:
        gone = clear_skills()
        print(f"skill store {SkillStore().root} cleared ({len(gone)} entries)")


if __name__ == "__main__":
    main()
