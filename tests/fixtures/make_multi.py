"""Rebuild tests/fixtures/multi/*.jsonl + .snapshot.json (T0025, docs/multi-workflow.md §4).
Run from the repo root:

uv run python tests/fixtures/make_multi.py

outreach            A: leads.xlsx Name -> network search -> Message -> Send -> Status = Sent (x2)
crm                 B: leads.xlsx Name, Company, Email -> CRM form -> Save -> CRM = Added (x2)
invoices            C: invoice PDF in Preview -> InvoiceNo, Vendor, Total -> ERP form -> Book (x2)
outreach-then-crm   A x2 then B x2 on the same sheet (M2)

Hand-built with the testids and ports from the spec (CRM :8791, ERP :8792), like
tests/fixtures/make_two_posts.py. Fictional people and vendors.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

OUT = Path("tests/fixtures/multi")
SHEET = "excel:leads.xlsx!Leads"
PDFS = "pdf:demo/invoices"
EXCEL = {"bundleId": "com.microsoft.Excel", "name": "Microsoft Excel", "appClass": "spreadsheet"}
PREVIEW = {"bundleId": "com.apple.Preview", "name": "Preview", "appClass": "spreadsheet"}
CHROME = {"bundleId": "com.google.Chrome", "name": "Google Chrome", "appClass": "browser"}
NETWORK, CRM, ERP = "http://127.0.0.1:8790", "http://127.0.0.1:8791", "http://127.0.0.1:8792"

LEADS = [
    ("L01", "Anna Roth", "Kessel GmbH"),
    ("L02", "David Brandt", "Solano"),
    ("L03", "Mia Schulz", "Northwind"),
    ("L04", "Jan Weber", "Kontor AG"),
    ("L05", "Tom Becker", "Brightlane"),
    ("L06", "Lena Fischer", "Halden"),
    ("L07", "Paul Wagner", "Orbit Labs"),
    ("L08", "Sara Klein", "Fjord"),
]
INVOICES = [  # (InvoiceNo, Vendor, Total, vendor option id), as in demo/invoices
    ("INV-2026-001", "Hafenblick Druck GmbH", "EUR 1,038.28", "v-hafenblick"),
    ("RE-24817", "Kaffeerösterei Hansen KG", "999,60 €", "v-hansen"),
]


def email(name: str) -> str:
    return name.lower().replace(" ", ".") + "@example.com"


class Rec:
    def __init__(self, prefix: str, t0: int = 1765700000000) -> None:
        self.prefix, self.t, self.n, self.events = prefix, t0, 0, []

    def ev(self, kind: str, app: dict, gap: int = 1500, **kw) -> None:
        self.n += 1
        self.t += gap
        ctx = "tab-1" if app is CHROME else ("wb-leads" if app is EXCEL else PDFS)
        e = {"id": f"{self.prefix}-{self.n}", "ts": self.t, "sessionId": "s-fixture-multi",
             "actor": "human", "kind": kind, "app": app, "contextId": ctx}
        e.update({k: v for k, v in kw.items() if v is not None})
        self.events.append(e)

    # -- source side --
    def sheet_copy(self, lid: str, row: int, field: str, value: str, click: bool = True) -> str:
        ref = {"source_id": SHEET, "record_id": lid, "field": field, "row": row}
        cell = {"role": "cell", "label": value, "via": "app"}
        if click:
            self.ev("click", EXCEL, target=cell, recordRef=ref)
        clip = f"clip-{lid}-{field}"
        shape = "email" if field == "Email" else ("name" if field == "Name" else "text")
        self.ev("copy", EXCEL, key="Cmd+C", clipHash=clip, valueShape=shape, text=value,
                recordRef=ref, target=cell)
        return clip

    def sheet_write(self, lid: str, row: int, field: str, value: str) -> None:
        ref = {"source_id": SHEET, "record_id": lid, "field": field, "row": row}
        self.ev("text_commit", EXCEL, text=value, recordRef=ref,
                target={"role": "cell", "label": field, "via": "app"})

    def pdf_copy(self, inv: str, row: int, field: str, value: str) -> str:
        ref = {"source_id": PDFS, "record_id": inv, "field": field, "row": row}
        clip = f"clip-{inv}-{field}"
        self.ev("copy", PREVIEW, key="Cmd+C", clipHash=clip, valueShape="text", text=value,
                recordRef=ref, target={"role": "cell", "label": field,
                                       "hints": {"field": field}, "via": "app"})
        return clip

    # -- destination side --
    def click(self, url: str, role: str, label: str, testid: str, gap: int = 1500) -> None:
        self.ev("click", CHROME, gap=gap, url=url,
                target={"role": role, "label": label, "hints": {"testid": testid}, "via": "dom"})

    def paste(self, url: str, clip: str, label: str, testid: str) -> None:
        self.click(url, "textfield", label, testid)
        self.ev("paste", CHROME, url=url, clipHash=clip, valueShape="text",
                target={"role": "textfield", "label": label, "hints": {"testid": testid},
                        "via": "dom"})

    def submit(self, url: str, label: str, testid: str, evidence: str) -> None:
        self.ev("submit", CHROME, url=url, target={"role": "button", "label": label,
                                                    "hints": {"testid": testid}, "via": "dom"})
        self.ev("outcome", CHROME, gap=400, url=url,
                outcome={"state": "verified", "evidence": evidence})

    # -- the three workflows --
    def outreach(self, i: int) -> None:
        lid, name, company = LEADS[i]
        row = i + 2
        clip = self.sheet_copy(lid, row, "Name", name)
        self.ev("focus", CHROME, url=f"{NETWORK}/")
        self.paste(f"{NETWORK}/", clip, "Search people", "search-input")
        self.ev("key_command", CHROME, key="Enter", url=f"{NETWORK}/search",
                target={"role": "textfield", "label": "Search people", "via": "dom"})
        slug = name.lower().replace(" ", "-")
        self.click(f"{NETWORK}/search?q={slug}", "link", f"{name} · {company}", "result-link")
        self.click(f"{NETWORK}/in/{slug}", "button", "Message", "message-button")
        self.ev("text_commit", CHROME, gap=6000, url=f"{NETWORK}/in/{slug}", valueShape="text",
                text=f"Hi {name.split()[0]}, great to connect — how does {company} do outreach?",
                target={"role": "textfield", "label": "Write a message",
                        "hints": {"testid": "message-input"}, "via": "dom"})
        self.submit(f"{NETWORK}/in/{slug}", "Send", "send-button", "outgoing message in thread")
        self.sheet_write(lid, row, "Status", "Sent")

    def crm(self, i: int) -> None:
        lid, name, company = LEADS[i]
        row, url = i + 2, f"{CRM}/contacts/new"
        for field, value, label, testid in (
            ("Name", name, "Name", "crm-name"),
            ("Company", company, "Company", "crm-company"),
            ("Email", email(name), "Email", "crm-email"),
        ):
            clip = self.sheet_copy(lid, row, field, value)
            if field == "Name":
                self.ev("focus", CHROME, url=url)
            self.paste(url, clip, label, testid)
        self.click(url, "combobox", "Stage", "crm-stage")
        self.submit(url, "Save contact", "crm-save", "contact in /api/contacts")
        self.sheet_write(lid, row, "CRM", "Added")

    def invoice(self, i: int) -> None:
        inv, vendor, total, vid = INVOICES[i]
        row, url = i + 2, f"{ERP}/invoices/new"
        clip = self.pdf_copy(inv, row, "InvoiceNo", inv)
        self.ev("focus", CHROME, url=url)
        self.paste(url, clip, "Invoice no.", "erp-invoice-no")
        self.pdf_copy(inv, row, "Vendor", vendor)
        self.click(url, "combobox", "Vendor", "erp-vendor")
        self.click(url, "listitem", vendor, f"erp-vendor-option-{vid}")
        clip = self.pdf_copy(inv, row, "Total", total)
        self.paste(url, clip, "Total", "erp-total")
        self.submit(url, "Book invoice", "erp-book", "invoice in /api/invoices")


def leads_snapshot(sent: set[str], added: set[str]) -> dict:
    records = []
    for i, (lid, name, company) in enumerate(LEADS):
        status = "Sent" if lid in sent else ""
        records.append({"id": lid, "row": i + 2, "status": status or None, "fields": {
            "LeadID": lid, "Name": name, "Company": company, "Email": email(name),
            "Status": status, "CRM": "Added" if lid in added else ""}})
    return {"sourceId": SHEET, "revision": "rev-multi",
            "columns": ["LeadID", "Name", "Company", "Email", "Status", "CRM"],
            "records": records}


def invoices_snapshot() -> dict:
    from sensor.pdf import PdfSource

    return PdfSource("demo/invoices").snapshot().model_dump(by_alias=True)


def write(name: str, rec: Rec, snap: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rec.events))
    (OUT / f"{name}.snapshot.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    everyone = {lid for lid, _, _ in LEADS[:4]}  # outreach already reached L01-L04 (M3)
    r = Rec("a")
    r.outreach(0)
    r.outreach(1)
    write("outreach", r, leads_snapshot({"L01", "L02"}, set()))

    r = Rec("b")
    r.crm(0)
    r.crm(1)
    write("crm", r, leads_snapshot(everyone, {"L01", "L02"}))

    r = Rec("c")
    r.invoice(0)
    r.invoice(1)
    write("invoices", r, invoices_snapshot())

    r = Rec("ab")
    r.outreach(0)
    r.outreach(1)
    r.crm(2)
    r.crm(3)
    write("outreach-then-crm", r, leads_snapshot({"L01", "L02"}, {"L03", "L04"}))
    print(f"wrote {OUT}/")
