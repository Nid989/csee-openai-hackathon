# ruff: noqa: E501
"""T0028: the mock ERP over HTTP: seed, reset, bookings and every refusal the demo relies on."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from demo.make_invoices import INVOICES

APP = Path(__file__).resolve().parents[1] / "erp"  # the Next.js app


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """`npm run dev` on a free port, with its own state file and build folder (yours on :8792 keeps running)."""
    if not (APP / "node_modules").exists():
        pytest.skip("run `npm install` in demo/erp first")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    state = tmp_path_factory.mktemp("erp") / "state.json"
    env = {**os.environ, "PORT": str(port), "ERP_STATE_FILE": str(state), "ERP_DIST_DIR": ".next-test"}
    proc = subprocess.Popen(["npm", "run", "dev"], cwd=APP, env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.STDOUT, start_new_session=True)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            try:
                urllib.request.urlopen(url + "/healthz", timeout=2)
                break
            except OSError:
                if proc.poll() is not None:
                    pytest.fail("the ERP dev server exited at start")
                time.sleep(0.5)
        else:
            pytest.fail("the ERP dev server did not come up in 2 minutes")
        yield url, state
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)


@pytest.fixture
def base(server):
    url, _ = server
    call(url, "POST", "/__reset?seed=1")
    return url


def call(base: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def booked(base: str) -> list[str]:
    return [i["invoice_no"] for i in call(base, "GET", "/api/invoices")[1]["invoices"]]


def form_of(base: str, i: int) -> dict:
    """POST /api/invoices fields for demo invoice INVOICES[i], as a careful person would type them."""
    inv = INVOICES[i]
    key = inv.iban.replace(" ", "")
    v = next(v for v in call(base, "GET", "/api/vendors")[1]["vendors"]
             if v["name"] == inv.vendor and v["iban"].replace(" ", "") == key)
    return {
        "vendor_id": v["id"], "invoice_no": inv.no, "date": inv.date.isoformat(), "due": inv.due.isoformat(),
        "description": inv.items[0][0], "currency": inv.currency, "net": str(inv.net),
        "tax_rate": str(inv.vat_rate), "vat": str(inv.vat), "total": str(inv.total or ""),
        "method": v["method"], "terms": v["terms"], "iban": inv.iban, "bic": v["bic"], "gl": v["gl"],
        "attachment": f"{i + 1:02d}-{inv.no}.pdf",
    }


def test_seed_has_invoices_01_and_03_newest_first(base):
    invs = call(base, "GET", "/api/invoices")[1]["invoices"]
    assert [(i["no"], i["invoice_no"], i["vendor_id"], i["total"]) for i in invs] == [
        ("INV-2026-00431", "RE-24817", "V-103", "999.60"),
        ("INV-2026-00430", "INV-2026-001", "V-101", "1038.28"),
    ]


def test_reset_empty_and_reseed(base):
    assert call(base, "POST", "/__reset")[1] == {"ok": True, "invoices": 0}
    assert booked(base) == []
    call(base, "POST", "/__reset?seed=1")
    assert booked(base) == ["RE-24817", "INV-2026-001"]


def test_vendors_include_both_nordlicht(base):
    vendors = call(base, "GET", "/api/vendors")[1]["vendors"]
    assert len(vendors) == 7
    assert [v["id"] for v in vendors if v["name"] == "Nordlicht GmbH"] == ["V-104", "V-105"]


def test_valid_booking_is_stored_in_the_state_file(base, server):
    form = form_of(base, 3)  # 04 Nordlicht, V-104
    form.update(net="2.480,00 €", vat="471,20", total="2,951.20")  # as copied from a German PDF
    code, j = call(base, "POST", "/api/invoices", form)
    assert code == 200 and j["ok"]
    assert j["invoice"]["no"] == "INV-2026-00432"
    assert j["message"] == "Gebucht als INV-2026-00432 · 2.951,20 € an Nordlicht GmbH."
    top = call(base, "GET", "/api/invoices")[1]["invoices"][0]
    assert (top["invoice_no"], top["vendor_id"], top["net"], top["total"]) == ("NL-2026-0458", "V-104", "2480.00", "2951.20")
    saved = json.loads(server[1].read_text())  # what a restart reads
    assert saved["invoices"][-1]["invoice_no"] == "NL-2026-0458" and saved["just_booked"] == "INV-2026-00432"


def test_remaining_demo_invoices_book(base):
    for i in (1, 3, 5):  # 02 Bluebird (ACH), 04 Nordlicht, 06 Atelier
        code, j = call(base, "POST", "/api/invoices", form_of(base, i))
        assert code == 200, j
    assert len(booked(base)) == 5


def test_duplicate_is_rejected(base):
    code, j = call(base, "POST", "/api/invoices", form_of(base, 2))  # 03 is seeded
    assert code == 409
    assert j == {"ok": False, "kind": "bad", "field": "invoice_no", "error": "Rechnung RE-24817 ist bereits gebucht. Duplikat abgelehnt."}
    assert len(booked(base)) == 2


def test_missing_total_is_refused(base):
    code, j = call(base, "POST", "/api/invoices", form_of(base, 4))  # 05 has no total
    assert code == 422 and (j["kind"], j["field"]) == ("bad", "total")
    assert "Gesamtbetrag fehlt" in j["error"]


def test_total_must_add_up(base):
    form = form_of(base, 5)
    form["total"] = "1585.00"
    code, j = call(base, "POST", "/api/invoices", form)
    assert code == 422 and j["field"] == "total" and "ergibt nicht" in j["error"]


def test_nordlicht_iban_mismatch_is_refused(base):
    form = form_of(base, 3)
    form["vendor_id"] = "V-105"  # the decoy, while the IBAN on invoice 04 is V-104's
    code, j = call(base, "POST", "/api/invoices", form)
    assert code == 422 and (j["kind"], j["field"]) == ("warn", "iban")
    assert j["error"] == "Diese IBAN passt nicht zu V-105. Prüfen Sie, von welcher Nordlicht GmbH die Rechnung stammt."


def test_ach_books_without_iban_but_sepa_does_not(base):
    form = form_of(base, 1)  # 02 Bluebird: no IBAN on the invoice
    assert form["iban"] == "" and form["method"] == "ACH"
    form["method"] = "SEPA"
    code, j = call(base, "POST", "/api/invoices", form)
    assert code == 422 and j["field"] == "iban" and "ACH als Zahlungsart" in j["error"]
    form["method"] = "ACH"
    assert call(base, "POST", "/api/invoices", form)[0] == 200


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [("vendor_id", "", "Wählen Sie einen Lieferanten aus."), ("invoice_no", " ", "Geben Sie die Rechnungsnummer des Lieferanten ein."),
     ("date", "", "Geben Sie das Rechnungsdatum ein."), ("tax_rate", "", "Wählen Sie den Steuersatz aus.")],
)
def test_required_fields(base, field, value, error):
    form = form_of(base, 5)
    form[field] = value
    code, j = call(base, "POST", "/api/invoices", form)
    assert code == 422 and j["field"] == field and j["error"] == error


def test_pages_carry_the_testids(base):
    with urllib.request.urlopen(base + "/invoices/new", timeout=5) as r:
        form = r.read().decode()
    for tid in ("erp-vendor", "erp-vendor-option-V-104", "erp-invoice-no", "erp-date", "erp-due", "erp-net",
                "erp-vat", "erp-total", "erp-book", "erp-currency", "erp-tax-rate", "erp-method", "erp-terms",
                "erp-iban", "erp-bic", "erp-customer-no", "erp-gl", "erp-description", "erp-attach"):
        assert f'data-testid="{tid}"' in form, tid
    assert 'lang="de"' in form and "Rechnung buchen" in form and "erp-reset" not in form
    with urllib.request.urlopen(base + "/invoices", timeout=5) as r:
        page = r.read().decode()
    assert page.count('data-testid="erp-invoice-row"') == 2
    assert "1.038,28 €" in page and "Eingangsrechnungen" in page


@pytest.mark.parametrize(("field", "value"), [("currency", "toString"), ("method", "constructor"), ("terms", "valueOf"), ("gl", "__proto__")])
def test_unknown_select_values_are_refused(base, field, value):
    form = form_of(base, 5)
    form[field] = value
    code, j = call(base, "POST", "/api/invoices", form)
    assert code == 422 and j["field"] == field
