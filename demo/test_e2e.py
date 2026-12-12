"""Live end-to-end demo check (real Chrome, Excel, sensor, brain, executor). Skipped unless E2E=1.

    E2E=1 uv run pytest demo/test_e2e.py -s
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.skipif(os.getenv("E2E") != "1", reason="live demo e2e: set E2E=1"),
]


def test_demo_end_to_end():
    root = Path(__file__).resolve().parent.parent
    r = subprocess.run([sys.executable, "-m", "demo.e2e"], cwd=root, timeout=1500)
    assert r.returncode == 0, "demo.e2e reported failed checks (see its output)"
