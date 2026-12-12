"""Writes the synthetic fixtures (fictional people).

Run: uv run python brain/tests/fixtures/make_fixtures.py

two-leads.jsonl              2 leads done by hand: Excel copy Name -> Chrome search -> pick
                             result -> Message -> send -> Excel Status=Sent
noisy.jsonl                  1 lead done by hand plus aimless browsing (no second round)
fresh-sheet-reordered.jsonl  new sheet with reordered columns, 1 lead up to the Message
                             click (compose panel open)
*.snapshot.json              the SourceSnapshot the sensor would return at that moment
"""

import json
from pathlib import Path

HERE = Path(__file__).parent
ORIGIN = "http://127.0.0.1:8790"
EXCEL = {"bundleId": "com.microsoft.Excel", "name": "Microsoft Excel", "appClass": "spreadsheet"}
CHROME = {"bundleId": "com.google.Chrome", "name": "Google Chrome", "appClass": "browser"}

LEADS = [
    ("L01", "Anna Roth", "Kessel GmbH"),
    ("L02", "David Brandt", "Solano"),
    ("L03", "Mia Schulz", "Northwind"),
    ("L04", "Jan Weber", "Kontor AG"),
    ("L05", "Tom Becker", "Brightlane"),
    ("L06", "Lena Fischer", "Halden"),
    ("L07", "Paul Wagner", "Orbit Labs"),
    ("L08", "Sara Klein", "Fjord"),
    ("L09", "Ben Hoffmann", ""),
    ("L10", "Nora Wolf", "Lumen"),
]
FRESH = [
    ("F01", "Eva Lang", "Pine & Co"),
    ("F02", "Max Vogel", "Kiln"),
    ("F03", "Ida Brenner", "Tallow"),
    ("F04", "Leo Hahn", "Quarry"),
    ("F05", "Ute Sommer", "Mistral"),
]


def email(name):
    return name.lower().replace(" ", ".") + "@example.com"


def snapshot(source_id, columns, leads, sent):
    records = []
    for i, (lid, name, company) in enumerate(leads):
        fields = {
            "LeadID": lid,
            "Name": name,
            "Company": company,
            "Email": email(name),
            "Status": "Sent" if lid in sent else "",
        }
        records.append(
            {
                "id": lid,
                "row": i + 2,
                "fields": {c: fields[c] for c in columns},
                "status": fields["Status"] or None,
            }
        )
    return {
        "sourceId": source_id,
        "revision": f"rev-{len(sent)}",
        "columns": columns,
        "records": records,
    }


