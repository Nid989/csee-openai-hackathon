# ruff: noqa: E501
"""Reset the demo to a known state.

    uv run python -m demo.reset            # rehearsal state: leads 1 and 2 already done by hand
    uv run python -m demo.reset --clean    # nothing done: you do the first two live on stage

Clears the mock site's conversations and rewrites the Status column of both workbooks by header
name (in Excel when the workbook is open there, in the file otherwise). Also drops the executor
ledger for a clean run: pass --keep-ledger to leave it.
"""

from __future__ import annotations

import argparse
import asyncio
import urllib.error
import urllib.request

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


async def reset_status(clean: bool) -> list[str]:
    notes = []
    done = {} if clean else {lid: "Sent" for lid, *_ in data.LEADS[: data.DONE_BY_HAND]}
    for fname, done_by_id in (("leads.xlsx", done), ("leads-fresh-reordered.xlsx", {})):
        book = ExcelBook(f"excel:{fname}!Leads", path=data.DEMO_DIR / fname)
        await book.set_column("Status", done_by_id)
        notes.append(f"{fname}: Status reset via {book.last_backend}")
    return notes


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clean", action="store_true", help="no lead is done yet")
    ap.add_argument("--keep-ledger", action="store_true")
    args = ap.parse_args()
    print(reset_site(seed=not args.clean))
    for line in asyncio.run(reset_status(args.clean)):
        print(line)
    if not args.keep_ledger and DEFAULT_PATH.exists():
        DEFAULT_PATH.unlink()
        print("executor ledger cleared")


if __name__ == "__main__":
    main()
