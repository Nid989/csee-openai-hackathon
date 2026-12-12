"""T0029: render the 6 demo invoice PDFs to demo/invoices/ (Flow C, Invoices -> ERP).

    uv run python -m demo.make_invoices [out_dir]

Every invoice has its own layout and locale, so the PDF source (sensor/pdf.py) is tested on
real-world variety, not one template:

    1  plain_en    "Label: value" per line, EUR in English format          (T0028 baseline)
    2  sparksuite  US web template, table, "$", no vendor label            (MIT, see THIRD_PARTY.md)
    3  din5008     German business letter, sender line, totals without ':'
    4  modern_de   two columns, logo header, IBAN in the footer            (duplicate name "Nordlicht GmbH")
    5  stacked_uk  labels above values, "£", NO TOTAL                       (flagged, skipped up front)
    6  facture_fr  French facture, "N°", HT/TVA/TTC, narrow-space thousands

All vendors are fictional; IBANs use check digits 00, which no real account has.
INVOICES holds the canonical values (ISO dates, Decimal amounts) for the ERP (T0028) and tests.
"""

# ruff: noqa: E501  (HTML/CSS templates)
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent / "invoices"
BUYER = "Katzbach Consulting GmbH"  # who the invoices are addressed to (us, the pet's user)
BUYER_ADDR = ["Katzbach Consulting GmbH", "Lindenallee 12", "50668 Köln", "Germany"]


@dataclass(frozen=True)
class Invoice:
    no: str
    vendor: str
    vendor_addr: list[str]
    date: date
    due: date
    items: list[tuple[str, int, Decimal]]  # description, quantity, unit price
    vat_rate: Decimal  # percent
    iban: str
    currency: str  # EUR | USD | GBP
    layout: str
    has_total: bool = True
    meta: dict = field(default_factory=dict)

    @property
    def net(self) -> Decimal:
        return sum((q * p for _, q, p in self.items), Decimal("0")).quantize(Decimal("0.01"))

    @property
    def vat(self) -> Decimal:
        return (self.net * self.vat_rate / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)

    @property
    def total(self) -> Decimal | None:
        return self.net + self.vat if self.has_total else None

    def canonical(self) -> dict:
        """The values the ERP books (and the tests expect), independent of print format."""
        return {
            "InvoiceNo": self.no, "Vendor": self.vendor, "Date": self.date.isoformat(),
            "Due": self.due.isoformat(), "Net": str(self.net), "VAT": str(self.vat),
            "Total": str(self.total) if self.total is not None else "", "IBAN": self.iban,
        }


