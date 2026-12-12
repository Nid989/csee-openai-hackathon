"""Run a long-lived process and restart it when the code changes (hot reload).

    uv run python dev.py brain    # python -m brain (watches ai brain executor sensor review)
    uv run python dev.py site     # python -m demo.site (watches demo)

Restarts on .py files and on the LLM prompts (ai/prompts/*.md). Data the processes write
themselves (skills/, ledger, site state, tests) does not trigger a restart.
A restart ends a running routine, so the pet shows the brain as disconnected for a moment.
"""

from __future__ import annotations

import sys
from pathlib import Path

from watchfiles import DefaultFilter, run_process

TARGETS = {
    "brain": ("python -m brain", ["ai", "brain", "executor", "sensor", "review"]),
    "site": ("python -m demo.site", ["demo"]),
}


class CodeFilter(DefaultFilter):
    def __call__(self, change, path: str) -> bool:
        if not super().__call__(change, path):
            return False
        p = Path(path)
        if "tests" in p.parts or p.name.startswith(("test_", "e2e", "rehearse")):
            return False
        return p.suffix == ".py" or (p.suffix == ".md" and "prompts" in p.parts)


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in TARGETS:
        sys.exit(f"usage: uv run python dev.py {{{'|'.join(TARGETS)}}}")
    command, paths = TARGETS[sys.argv[1]]
    run_process(
        *paths, target=command, target_type="command", watch_filter=CodeFilter(), sigint_timeout=1
    )


if __name__ == "__main__":
    main()
