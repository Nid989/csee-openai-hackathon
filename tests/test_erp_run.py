"""Tests for ERP app detection (:8792 / :3792) and takeover booking workflow."""

from __future__ import annotations

import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from brain.server import Brain
from brain.skills import SkillStore
from executor.erp_run import erp_origin_from_url


def test_erp_origin_detection():
    assert erp_origin_from_url("http://127.0.0.1:3792/dashboard") == "http://127.0.0.1:3792"
    assert erp_origin_from_url("http://127.0.0.1:8792/invoices") == "http://127.0.0.1:8792"
    assert erp_origin_from_url("http://localhost:8792/") == "http://localhost:8792"
    assert erp_origin_from_url("http://127.0.0.1:9999/", "ACME Finanzen") == "http://127.0.0.1:9999"
    assert erp_origin_from_url("https://example.com/", "Example") is None


def test_brain_proposes_and_executes_erp_workflow(tmp_path, monkeypatch):
    booked: list[dict] = [
        {"invoice_no": "INV-2026-001", "vendor_id": "V-101", "total": "1038.28"},
        {"invoice_no": "RE-24817", "vendor_id": "V-103", "total": "999.60"},
    ]
    vendors = [
        {"id": "V-101", "name": "Hafenblick Druck GmbH", "iban": "DE00 2105 0170 0012 3456 78", "currency": "EUR", "method": "SEPA", "terms": "Net 30", "gl": "6300"},
        {"id": "V-102", "name": "Bluebird Web Studio LLC", "iban": "", "currency": "USD", "method": "ACH", "terms": "Net 30", "gl": "6800"},
        {"id": "V-103", "name": "Kaffeerösterei Hansen KG", "iban": "DE00 2004 1111 0987 6543 21", "currency": "EUR", "method": "SEPA", "terms": "Net 14", "gl": "6640"},
        {"id": "V-104", "name": "Nordlicht GmbH", "iban": "DE00 1001 0010 0555 0001 11", "currency": "EUR", "method": "SEPA", "terms": "Net 30", "gl": "0490"},
        {"id": "V-105", "name": "Nordlicht GmbH", "iban": "DE00 3704 0044 0532 0130 00", "currency": "EUR", "method": "SEPA", "terms": "Net 30", "gl": "0490"},
        {"id": "V-106", "name": "Thistle & Finch Ltd", "iban": "GB00 NWBK 6016 1331 9268 19", "currency": "GBP", "method": "SWIFT", "terms": "Net 30", "gl": "6600"},
        {"id": "V-107", "name": "Atelier Lumière SARL", "iban": "FR00 3000 6000 0112 3456 7890 189", "currency": "EUR", "method": "SEPA", "terms": "Net 30", "gl": "6600"},
    ]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_GET(self):
            body = {"invoices": booked} if self.path == "/api/invoices" else {"vendors": vendors}
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode())
            booked.append(data)
            raw = json.dumps({"ok": True, "invoice": data, "message": f"Booked {data['invoice_no']}"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    origin = f"http://127.0.0.1:{srv.server_address[1]}"
    thread = Thread(target=srv.serve_forever, daemon=True)
    thread.start()

    monkeypatch.setattr("brain.server._front_bundle", lambda: "com.google.Chrome")
    monkeypatch.setattr("executor.erp_run.refresh_browser_erp", lambda _o: None)
    monkeypatch.setattr("executor.erp_run.write_status", lambda *_a: None)

    sent: list[dict] = []

    async def fake_send(msg: dict) -> None:
        sent.append(msg)

    brain = Brain(store=SkillStore(tmp_path / "skills"), sensor_factory=lambda *_a: None, snapshot_fn=lambda _s: None)
    brain.send = fake_send  # type: ignore[method-assign]
    brain._erp_live = True
    brain._erp_origin_fn = lambda _b: origin

    async def scenario():
        await brain._check_erp_app()
        suggest = next(m for m in sent if m["type"] == "pet:suggest")
        assert suggest["workflowName"] == "Invoices → ERP"
        assert suggest["eligibleCount"] == 3  # bookable only: INV-77031 (no total) is shown in the preflight

        await brain.handle({"type": "pet:choice", "suggestionId": suggest["suggestionId"], "choice": "accept"})
        pf = next(m for m in sent if m["type"] == "run:preflight")
        assert len(pf["drafts"]) == 4
        assert any(f["rowId"] == "INV-77031" for f in pf["flagged"])

        await brain.handle({
            "type": "run:approve",
            "runId": pf["runId"],
            "draftVersion": pf["draftVersion"],
            "drafts": pf["drafts"],
            "skippedIds": [f["rowId"] for f in pf["flagged"]],
        })
        await brain.run["task"]
        progress = [m for m in sent if m["type"] == "run:progress"]
        assert len(progress) >= 3
        done = next(m for m in sent if m["type"] == "run:done")
        assert done["verified"] == 3
        assert done["skipped"] == 1

    try:
        asyncio.run(scenario())
    finally:
        srv.shutdown()
        srv.server_close()


def test_erp_check_offers_the_same_unbooked_invoices_once(tmp_path, monkeypatch):
    """Live bug: one unbookable invoice (all flagged) was offered every 1.5 s; a cancelled set came straight back."""
    from types import SimpleNamespace

    monkeypatch.setattr("brain.server._front_bundle", lambda: "com.google.Chrome")
    result = {"records": [SimpleNamespace(id="INV-77031")]}
    monkeypatch.setattr(  # drafts hold every record, flagged ones too (as prepare_erp_preflight does)
        "brain.server.prepare_erp_preflight",
        lambda _o, _s: (result["records"], [{"rowId": r.id} for r in result["records"]], [{"rowId": "INV-77031"}], {}),
    )
    sent: list[dict] = []

    async def fake_send(msg: dict) -> None:
        sent.append(msg)

    brain = Brain(store=SkillStore(tmp_path / "skills"), sensor_factory=lambda *_a: None, snapshot_fn=lambda _s: None)
    brain.send = fake_send  # type: ignore[method-assign]
    brain._erp_live = True
    brain._erp_origin_fn = lambda _b: "http://127.0.0.1:8792"

    async def poll() -> int:
        brain._erp_poll_at = 0.0
        await brain._check_erp_app()
        offers = [m for m in sent if m["type"] == "pet:suggest"]
        sent.clear()
        brain.offer, brain.watcher.busy = None, False  # the card was answered or cancelled
        return len(offers)

    async def scenario():
        assert await poll() == 0  # nothing it could book: no card
        result["records"] = [SimpleNamespace(id="INV-1")]
        assert await poll() == 1
        assert await poll() == 0  # same set again: no second card
        result["records"] = [SimpleNamespace(id="INV-1"), SimpleNamespace(id="INV-2")]
        assert await poll() == 1  # the set changed

    asyncio.run(scenario())


def test_erp_check_yields_to_an_offer_made_while_it_looked(tmp_path, monkeypatch):
    """One card at a time: the recogniser offered during the ERP check's awaits, so the ERP card stays away."""
    from types import SimpleNamespace

    brain = Brain(store=SkillStore(tmp_path / "skills"), sensor_factory=lambda *_a: None, snapshot_fn=lambda _s: None)
    sent: list[dict] = []

    async def fake_send(msg: dict) -> None:
        sent.append(msg)

    def preflight(_o, _s):
        brain.recipe.offer = {"id": "rc-1"}  # the recogniser's card arrives meanwhile
        return [SimpleNamespace(id="INV-1")], [{"rowId": "INV-1"}], [], {}

    monkeypatch.setattr("brain.server._front_bundle", lambda: "com.google.Chrome")
    monkeypatch.setattr("brain.server.prepare_erp_preflight", preflight)
    brain.send = fake_send  # type: ignore[method-assign]
    brain._erp_live = True
    brain._erp_origin_fn = lambda _b: "http://127.0.0.1:8792"
    brain._erp_poll_at = 0.0
    asyncio.run(brain._check_erp_app())
    assert not [m for m in sent if m["type"] == "pet:suggest"] and brain.offer is None


def test_a_reconnect_forgets_the_brains_own_card(tmp_path):
    """watch:state clears the pet's card; the brain's offer and preflight must go too, or the recogniser stays quiet."""
    brain = Brain(store=SkillStore(tmp_path / "skills"), sensor_factory=lambda *_a: None, snapshot_fn=lambda _s: None)
    brain.offer, brain.watcher.busy = {"suggestion_id": "sg-1", "key": "pdf|erp"}, True
    assert brain.recipe.other_busy()
    brain._forget_cards()
    assert brain.offer is None and not brain.watcher.busy and not brain.recipe.other_busy()
    brain.run = {"run_id": "run-1", "phase": "preflight"}
    brain._forget_cards()
    assert brain.run is None
    brain.run = {"run_id": "run-2", "phase": "running"}
    brain._forget_cards()
    assert brain.run is not None  # a running run is not a card: it stays


def test_erp_check_is_off_with_the_model_recogniser(tmp_path, monkeypatch):
    """Decision 2026-12-13: with PET_RECOGNISER=model only the recogniser offers the invoice workflow."""
    monkeypatch.setenv("PET_RECOGNISER", "model")
    brain = Brain(store=SkillStore(tmp_path / "skills"), snapshot_fn=lambda _s: None)
    assert brain._erp_live is False