D = Decimal
INVOICES: list[Invoice] = [
    Invoice("INV-2026-001", "Hafenblick Druck GmbH",
            ["Hafenblick Druck GmbH", "Speicherstadt 7", "20457 Hamburg"],
            date(2026, 11, 3), date(2026, 12, 3),
            [("Business cards, 500 pcs", 3, D("89.90")), ("Letterhead, 1000 sheets", 1, D("259.50")),
             ("Roll-up banner 85x200", 2, D("171.65"))],
            D(19), "DE00 2105 0170 0012 3456 78", "EUR", "plain_en"),
    Invoice("2026-0412", "Bluebird Web Studio LLC",
            ["Bluebird Web Studio LLC", "410 Harbor Lane", "Portland, OR 97204"],
            date(2026, 11, 5), date(2026, 12, 5),
            [("Website design", 1, D("300.00")), ("Hosting (3 months)", 3, D("25.00")),
             ("Domain name (1 year)", 1, D("10.00"))],
            D(8), "", "USD", "sparksuite"),
    Invoice("RE-24817", "Kaffeerösterei Hansen KG",
            ["Kaffeerösterei Hansen KG", "Hafenstraße 3", "24103 Kiel"],
            date(2026, 11, 12), date(2026, 11, 26),
            [("Espresso Bohnen 1 kg", 24, D("18.50")), ("Filterkaffee 500 g", 30, D("13.20"))],
            D(19), "DE00 2004 1111 0987 6543 21", "EUR", "din5008"),
    Invoice("NL-2026-0458", "Nordlicht GmbH",
            ["Nordlicht GmbH", "Am Leuchtturm 1", "18119 Rostock"],
            date(2026, 11, 14), date(2026, 12, 14),
            [("LED-Panel 60x60", 16, D("95.00")), ("Montage pauschal", 1, D("960.00"))],
            D(19), "DE00 1001 0010 0555 0001 11", "EUR", "modern_de"),
    Invoice("INV-77031", "Thistle & Finch Ltd",
            ["Thistle & Finch Ltd", "22 Rose Street", "Edinburgh EH2 2PR"],
            date(2026, 11, 18), date(2026, 12, 18),
            [("Brand workshop (half day)", 1, D("640.00"))],
            D(20), "GB00 NWBK 6016 1331 9268 19", "GBP", "stacked_uk", has_total=False),
    Invoice("F-2026-0093", "Atelier Lumière SARL",
            ["Atelier Lumière SARL", "8 rue des Teinturiers", "69002 Lyon"],
            date(2026, 11, 21), date(2026, 12, 21),
            [("Photographie produit (journée)", 1, D("950.00")), ("Retouche, 20 images", 20, D("15.00")),
             ("Frais de déplacement", 1, D("71.30"))],
            D(20), "FR00 3000 6000 0112 3456 7890 189", "EUR", "facture_fr"),
]


# --- number and date formats --------------------------------------------------------------------

def _group(n: Decimal, thousands: str, decimal: str) -> str:
    whole, frac = f"{n:.2f}".split(".")
    parts = []
    while len(whole) > 3:
        parts.insert(0, whole[-3:])
        whole = whole[:-3]
    parts.insert(0, whole)
    return thousands.join(parts) + decimal + frac


def money(n: Decimal, style: str) -> str:
    return {
        "en_eur": lambda: "EUR " + _group(n, ",", "."),
        "usd": lambda: "$" + _group(n, ",", "."),
        "de": lambda: _group(n, ".", ",") + " €",
        "gbp": lambda: "£" + _group(n, ",", "."),
        "fr": lambda: _group(n, "\u202f", ",") + "\u00a0€",  # narrow no-break space, like Word/LibreOffice FR
    }[style]()


MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]


def _rows(inv: Invoice, style: str) -> str:
    return "".join(
        f"<tr><td>{escape(d)}</td><td class=r>{q}</td><td class=r>{money(p, style)}</td>"
        f"<td class=r>{money(q * p, style)}</td></tr>" for d, q, p in inv.items
    )