class Recorder:
    def __init__(self, prefix, t0):
        self.prefix, self.t, self.n, self.events = prefix, t0, 0, []

    def ev(self, kind, app, gap=1500, **kw):
        self.n += 1
        self.t += gap
        ctx = "wb-leads" if app is EXCEL else "tab-1"
        e = {
            "id": f"{self.prefix}-{self.n}",
            "ts": self.t,
            "sessionId": "s-fixture",
            "actor": "human",
            "kind": kind,
            "app": app,
            "contextId": ctx,
        }
        e.update({k: v for k, v in kw.items() if v is not None})
        self.events.append(e)
        return e

    def lead(self, source, lid, name, company, row, full=True):
        ref = {"source_id": source, "record_id": lid, "field": "Name", "row": row}
        clip = f"clip-{lid}"
        self.ev("click", EXCEL, target={"role": "cell", "label": name, "via": "app"}, recordRef=ref)
        self.ev(
            "copy",
            EXCEL,
            key="Cmd+C",
            clipHash=clip,
            valueShape="name",
            recordRef=ref,
            target={"role": "cell", "label": name, "via": "app"},
        )
        self.ev("focus", CHROME, url=f"{ORIGIN}/")
        self.ev(
            "click",
            CHROME,
            url=f"{ORIGIN}/",
            target={
                "role": "textfield",
                "label": "Search people",
                "hints": {"testid": "search-input"},
                "via": "dom",
            },
        )
        self.ev(
            "paste",
            CHROME,
            url=f"{ORIGIN}/",
            clipHash=clip,
            valueShape="name",
            target={"role": "textfield", "label": "Search people", "via": "dom"},
        )
        self.ev(
            "key_command",
            CHROME,
            key="Enter",
            url=f"{ORIGIN}/search",
            target={"role": "textfield", "label": "Search people", "via": "dom"},
        )
        slug = name.lower().replace(" ", "-")
        self.ev(
            "click",
            CHROME,
            url=f"{ORIGIN}/search?q={slug}",
            target={
                "role": "link",
                "label": f"{name} · {company}" if company else name,
                "hints": {"testid": "result-link"},
                "via": "dom",
            },
        )
        self.ev("navigate", CHROME, url=f"{ORIGIN}/in/{slug}")
        self.ev(
            "click",
            CHROME,
            url=f"{ORIGIN}/in/{slug}",
            target={
                "role": "button",
                "label": "Message",
                "hints": {"testid": "message-button"},
                "via": "dom",
            },
        )
        if not full:
            return
        first = name.split()[0]
        text = f"Hi {first}, great to connect — curious how {company} handles outreach."
        self.ev(
            "text_commit",
            CHROME,
            gap=6000,
            url=f"{ORIGIN}/in/{slug}",
            text=text,
            valueShape="text",
            target={"role": "textfield", "label": "Write a message", "via": "dom"},
        )
        self.ev(
            "submit",
            CHROME,
            url=f"{ORIGIN}/in/{slug}",
            target={
                "role": "button",
                "label": "Send",
                "hints": {"testid": "send-button"},
                "via": "dom",
            },
        )
        self.ev(
            "outcome",
            CHROME,
            gap=400,
            url=f"{ORIGIN}/in/{slug}",
            outcome={"state": "verified", "evidence": "outgoing message in thread"},
        )
        self.ev(
            "text_commit",
            EXCEL,
            text="Sent",
            recordRef={**ref, "field": "Status"},
            target={"role": "cell", "label": "Status", "via": "app"},
        )

    def browse(self, n):
        for i, slug in enumerate(["tom-becker", "sara-klein", "nora-wolf", "paul-wagner"][:n]):
            self.ev(
                "click",
                CHROME,
                url=f"{ORIGIN}/",
                target={"role": "textfield", "label": "Search people", "via": "dom"},
            )
            self.ev(
                "text_commit",
                CHROME,
                url=f"{ORIGIN}/",
                text=slug.split("-")[0],
                target={"role": "textfield", "label": "Search people", "via": "dom"},
            )
            self.ev(
                "click",
                CHROME,
                url=f"{ORIGIN}/search",
                target={"role": "link", "label": slug.replace("-", " ").title(), "via": "dom"},
            )
            self.ev("navigate", CHROME, url=f"{ORIGIN}/in/{slug}")
            self.ev(
                "click",
                CHROME,
                url=f"{ORIGIN}/in/{slug}",
                gap=4000,
                target={"role": "tab", "label": f"Posts {i}", "via": "dom"},
            )


def write(name, events, snap):
    (HERE / f"{name}.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events)
    )
    (HERE / f"{name}.snapshot.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False))


LEADS_SRC = "excel:leads.xlsx!Leads"
COLS = ["LeadID", "Name", "Company", "Email", "Status"]

r = Recorder("tl", 1_765_500_000_000)
r.lead(LEADS_SRC, *LEADS[0], row=2)
r.ev("idle", CHROME, gap=5000)
r.lead(LEADS_SRC, *LEADS[1], row=3)
write("two-leads", r.events, snapshot(LEADS_SRC, COLS, LEADS, {"L01", "L02"}))

r = Recorder("nz", 1_765_500_000_000)
r.browse(2)
r.lead(LEADS_SRC, *LEADS[0], row=2)
r.browse(4)
write("noisy", r.events, snapshot(LEADS_SRC, COLS, LEADS, {"L01"}))

FRESH_SRC = "excel:leads-fresh-reordered.xlsx!Leads"
r = Recorder("fr", 1_765_600_000_000)
r.lead(FRESH_SRC, *FRESH[0], row=2, full=False)
write(
    "fresh-sheet-reordered",
    r.events,
    snapshot(FRESH_SRC, ["Status", "Company", "Email", "Name", "LeadID"], FRESH, set()),
)
print("fixtures written to", HERE)
