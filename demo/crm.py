"""The demo CRM (T0023): Erik's "Ship IT CRM" from `use cases/crm/fake-crm/`, served as is.

uv run python -m demo.crm            # http://127.0.0.1:8791/  (DEMO_CRM_PORT to change)

The CRM is a static page; its data lives in the browser's localStorage (key `sprocket-crm-v1`), so
there is no server API. Open `/?reset=1` for the sample data (it includes the lead that already
exists, for the parked question), `/?empty=1` for an empty account. The pet needs an http origin
(allowlist and the `crm` site in its tokens, brain/mining.py SITES), hence this server instead of
opening index.html from disk.
"""

import contextlib
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "use cases" / "crm" / "fake-crm"
PORT = int(os.environ.get("DEMO_CRM_PORT", "8791"))
ORIGIN = f"http://127.0.0.1:{PORT}"
STORAGE_KEY = "sprocket-crm-v1"  # localStorage key, for verifying a saved contact over CDP


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")  # always the current CRM files
        super().end_headers()

    def log_message(self, *args) -> None:  # quiet, like demo.site
        pass


def serve(port: int = PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(ROOT)))


if __name__ == "__main__":
    srv = serve()
    print(f"CRM on {ORIGIN}/  (sample data: {ORIGIN}/?reset=1)")
    with contextlib.suppress(KeyboardInterrupt):
        srv.serve_forever()