BASE_CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 10.5pt; color: #222; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 4px 6px; text-align: left; vertical-align: top; }
.r { text-align: right; }
.muted { color: #777; font-size: 9pt; }
"""


# --- layouts ------------------------------------------------------------------------------------

def plain_en(inv: Invoice) -> str:
    """T0028 baseline: one "Label: value" per line."""
    m = lambda n: money(n, "en_eur")  # noqa: E731
    lines = [
        f"Invoice No: {inv.no}", f"Vendor: {inv.vendor}",
        f"Date: {inv.date:%d %b %Y}", f"Due: {inv.due:%d %b %Y}",
        f"Net: {m(inv.net)}", f"VAT ({inv.vat_rate}%): {m(inv.vat)}",
        f"Total: {m(inv.total)}", f"IBAN: {inv.iban}",
    ]
    body = "".join(f"<div>{escape(ln)}</div>" for ln in lines)
    return (f"<style>{BASE_CSS} div {{ margin: 3px 0; }} h1 {{ font-size: 20pt; }}</style>"
            f"<h1>Invoice</h1>{body}<p class=muted>Bill to: {escape(BUYER)}</p>")


def sparksuite(inv: Invoice) -> str:
    """Adapted from sparksuite/simple-html-invoice-template (MIT): header table with "Invoice #",
    "Created", "Due"; sender and customer side by side; items with a bold total. No vendor label."""
    m = lambda n: money(n, "usd")  # noqa: E731
    fmt = lambda d: f"{MONTHS_EN[d.month - 1]} {d.day}, {d.year}"  # noqa: E731
    items = "".join(f"<tr class=item><td>{escape(d)}</td><td>{m(q * p)}</td></tr>" for d, q, p in inv.items)
    return f"""<style>
.invoice-box {{ max-width: 800px; margin: auto; padding: 30px; border: 1px solid #eee; font-size: 14px;
  line-height: 22px; font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; color: #555; }}
.invoice-box table {{ width: 100%; line-height: inherit; text-align: left; border-collapse: collapse; }}
.invoice-box table td {{ padding: 5px; vertical-align: top; }}
.invoice-box table tr td:nth-child(2) {{ text-align: right; }}
.title {{ font-size: 36px; line-height: 40px; color: #2a6fb0; font-weight: bold; }}
tr.heading td {{ background: #eee; border-bottom: 1px solid #ddd; font-weight: bold; }}
tr.item td {{ border-bottom: 1px solid #eee; }}
tr.total td:nth-child(2) {{ border-top: 2px solid #eee; font-weight: bold; }}
</style>
<div class="invoice-box"><table>
<tr><td colspan=2><table><tr>
  <td class=title>bluebird</td>
  <td>Invoice #: {escape(inv.no)}<br>Created: {fmt(inv.date)}<br>Due: {fmt(inv.due)}</td>
</tr></table></td></tr>
<tr><td colspan=2><table><tr>
  <td>{'<br>'.join(escape(a) for a in inv.vendor_addr)}</td>
  <td>{escape(BUYER)}<br>Accounts Payable<br>ap@katzbach.example</td>
</tr></table></td></tr>
<tr class=heading><td>Payment Method</td><td>Terms</td></tr>
<tr><td>Bank transfer (ACH)</td><td>Net 30</td></tr>
<tr class=heading><td>Item</td><td>Price</td></tr>
{items}
<tr><td></td><td>Subtotal: {m(inv.net)}</td></tr>
<tr><td></td><td>Sales tax ({inv.vat_rate}%): {m(inv.vat)}</td></tr>
<tr class=total><td></td><td>Total: {m(inv.total)}</td></tr>
</table></div>"""


def din5008(inv: Invoice) -> str:
    """German business letter (DIN 5008 form B): return-address line above the recipient, an info
    block on the right, a line-item table and a totals block whose labels have no colon."""
    m = lambda n: money(n, "de")  # noqa: E731
    sender_line = " · ".join(inv.vendor_addr)
    return f"""<style>{BASE_CSS}
.addr {{ width: 85mm; margin-top: 18mm; }} .sender {{ font-size: 7.5pt; text-decoration: underline; }}
.info {{ position: absolute; right: 0; top: 18mm; width: 70mm; }} .info td {{ padding: 1px 4px; }}
h2 {{ margin-top: 22mm; font-size: 13pt; }} .items th {{ border-bottom: 1px solid #333; }}
.sum {{ width: 75mm; margin-left: auto; margin-top: 6mm; }} .sum td {{ padding: 2px 4px; }}
.sum tr:last-child td {{ font-weight: bold; border-top: 1px solid #333; }}
footer {{ margin-top: 20mm; border-top: 1px solid #aaa; padding-top: 3mm; }}
</style>
<div class=addr><div class=sender>{escape(sender_line)}</div><br>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div>
<table class=info>
<tr><td>Rechnungsnummer:</td><td>{escape(inv.no)}</td></tr>
<tr><td>Rechnungsdatum:</td><td>{inv.date:%d.%m.%Y}</td></tr>
<tr><td>Fällig am:</td><td>{inv.due:%d.%m.%Y}</td></tr>
<tr><td>Kundennummer:</td><td>K-1042</td></tr>
</table>
<h2>Rechnung</h2>
<p>Sehr geehrte Damen und Herren,<br>wir berechnen Ihnen folgende Lieferung:</p>
<table class=items><tr><th>Artikel</th><th class=r>Menge</th><th class=r>Einzelpreis</th><th class=r>Betrag</th></tr>
{_rows(inv, "de")}</table>
<table class=sum>
<tr><td>Nettobetrag</td><td class=r>{m(inv.net)}</td></tr>
<tr><td>zzgl. {inv.vat_rate} % MwSt.</td><td class=r>{m(inv.vat)}</td></tr>
<tr><td>Gesamtbetrag</td><td class=r>{m(inv.total)}</td></tr>
</table>
<p>Bitte überweisen Sie den Betrag bis zum {inv.due:%d.%m.%Y} ohne Abzug.</p>
<footer class=muted>{escape(inv.vendor)} · Sitz Kiel · HRA 4711 KI · Bank: Förde Sparkasse<br>
IBAN {escape(inv.iban)} · BIC NOLADE21KIE · USt-IdNr. DE000000000</footer>"""


def modern_de(inv: Invoice) -> str:
    """Two-column agency style: logo top left, meta grid top right, IBAN only in the footer."""
    m = lambda n: money(n, "de")  # noqa: E731
    return f"""<style>{BASE_CSS}
.head {{ display: flex; justify-content: space-between; border-bottom: 4px solid #0b3d5c; padding-bottom: 6mm; }}
.logo {{ font-size: 26pt; font-weight: 800; color: #0b3d5c; letter-spacing: -1px; }}
.meta {{ width: auto; }} .meta td {{ padding: 1px 6px; }} .cols {{ display: flex; gap: 20mm; margin: 10mm 0; }}
.items th {{ background: #0b3d5c; color: #fff; }} .items td {{ border-bottom: 1px solid #ddd; }}
.sum {{ width: 70mm; margin-left: auto; margin-top: 5mm; }}
.sum .grand td {{ background: #0b3d5c; color: #fff; font-weight: bold; }}
footer {{ position: fixed; bottom: 0; left: 0; right: 0; font-size: 8pt; color: #555; text-align: center; }}
</style>
<div class=head><div class=logo>nordlicht</div>
<table class=meta>
<tr><td>Rechnung Nr.</td><td>{escape(inv.no)}</td></tr>
<tr><td>Datum</td><td>{inv.date:%d.%m.%Y}</td></tr>
<tr><td>Zahlbar bis</td><td>{inv.due:%d.%m.%Y}</td></tr>
</table></div>
<div class=cols>
<div><div class=muted>Lieferant</div>{'<br>'.join(escape(a) for a in inv.vendor_addr)}</div>
<div><div class=muted>Rechnungsempfänger</div>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div>
</div>
<table class=items><tr><th>Leistung</th><th class=r>Anzahl</th><th class=r>Preis</th><th class=r>Summe</th></tr>
{_rows(inv, "de")}</table>
<table class=sum>
<tr><td>Zwischensumme</td><td class=r>{m(inv.net)}</td></tr>
<tr><td>USt. {inv.vat_rate} %</td><td class=r>{m(inv.vat)}</td></tr>
<tr class=grand><td>Rechnungsbetrag</td><td class=r>{m(inv.total)}</td></tr>
</table>
<footer>{escape(inv.vendor)} · Am Leuchtturm 1 · 18119 Rostock · Ostsee Bank · IBAN {escape(inv.iban)}</footer>"""


def stacked_uk(inv: Invoice) -> str:
    """UK freelancer style: a sidebar of labels with the value on the line below; no total printed
    (the flagged invoice: it is skipped before the run)."""
    m = lambda n: money(n, "gbp")  # noqa: E731
    fmt = lambda d: f"{d.day} {MONTHS_EN[d.month - 1][:3]} {d.year}"  # noqa: E731
    pairs = [("Supplier", inv.vendor), ("Invoice number", inv.no), ("Invoice date", fmt(inv.date)),
             ("Payment due", fmt(inv.due)), ("Subtotal", m(inv.net)),
             (f"VAT {inv.vat_rate}%", m(inv.vat)), ("IBAN", inv.iban)]
    side = "".join(f"<div class=lbl>{escape(k)}</div><div class=val>{escape(v)}</div>" for k, v in pairs)
    return f"""<style>{BASE_CSS}
.wrap {{ display: flex; gap: 12mm; }} .side {{ width: 62mm; background: #f3efe6; padding: 6mm; }}
.lbl {{ font-size: 8pt; text-transform: uppercase; letter-spacing: .08em; color: #8a7a5a; margin-top: 4mm; }}
.val {{ font-size: 11pt; }} h1 {{ font-family: Georgia, serif; font-size: 30pt; margin: 0 0 8mm; }}
.items th {{ border-bottom: 2px solid #222; }} .items td {{ border-bottom: 1px solid #ddd; }}
</style>
<div class=wrap><div class=side>{side}</div>
<div style="flex:1"><h1>Invoice</h1>
<p>To: {escape(BUYER)}<br>Lindenallee 12, 50668 Köln, Germany</p>
<table class=items><tr><th>Description</th><th class=r>Qty</th><th class=r>Rate</th><th class=r>Amount</th></tr>
{_rows(inv, "gbp")}</table>
<p class=muted>Thank you for your business.</p></div></div>"""


def facture_fr(inv: Invoice) -> str:
    """French facture: "Facture N°", French typography (space before ':'), HT / TVA / TTC."""
    m = lambda n: money(n, "fr")  # noqa: E731
    return f"""<style>{BASE_CSS}
h1 {{ font-size: 22pt; color: #7a2e3a; margin-bottom: 2mm; }} .top {{ display: flex; justify-content: space-between; }}
.items th {{ border-bottom: 1px solid #7a2e3a; color: #7a2e3a; }} .items td {{ border-bottom: 1px dotted #bbb; }}
.sum {{ width: 75mm; margin-left: auto; margin-top: 6mm; }} .sum tr:last-child td {{ font-weight: bold; font-size: 12pt; }}
</style>
<div class=top>
<div><b>{escape(inv.vendor)}</b><br>{'<br>'.join(escape(a) for a in inv.vendor_addr[1:])}<br>SIRET 000 000 000 00000</div>
<div>Client :<br>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div>
</div>
<h1>Facture N° {escape(inv.no)}</h1>
<div>Date de facture : {inv.date:%d/%m/%Y}</div>
<div>Date d'échéance : {inv.due:%d/%m/%Y}</div>
<br>
<table class=items><tr><th>Désignation</th><th class=r>Qté</th><th class=r>Prix unitaire HT</th><th class=r>Montant HT</th></tr>
{_rows(inv, "fr")}</table>
<table class=sum>
<tr><td>Total HT</td><td class=r>{m(inv.net)}</td></tr>
<tr><td>TVA {inv.vat_rate} %</td><td class=r>{m(inv.vat)}</td></tr>
<tr><td>Total TTC</td><td class=r>{m(inv.total)}</td></tr>
</table>
<p>Règlement par virement — IBAN : {escape(inv.iban)} — BIC : AGRIFRPP</p>
<p class=muted>Pénalités de retard : 3 fois le taux d'intérêt légal. Indemnité forfaitaire pour frais de recouvrement : 40 €.</p>"""


LAYOUTS = {f.__name__: f for f in (plain_en, sparksuite, din5008, modern_de, stacked_uk, facture_fr)}


def filename(i: int, inv: Invoice) -> str:
    return f"{i:02d}-{inv.no}.pdf"


def render(out: Path = OUT) -> list[Path]:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for i, inv in enumerate(INVOICES, 1):
            html = f"<!doctype html><html><head><meta charset=utf-8></head><body>{LAYOUTS[inv.layout](inv)}</body></html>"
            page.set_content(html)
            path = out / filename(i, inv)
            page.pdf(path=str(path), format="A4", print_background=True)
            paths.append(path)
        browser.close()
    return paths


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    for path in render(target):
        print(path)
