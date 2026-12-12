"""uv run python -m brain  ->  pet WebSocket (8787), feedback (8788), sensor, detector, executor."""

import asyncio
import contextlib

from brain.server import main

if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
