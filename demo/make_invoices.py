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
BUYER = "ACME"  # who the invoices are addressed to (us, the pet's user)
BUYER_ADDR = ["ACME", "Lindenallee 12", "50668 Köln", "Germany"]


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
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 10pt; color: #222; -webkit-print-color-adjust: exact; }
.page { position: relative; width: 210mm; min-height: 297mm; padding: 16mm 16mm 26mm; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 5px 6px; text-align: left; vertical-align: top; }
.r { text-align: right; }
.muted { color: #777; font-size: 8.5pt; }
.foot { position: absolute; left: 16mm; right: 16mm; bottom: 10mm; font-size: 7.5pt; color: #777; line-height: 1.5; }
"""


# Logos: a Lucide line icon (ISC, see THIRD_PARTY.md) on a rounded tile in the vendor's colour.
# No text inside the SVG, so the PDF text stays what the parser reads.
_ICONS = {
    "printer": '<path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><path d="M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6"/><rect x="6" y="14" width="12" height="8" rx="1"/>',
    "bird": '<path d="M16 7h.01"/><path d="M3.4 18H12a8 8 0 0 0 8-8V7a4 4 0 0 0-7.28-2.3L2 20"/><path d="m20 7 2 .5-2 .5"/><path d="M10 18v3"/><path d="M14 17.75V21"/><path d="M7 18a6 6 0 0 0 3.84-10.61"/>',
    "coffee": '<path d="M10 2v2"/><path d="M14 2v2"/><path d="M16 8a1 1 0 0 1 1 1v8a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V9a1 1 0 0 1 1-1h14a4 4 0 1 1 0 8h-1"/><path d="M6 2v2"/>',
    "lightbulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    "palette": '<circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/>',
    "camera": '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/>',
}


def logo(icon: str, bg: str, fg: str = "#ffffff", size: int = 44, radius: int = 11) -> str:
    pad = round(size * 0.24)
    inner = size - 2 * pad
    return (f'<span style="display:inline-flex;align-items:center;justify-content:center;width:{size}px;height:{size}px;'
            f'border-radius:{radius}px;background:{bg};color:{fg};flex:none">'
            f'<svg width="{inner}" height="{inner}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round">{_ICONS[icon]}</svg></span>')


LOGO_HAFENBLICK = logo("printer", "#0f5e6b")
LOGO_BLUEBIRD = logo("bird", "#2a6fb0", size=42, radius=21)
LOGO_HANSEN = logo("coffee", "#5a3a22", size=48, radius=24)
LOGO_NORDLICHT = logo("lightbulb", "#0b3d5c", fg="#ffd166", size=42, radius=8)
LOGO_THISTLE = logo("palette", "#f1ebf7", fg="#3d2b56", size=46, radius=12)
LOGO_LUMIERE = logo("camera", "#7a2e3a", size=46, radius=4)


def _items_table(inv: Invoice, style: str, heads: tuple[str, str, str, str], cls: str = "items") -> str:
    h = "".join(f"<th{' class=r' if i else ''}>{escape(x)}</th>" for i, x in enumerate(heads))
    return f"<table class={cls}><tr>{h}</tr>{_rows(inv, style)}</table>"


# --- layouts ------------------------------------------------------------------------------------

def plain_en(inv: Invoice) -> str:
    """T0028 baseline: one "Label: value" per line, now on a print shop's letterhead."""
    m = lambda n: money(n, "en_eur")  # noqa: E731
    lines = [
        f"Invoice No: {inv.no}", f"Vendor: {inv.vendor}",
        f"Date: {inv.date:%d %b %Y}", f"Due: {inv.due:%d %b %Y}",
        f"Net: {m(inv.net)}", f"VAT ({inv.vat_rate}%): {m(inv.vat)}",
        f"Total: {m(inv.total)}", f"IBAN: {inv.iban}",
    ]
    body = "".join(f"<div class=ln>{escape(ln)}</div>" for ln in lines)
    return f"""<style>{BASE_CSS}
.bar {{ position: absolute; top: 0; left: 0; right: 0; height: 6mm; background: #0f5e6b; }}
.head {{ display: flex; justify-content: space-between; align-items: center; margin-top: 4mm; }}
.brand {{ display: flex; gap: 12px; align-items: center; }}
.wm {{ font-size: 17pt; font-weight: 700; color: #0f5e6b; letter-spacing: .04em; }}
.tag {{ font-size: 8.5pt; color: #5c8a91; }}
.addr {{ text-align: right; font-size: 8.5pt; color: #555; line-height: 1.5; }}
h1 {{ font-size: 26pt; font-weight: 300; color: #0f5e6b; margin: 14mm 0 6mm; letter-spacing: .02em; }}
.grid {{ display: flex; gap: 10mm; }}
.card {{ flex: 1; background: #f1f7f8; border-radius: 6px; padding: 6mm 7mm; }}
.ln {{ margin: 3px 0; font-size: 11pt; }}
.billto {{ width: 62mm; border-left: 3px solid #0f5e6b; padding: 2mm 0 2mm 5mm; line-height: 1.6; }}
.items {{ margin-top: 10mm; }} .items th {{ border-bottom: 2px solid #0f5e6b; color: #0f5e6b; font-size: 9pt; }}
.items td {{ border-bottom: 1px solid #e3ecee; }}
.thanks {{ margin-top: 10mm; color: #0f5e6b; }}
</style>
<div class=page><div class=bar></div>
<div class=head><div class=brand>{LOGO_HAFENBLICK}<div><div class=wm>HAFENBLICK</div><div class=tag>Druck &amp; Papier · Hamburg</div></div></div>
<div class=addr>Speicherstadt 7<br>20457 Hamburg<br>+49 40 555 0170<br>hallo@hafenblick.example</div></div>
<h1>Invoice</h1>
<div class=grid><div class=card>{body}</div>
<div class=billto><span class=muted>Bill to</span><br>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div></div>
{_items_table(inv, "en_eur", ("Description", "Qty", "Unit price", "Amount"))}
<p class=thanks>Thank you for printing with us.</p>
<div class=foot>Hafenblick Druck GmbH · Speicherstadt 7 · 20457 Hamburg · HRB 123456 Hamburg · Managing director: Ole Brandt<br>
Bank: Hamburger Hafenbank · please quote the invoice number with your payment</div></div>"""


def sparksuite(inv: Invoice) -> str:
    """Adapted from sparksuite/simple-html-invoice-template (MIT): header table with "Invoice #",
    "Created", "Due"; sender and customer side by side; items with a bold total. No vendor label."""
    m = lambda n: money(n, "usd")  # noqa: E731
    fmt = lambda d: f"{MONTHS_EN[d.month - 1]} {d.day}, {d.year}"  # noqa: E731
    items = "".join(f"<tr class=item><td>{escape(d)}</td><td>{m(q * p)}</td></tr>" for d, q, p in inv.items)
    return f"""<style>{BASE_CSS}
.invoice-box {{ max-width: 800px; margin: 14mm auto 0; padding: 34px; border: 1px solid #e6edf5; border-top: 6px solid #2a6fb0;
  border-radius: 6px; font-size: 13px; line-height: 22px; font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; color: #555; }}
.invoice-box table {{ width: 100%; line-height: inherit; text-align: left; border-collapse: collapse; }}
.invoice-box table td {{ padding: 5px; vertical-align: top; }}
.invoice-box table tr td:nth-child(2) {{ text-align: right; }}
.title {{ font-size: 34px; line-height: 44px; color: #2a6fb0; font-weight: bold; }}
.title > span {{ vertical-align: middle; margin-right: 12px; }}
tr.heading td {{ background: #eef4fa; border-bottom: 1px solid #d5e3f1; font-weight: bold; color: #2a6fb0; }}
tr.item td {{ border-bottom: 1px solid #eee; }}
tr.total td:nth-child(2) {{ border-top: 2px solid #2a6fb0; font-weight: bold; color: #222; font-size: 15px; }}
.note {{ max-width: 800px; margin: 8mm auto 0; font-size: 9pt; color: #777; text-align: center; }}
</style>
<div class=page><div class="invoice-box"><table>
<tr><td colspan=2><table><tr>
  <td class=title>{LOGO_BLUEBIRD}bluebird</td>
  <td>Invoice #: {escape(inv.no)}<br>Created: {fmt(inv.date)}<br>Due: {fmt(inv.due)}</td>
</tr></table></td></tr>
<tr><td colspan=2><table><tr>
  <td>{'<br>'.join(escape(a) for a in inv.vendor_addr)}</td>
  <td>{escape(BUYER)}<br>Accounts Payable<br>ap@acme.example</td>
</tr></table></td></tr>
<tr class=heading><td>Payment Method</td><td>Terms</td></tr>
<tr><td>Bank transfer (ACH)</td><td>Net 30</td></tr>
<tr class=heading><td>Item</td><td>Price</td></tr>
{items}
<tr><td></td><td>Subtotal: {m(inv.net)}</td></tr>
<tr><td></td><td>Sales tax ({inv.vat_rate}%): {m(inv.vat)}</td></tr>
<tr class=total><td></td><td>Total: {m(inv.total)}</td></tr>
</table></div>
<p class=note>Thanks for working with Bluebird Web Studio · hello@bluebird.example · (503) 555-0142</p></div>"""


def din5008(inv: Invoice) -> str:
    """German business letter (DIN 5008 form B): return-address line above the recipient, an info
    block on the right, a line-item table and a totals block whose labels have no colon."""
    m = lambda n: money(n, "de")  # noqa: E731
    sender_line = " · ".join(inv.vendor_addr)
    return f"""<style>{BASE_CSS}
.page {{ padding: 0 20mm 30mm 25mm; }}
.lh {{ display: flex; justify-content: flex-end; align-items: center; gap: 12px; padding-top: 12mm; }}
.wm {{ font-family: Georgia, serif; font-size: 20pt; color: #5a3a22; line-height: 1; }}
.wm small {{ display: block; font-family: Helvetica, Arial, sans-serif; font-size: 7.5pt; letter-spacing: .2em; color: #a07850; margin-top: 4px; }}
.addr {{ width: 85mm; margin-top: 10mm; line-height: 1.5; }} .sender {{ font-size: 7pt; text-decoration: underline; color: #555; }}
.info {{ position: absolute; right: 20mm; top: 48mm; width: 70mm; background: #f7f1ea; border-radius: 4px; }} .info td {{ padding: 2px 6px; }}
h2 {{ margin-top: 24mm; font-size: 14pt; color: #5a3a22; }} .items th {{ border-bottom: 1px solid #5a3a22; color: #5a3a22; }}
.items td {{ border-bottom: 1px solid #eee3d6; }}
.sum {{ width: 78mm; margin-left: auto; margin-top: 6mm; }} .sum td {{ padding: 3px 6px; }}
.sum tr:last-child td {{ font-weight: bold; border-top: 1.5px solid #5a3a22; background: #f7f1ea; }}
.fold {{ position: absolute; left: 6mm; top: 105mm; width: 4mm; border-top: 1px solid #bbb; }}
.foot {{ left: 25mm; right: 20mm; border-top: 1px solid #d9c7b3; padding-top: 3mm; }}
</style>
<div class=page><div class=fold></div>
<div class=lh>{LOGO_HANSEN}<div class=wm>Hansen<small>KAFFEERÖSTEREI · KIEL</small></div></div>
<div class=addr><div class=sender>{escape(sender_line)}</div><br>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div>
<table class=info>
<tr><td>Rechnungsnummer:</td><td>{escape(inv.no)}</td></tr>
<tr><td>Rechnungsdatum:</td><td>{inv.date:%d.%m.%Y}</td></tr>
<tr><td>Fällig am:</td><td>{inv.due:%d.%m.%Y}</td></tr>
<tr><td>Kundennummer:</td><td>K-1042</td></tr>
</table>
<h2>Rechnung</h2>
<p>Sehr geehrte Damen und Herren,<br>wir berechnen Ihnen folgende Lieferung:</p>
{_items_table(inv, "de", ("Artikel", "Menge", "Einzelpreis", "Betrag"))}
<table class=sum>
<tr><td>Nettobetrag</td><td class=r>{m(inv.net)}</td></tr>
<tr><td>zzgl. {inv.vat_rate} % MwSt.</td><td class=r>{m(inv.vat)}</td></tr>
<tr><td>Gesamtbetrag</td><td class=r>{m(inv.total)}</td></tr>
</table>
<p>Bitte überweisen Sie den Betrag bis zum {inv.due:%d.%m.%Y} ohne Abzug.</p>
<p>Mit freundlichen Grüßen<br><span style="font-family:Georgia,serif;font-size:13pt;color:#5a3a22">Jens Hansen</span></p>
<div class="foot">{escape(inv.vendor)} · Sitz Kiel · HRA 4711 KI · Bank: Förde Sparkasse<br>
IBAN {escape(inv.iban)} · BIC NOLADE21KIE · USt-IdNr. DE000000000</div></div>"""


def modern_de(inv: Invoice) -> str:
    """Two-column agency style: logo top left, meta grid top right, IBAN only in the footer."""
    m = lambda n: money(n, "de")  # noqa: E731
    return f"""<style>{BASE_CSS}
.head {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 4px solid #0b3d5c; padding-bottom: 6mm; }}
.brand {{ display: flex; align-items: center; gap: 12px; }}
.logo {{ font-size: 26pt; font-weight: 800; color: #0b3d5c; letter-spacing: -1px; line-height: 1; }}
.slogan {{ font-size: 8pt; color: #4f7b95; letter-spacing: .12em; }}
.meta {{ width: auto; }} .meta td {{ padding: 2px 8px; }} .meta td:first-child {{ color: #4f7b95; }}
.cols {{ display: flex; gap: 20mm; margin: 10mm 0; }} .cols > div {{ flex: 1; line-height: 1.5; }}
.items th {{ background: #0b3d5c; color: #fff; }} .items td {{ border-bottom: 1px solid #dde6ec; }}
.items tr:nth-child(odd) td {{ background: #f4f8fa; }}
.sum {{ width: 75mm; margin-left: auto; margin-top: 5mm; }}
.sum .grand td {{ background: #0b3d5c; color: #fff; font-weight: bold; }}
.accent {{ position: absolute; right: 0; top: 0; width: 34mm; height: 4mm; background: #ffd166; }}
.foot {{ text-align: center; border-top: 1px solid #dde6ec; padding-top: 3mm; }}
</style>
<div class=page><div class=accent></div>
<div class=head><div class=brand>{LOGO_NORDLICHT}<div><div class=logo>nordlicht</div><div class=slogan>LICHTPLANUNG · LED · MONTAGE</div></div></div>
<table class=meta>
<tr><td>Rechnung Nr.</td><td>{escape(inv.no)}</td></tr>
<tr><td>Datum</td><td>{inv.date:%d.%m.%Y}</td></tr>
<tr><td>Zahlbar bis</td><td>{inv.due:%d.%m.%Y}</td></tr>
</table></div>
<div class=cols>
<div><div class=muted>Lieferant</div>{'<br>'.join(escape(a) for a in inv.vendor_addr)}</div>
<div><div class=muted>Rechnungsempfänger</div>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div>
</div>
{_items_table(inv, "de", ("Leistung", "Anzahl", "Preis", "Summe"))}
<table class=sum>
<tr><td>Zwischensumme</td><td class=r>{m(inv.net)}</td></tr>
<tr><td>USt. {inv.vat_rate} %</td><td class=r>{m(inv.vat)}</td></tr>
<tr class=grand><td>Rechnungsbetrag</td><td class=r>{m(inv.total)}</td></tr>
</table>
<p style="margin-top:12mm;color:#4f7b95">Vielen Dank für Ihren Auftrag. Bei Fragen erreichen Sie uns unter +49 381 555 0458.</p>
<div class=foot>{escape(inv.vendor)} · Am Leuchtturm 1 · 18119 Rostock · Ostsee Bank · IBAN {escape(inv.iban)}</div></div>"""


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
.page {{ padding: 0; display: flex; }}
.side {{ width: 68mm; min-height: 297mm; background: #3d2b56; color: #f1ebf7; padding: 16mm 9mm; }}
.side svg {{ margin-bottom: 4mm; }}
.lbl {{ font-size: 7.5pt; text-transform: uppercase; letter-spacing: .1em; color: #b98bd6; margin-top: 5mm; }}
.val {{ font-size: 10.5pt; white-space: nowrap; }}
.main {{ flex: 1; padding: 16mm 14mm; }}
h1 {{ font-family: Georgia, serif; font-size: 34pt; color: #3d2b56; margin: 0 0 2mm; font-weight: normal; }}
.studio {{ font-size: 9pt; letter-spacing: .14em; color: #8a6aa8; margin-bottom: 10mm; }}
.to {{ background: #f6f2fa; border-radius: 6px; padding: 4mm 5mm; margin-bottom: 8mm; line-height: 1.5; }}
.items th {{ border-bottom: 2px solid #3d2b56; color: #3d2b56; }} .items td {{ border-bottom: 1px solid #e6dff0; }}
.sig {{ margin-top: 14mm; font-family: Georgia, serif; font-style: italic; color: #3d2b56; font-size: 13pt; }}
</style>
<div class=page><div class=side>{LOGO_THISTLE}{side}</div>
<div class=main><h1>Invoice</h1><div class=studio>THISTLE &amp; FINCH · BRAND STUDIO · EDINBURGH</div>
<div class=to>To: {escape(BUYER)}<br>Lindenallee 12, 50668 Köln, Germany</div>
{_items_table(inv, "gbp", ("Description", "Qty", "Rate", "Amount"))}
<p class=muted>Thank you for your business.</p>
<div class=sig>Isla Finch</div><div class=muted>studio@thistlefinch.example · +44 131 555 0177</div></div></div>"""


def facture_fr(inv: Invoice) -> str:
    """French facture: "Facture N°", French typography (space before ':'), HT / TVA / TTC."""
    m = lambda n: money(n, "fr")  # noqa: E731
    return f"""<style>{BASE_CSS}
.top {{ display: flex; justify-content: space-between; align-items: flex-start; }}
.brand {{ display: flex; gap: 12px; align-items: center; }}
.wm {{ font-family: Georgia, serif; font-size: 18pt; color: #7a2e3a; letter-spacing: .04em; }}
.sub {{ font-size: 8pt; letter-spacing: .2em; color: #a8737b; }}
.vend {{ margin-top: 6mm; line-height: 1.5; font-size: 9pt; color: #444; }}
.client {{ background: #f6efe7; border-radius: 4px; padding: 5mm 6mm; width: 70mm; line-height: 1.5; }}
h1 {{ font-family: Georgia, serif; font-size: 22pt; color: #7a2e3a; margin: 12mm 0 2mm; font-weight: normal; }}
.dates {{ color: #555; }}
.items {{ margin-top: 8mm; }} .items th {{ border-bottom: 1px solid #7a2e3a; color: #7a2e3a; }} .items td {{ border-bottom: 1px dotted #c9b3a6; }}
.sum {{ width: 78mm; margin-left: auto; margin-top: 6mm; }} .sum tr:last-child td {{ font-weight: bold; font-size: 12pt; color: #7a2e3a; border-top: 1px solid #7a2e3a; }}
.pay {{ margin-top: 10mm; padding: 4mm 5mm; border: 1px solid #e3d3c9; border-radius: 4px; }}
</style>
<div class=page>
<div class=top>
<div><div class=brand>{LOGO_LUMIERE}<div><div class=wm>Atelier Lumière</div><div class=sub>PHOTOGRAPHIE · LYON</div></div></div>
<div class=vend><b>{escape(inv.vendor)}</b><br>{'<br>'.join(escape(a) for a in inv.vendor_addr[1:])}<br>SIRET 000 000 000 00000</div></div>
<div class=client>Client :<br>{'<br>'.join(escape(a) for a in BUYER_ADDR)}</div>
</div>
<h1>Facture N° {escape(inv.no)}</h1>
<div class=dates>Date de facture : {inv.date:%d/%m/%Y}</div>
<div class=dates>Date d'échéance : {inv.due:%d/%m/%Y}</div>
{_items_table(inv, "fr", ("Désignation", "Qté", "Prix unitaire HT", "Montant HT"))}
<table class=sum>
<tr><td>Total HT</td><td class=r>{m(inv.net)}</td></tr>
<tr><td>TVA {inv.vat_rate} %</td><td class=r>{m(inv.vat)}</td></tr>
<tr><td>Total TTC</td><td class=r>{m(inv.total)}</td></tr>
</table>
<div class=pay>Règlement par virement — IBAN : {escape(inv.iban)} — BIC : AGRIFRPP</div>
<p class=muted>Pénalités de retard : 3 fois le taux d'intérêt légal. Indemnité forfaitaire pour frais de recouvrement : 40 €.</p>
<div class=foot>Atelier Lumière SARL au capital de 5 000 € · RCS Lyon · bonjour@atelier-lumiere.example</div></div>"""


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
            page.pdf(path=str(path), format="A4", print_background=True, prefer_css_page_size=True)
            paths.append(path)
        browser.close()
    return paths


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    for path in render(target):
        print(path)
