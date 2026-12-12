"""Synthetic, deliberately messy GTM source data for the CRM use case.

Run:  uv run python "use cases/crm/make_data.py"
Writes everything to  use cases/crm/data/  (deterministic, safe to re-run).

All companies and people are fictional. The point: a GTM person has to pull
the same ~25 accounts / ~45 contacts out of ~15 scattered sources (register
extracts, Sales Navigator, Crunchbase, agency PDFs, trade-fair scans, business
cards, notes ...) and type them into Excel / a CRM. Every source writes the
same fact differently. `_ground-truth/golden-crm.csv` is the clean answer.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import random
import re
import shutil
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

OUT = Path(__file__).parent / "data"
R = random.Random(20261212)
TODAY = date(2026, 12, 12)
USD = 1.09  # 1 EUR in USD, for Crunchbase


# --------------------------------------------------------------------------- helpers
def translit(s: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "Ae"), ("Ö", "Oe"),
                 ("Ü", "Ue"), ("é", "e"), ("è", "e"), ("ø", "o"), ("ć", "c"), ("š", "s")):
        s = s.replace(a, b)
    return s


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", translit(s).lower()).strip("-")


def li_id(seed: str) -> str:
    h = hashlib.sha256(seed.encode()).digest()
    return "ACwAA" + base64.urlsafe_b64encode(h)[:22].decode().replace("=", "")


def write(path: str, text: str, enc: str = "utf-8", nl: str = "\n") -> None:
    p = OUT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding=enc, newline="") as f:
        f.write(text.replace("\n", nl))


def write_csv(path: str, rows: list[list], delim: str = ",", enc: str = "utf-8") -> None:
    p = OUT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    csv.writer(buf, delimiter=delim, lineterminator="\r\n").writerows(rows)
    with open(p, "w", encoding=enc, newline="") as f:
        f.write(buf.getvalue())


def phone(num: str, style: int) -> str:
    """num like '40 3057 2210' (area+subscriber, no leading 0)."""
    parts = num.split(" ")
    area, rest = parts[0], "".join(parts[1:])
    return [
        f"+49 {area} {rest}",
        f"0{area} / {rest}",
        f"+49 ({area}) {rest[:3]} {rest[3:]}",
        f"0{area}-{rest}",
        f"0049{area}{rest}",
        f"({'0' + area}) {rest}",
    ][style % 6]


def eur_short(v: float, style: int) -> str:
    m = v / 1e6
    return [f"€{m:.1f}M", f"{m:.1f} Mio. €".replace(".", ","), f"EUR {int(v):,}".replace(",", "."),
            f"{int(v/1000)}k €", f"€{m:.2f} million"][style % 5]


def usd_short(v_eur: float, style: int) -> str:
    v = v_eur * USD
    return [f"${v/1e6:.1f}M", f"US$ {int(v):,}", f"{v/1e6:.2f}M USD", f"$ {int(v/1000)}K"][style % 4]


def dfmt(d: date, style: int) -> str:
    mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.month - 1]
    monde = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sept.", "Okt.", "Nov.", "Dez."][d.month - 1]
    return [d.isoformat(), f"{d.day:02d}.{d.month:02d}.{d.year}", f"{d.month}/{d.day}/{d.year}",
            f"{mon} {d.day}, {d.year}", f"{d.day}. {monde} {d.year}", f"{d.day:02d}.{d.month:02d}.{d.year % 100:02d}"][style % 6]


# --------------------------------------------------------------------------- the truth
class Co:
    def __init__(self, key, legal, brand, street, plz, city, court, reg, founded, capital, wz, industry,
                 mds, domain, emp, tel, pattern, funding=None, rev=None, score=None, country="DE",
                 old_name=None, ust=None, note=""):
        self.__dict__.update(locals())
        del self.__dict__["self"]


# funding rounds: (type, date, eur, [investors])
COS = [
    Co("hansewerk-log", "Hansewerk Logistik GmbH", "Hansewerk Logistik", "Am Baakenhafen 14", "20457", "Hamburg",
       "Amtsgericht Hamburg", "HRB 148223", date(2011, 3, 17), 250_000, "49.41", "Road freight & contract logistics",
       ["Katrin Hellwig", "Thomas Brandt"], "hansewerk-logistik.de", 180, "40 3057 2210", "first.last",
       rev=31_400_000, score=2, ust="DE 273 918 442"),
    Co("hansewerk-it", "Hansewerk GmbH", "Hansewerk IT", "Holtenauer Straße 88", "24105", "Kiel",
       "Amtsgericht Kiel", "HRB 21877", date(2004, 9, 2), 50_000, "62.02", "IT consulting",
       ["Henning Voß"], "hansewerk-kiel.de", 35, "431 8801 66", "first.last", rev=4_200_000, score=2,
       ust="DE 812 340 117", note="NAMESAKE of Hansewerk Logistik (different company, different city)"),
    Co("quellwerk", "Quellwerk GmbH", "Quellwerk", "Oranienstraße 185", "10999", "Berlin",
       "Amtsgericht Charlottenburg (Berlin)", "HRB 231455 B", date(2019, 5, 6), 105_000, "62.01", "SaaS / revenue operations",
       ["Jana Sandmann", "Mehmet Aydın"], "quellwerk.io", 62, "30 9201 4470", "first",
       funding=[("Seed", date(2021, 6, 15), 2_400_000, ["Nordstern Ventures", "Angel: M. Sjöberg"]),
                ("Series A", date(2023, 10, 4), 11_000_000, ["Kaskade Capital", "Nordstern Ventures"])],
       rev=7_800_000, score=2, ust="DE 334 701 998"),
    Co("falkenrath", "Falkenrath Analytics GmbH", "Falkenrath Analytics", "Leopoldstraße 31", "80802", "München",
       "Amtsgericht München", "HRB 267991", date(2018, 2, 21), 100_000, "63.11", "Data analytics platform",
       ["Dr. Florian Reuter"], "falkenrath-analytics.com", 48, "89 2154 9087", "f.last",
       funding=[("Series A", date(2022, 4, 12), 8_700_000, ["Isar Growth Partners", "Hallgarten Family Office"])],
       rev=6_100_000, score=2, ust="DE 299 440 316"),
    Co("marktkorb", "Marktkorb Retail AG", "Marktkorb Retail", "Hohenzollernring 72", "50672", "Köln",
       "Amtsgericht Köln", "HRB 98412", date(2009, 11, 30), 120_000, "62.01", "Retail technology (POS & e-commerce)",
       ["Sabine Ostermann (Vorstand)", "Peter Sjöberg (Vorstand)"], "marktkorb-retail.de", 210, "221 9954 30", "first.last",
       funding=[("Series A", date(2019, 3, 20), 6_000_000, ["Rheinland Kapital"]),
                ("Series B", date(2024, 9, 18), 28_000_000, ["Rheinland Kapital", "Atlantik Growth Fund", "Helvetia Tech Partners"])],
       rev=24_900_000, score=1, ust="DE 188 530 902"),
    Co("polarstern", "Polarstern Freight Solutions GmbH & Co. KG", "Polarstern Freight", "Überseetor 5", "28217", "Bremen",
       "Amtsgericht Bremen", "HRA 31502", date(1998, 7, 1), 1_000_000, "52.29", "Freight forwarding",
       ["Polarstern Verwaltungs GmbH (Komplementärin), vertr. d. Joachim Wendt"], "polarstern-freight.de", 420, "421 3399 0", "first.last",
       rev=88_000_000, score=1, ust="DE 114 220 733"),
    Co("fennel", "Fennel & Quart Software GmbH", "Fennel & Quart", "Karl-Heine-Straße 99", "04229", "Leipzig",
       "Amtsgericht Leipzig", "HRB 38219", date(2023, 1, 9), 25_000, "62.01", "Developer tools",
       ["Tobias Fennel", "Rahel Quart"], "fennelquart.dev", 14, "341 5019 228", "first",
       funding=[("Pre-Seed", date(2025, 2, 11), 1_200_000, ["Sachsen Seed Fonds"])], score=3, ust="DE 360 118 245"),
    Co("emscher", "Emscher Energie GmbH", "Emscher Energie", "Kaiserswerther Straße 190", "40474", "Düsseldorf",
       "Amtsgericht Düsseldorf", "HRB 77123", date(2007, 4, 12), 500_000, "35.14", "Energy management & trading",
       ["Ulrich Maaßen", "Dagmar Tiedemann"], "emscher-energie.de", 95, "211 4402 175", "f.last",
       rev=52_000_000, score=1, ust="DE 207 664 018"),
    Co("marlowe", "Marlowe Health Technologies GmbH", "Marlowe Health", "Mainzer Landstraße 50", "60325", "Frankfurt am Main",
       "Amtsgericht Frankfurt am Main", "HRB 119874", date(2020, 8, 25), 112_500, "62.01", "Digital health / hospital software",
       ["Dr. Annika Marlowe", "Stefan Gerlach"], "marlowe-health.com", 71, "69 7305 4410", "first.last",
       funding=[("Seed", date(2021, 11, 9), 3_000_000, ["Medvest Capital"]),
                ("Series A", date(2024, 5, 14), 15_000_000, ["Medvest Capital", "Kaskade Capital", "Hessen Innovationsfonds"])],
       rev=5_900_000, score=2, ust="DE 321 009 874"),
    Co("hopfenstein", "Hopfenstein Brauhaus Holding GmbH", "Hopfenstein Brauerei", "Obere Sandstraße 22", "96049", "Bamberg",
       "Amtsgericht Bamberg", "HRB 6290", date(1989, 6, 14), 800_000, "11.05", "Brewing & beverage distribution",
       ["Gerhard Hopfenstein", "Marlene Hopfenstein-Kraus"], "hopfenstein-bier.de", 140, "951 2008 40", "first.last",
       rev=19_700_000, score=2, ust="DE 133 705 561"),
    Co("zeltner", "Zeltner Maschinenbau GmbH", "Zeltner", "Plochinger Straße 120", "73730", "Esslingen am Neckar",
       "Amtsgericht Stuttgart", "HRB 211660", date(1972, 10, 3), 2_000_000, "28.41", "Machine tools",
       ["Dr.-Ing. Werner Zeltner", "Christiane Zeltner-Maier", "Bernd Haas"], "zeltner-maschinenbau.de", 560, "711 3190 0", "first.last",
       rev=96_500_000, score=1, ust="DE 147 882 310"),
    Co("pixelmoor", "Pixelmoor Games Studio GmbH", "Pixelmoor", "Große Elbstraße 61", "22767", "Hamburg",
       "Amtsgericht Hamburg", "HRB 171044", date(2021, 3, 1), 30_000, "58.21", "Video game development",
       ["Lukas Brandstetter"], "pixelmoor.games", 22, "40 8808 1137", "first",
       funding=[("Seed", date(2024, 1, 23), 2_100_000, ["Games Nord Invest", "Angel: S. Ostermann"])], score=3, ust="DE 355 920 117"),
    Co("sonnhalde", "Sonnhalde Solar Montage GmbH", "Sonnhalde Solar", "Merzhauser Straße 118", "79100", "Freiburg im Breisgau",
       "Amtsgericht Freiburg i.Br.", "HRB 704882", date(2012, 5, 8), 100_000, "43.21", "Solar installation",
       ["Ines Sonnhalde"], "sonnhalde-solar.de", 85, "761 2970 52", "first.last", rev=11_300_000, score=2, ust="DE 238 119 640"),
    Co("quirin", "Quirin Capital Partners GmbH", "Quirin Capital", "Maximilianstraße 35", "80539", "München",
       "Amtsgericht München", "HRB 188320", date(2013, 1, 15), 150_000, "64.30", "Venture capital / asset management",
       ["Raphael Quirin", "Dr. Elena Brandt-Wolf"], "quirin-capital.de", 28, "89 2606 330", "f.last", score=1, ust="DE 291 773 004"),
    Co("waldeck", "Waldeck Pharma Vertriebs GmbH", "Waldeck Pharma", "Podbielskistraße 164", "30177", "Hannover",
       "Amtsgericht Hannover", "HRB 56911", date(2001, 2, 19), 300_000, "46.46", "Pharma wholesale",
       ["Dr. Matthias Waldeck", "Silke Brüning"], "waldeck-pharma.de", 130, "511 9021 88", "first.last",
       rev=44_000_000, score=2, ust="DE 117 305 884"),
    Co("vektor", "Vektor Mobility GmbH", "Vektor", "Revaler Straße 99", "10245", "Berlin",
       "Amtsgericht Charlottenburg (Berlin)", "HRB 199740 B", date(2018, 9, 10), 87_000, "30.91", "E-scooter / micromobility",
       ["Nils Vektorov", "Carla Jensen"], "vektor-mobility.com", 190, "30 5557 2300", "first",
       funding=[("Seed", date(2019, 2, 5), 4_000_000, ["Kaskade Capital"]),
                ("Series A", date(2021, 5, 18), 19_000_000, ["Kaskade Capital", "Urban Move Fund"]),
                ("Series B", date(2023, 3, 28), 40_000_000, ["Urban Move Fund", "Atlantik Growth Fund"])],
       rev=22_000_000, score=5, ust="DE 304 556 221", note="credit report: payment delays, going-concern warning"),
    Co("gruenewald", "Grünewald Bau & Projekt GmbH", "Grünewald Bau", "Königsbrücker Straße 74", "01099", "Dresden",
       "Amtsgericht Dresden", "HRB 12044", date(1994, 12, 5), 1_500_000, "41.20", "Construction & project management",
       ["Frank Grünewald", "Heike Ulbricht"], "gruenewald-bau.de", 300, "351 8112 0", "first.last",
       rev=61_000_000, score=2, ust="DE 140 228 773"),
    Co("enzian", "Enzian Consulting GmbH", "Enzian", "Mariahilfer Straße 47/3", "1060", "Wien",
       "Handelsgericht Wien", "FN 512349 k", date(2016, 6, 20), 35_000, "70.22", "Management consulting",
       ["Mag. Stefanie Pichler"], "enzian-consulting.at", 18, "1 5120 7733", "first.last", country="AT", score=2,
       ust="ATU 7430 2218", note="Austrian: NOT in OpenRegister (German register only)"),
    Co("limmat", "Limmat Robotics AG", "Limmat Robotics", "Hardturmstrasse 161", "8005", "Zürich",
       "Handelsregister Kanton Zürich", "CHE-142.667.903", date(2020, 4, 6), 100_000, "28.99", "Warehouse robotics",
       ["Dr. Reto Ammann", "Priska Gut"], "limmat-robotics.ch", 40, "44 5170 920", "first.last", country="CH",
       funding=[("Series A", date(2025, 6, 24), 11_200_000, ["Helvetia Tech Partners", "ETH Spin-off Fonds"])],
       score=2, ust="CHE-142.667.903 MWST", note="Swiss: NOT in OpenRegister"),
    Co("kolibri", "Kolibri Payments GmbH", "Kolibri Pay", "Torstraße 1", "10119", "Berlin",
       "Amtsgericht Charlottenburg (Berlin)", "HRB 245118 B", date(2020, 1, 28), 63_000, "66.19", "Payments / fintech",
       ["Yasmin Kaya", "Oliver Strehl"], "kolibri-pay.com", 85, "30 2275 6130", "first",
       funding=[("Seed", date(2021, 9, 7), 3_500_000, ["Kaskade Capital"]),
                ("Series A", date(2024, 2, 27), 18_000_000, ["Atlantik Growth Fund", "Kaskade Capital"])],
       rev=9_400_000, score=2, ust="DE 327 441 905"),
    Co("eisvogel", "Eisvogel Insights UG (haftungsbeschränkt)", "Eisvogel Insights", "Hafenweg 26", "48155", "Münster",
       "Amtsgericht Münster", "HRB 21540", date(2024, 3, 14), 1_000, "73.20", "Market research",
       ["Leonie Brockmann"], "eisvogel-insights.de", 6, "251 9970 41", "first", score=4, ust="DE 366 208 119"),
    Co("moselrhein", "Mosel & Rhein Weinhandel GmbH", "Mosel & Rhein", "Fleischstraße 12", "54290", "Trier",
       "Amtsgericht Wittlich", "HRB 41027", date(1991, 8, 22), 200_000, "46.34", "Wine wholesale",
       ["Philipp Kessler"], "mosel-rhein-wein.de", 45, "651 4417 0", "first.last", rev=8_600_000, score=2, ust="DE 169 330 481"),
    Co("indigo", "Indigo Bridge Software GmbH", "Indigo Bridge", "Kaiserstraße 201", "76133", "Karlsruhe",
       "Amtsgericht Mannheim", "HRB 745612", date(2022, 7, 11), 25_000, "62.01", "Integration middleware",
       ["Maximilian Dörr", "Svenja Rapp"], "indigo-bridge.io", 30, "721 4040 118", "first",
       funding=[("Seed", date(2024, 11, 5), 3_500_000, ["Technologiefonds Baden", "Angel: P. Kessler"])],
       old_name="Indigo Systems GmbH", score=3, ust="DE 351 076 229", note="renamed 2025 (Umfirmierung)"),
]
CO = {c.key: c for c in COS}
FAIR_DECOYS = [  # companies that only appear as noise in market report / fair list
    ("Dreiklang Telematik GmbH", "Augsburg", "Fleet telematics"), ("Wattwurm Energy UG", "Husum", "Energy storage"),
    ("Ostseekai Spedition GmbH", "Rostock", "Freight"), ("Papillon Packaging AG", "Basel", "Packaging"),
    ("Hanseatic Route Planning GmbH", "Hamburg", "Routing software"), ("Bergmann & Söhne Lager GmbH", "Dortmund", "Warehousing"),
]

# people: id, first, last, title (as on Sales Navigator), company key, location, extra
# title_de is what the company website / business card says
P = [
    ("C001", "Katrin", "Hellwig", "Geschäftsführerin", "Managing Director", "hansewerk-log", "Hamburg", {}),
    ("C002", "Thomas", "Brandt", "Geschäftsführer Vertrieb", "Managing Director Sales", "hansewerk-log", "Hamburg", {}),
    ("C003", "Svea", "Lorenzen", "Leiterin IT & Digitalisierung", "Head of IT & Digitalization", "hansewerk-log", "Hamburg", {}),
    ("C004", "Henning", "Voß", "Geschäftsführer", "Managing Director", "hansewerk-it", "Kiel", {}),
    ("C005", "Jana", "Sandmann", "CEO & Co-Founder", "CEO & Co-Founder", "quellwerk", "Berlin", {}),
    ("C006", "Mehmet", "Aydın", "CTO & Co-Founder", "CTO & Co-Founder", "quellwerk", "Berlin", {}),
    ("C007", "Jens", "Albrecht", "Head of Sales", "Head of Sales", "quellwerk", "Berlin", {"namesake": True}),
    ("C008", "Jens", "Albrecht", "VP Customer Success", "VP Customer Success", "falkenrath", "München", {"namesake": True}),
    ("C009", "Florian", "Reuter", "Founder & CEO", "Founder & CEO", "falkenrath", "München", {"dr": True}),
    ("C010", "Alina", "Petrova", "Director Revenue Operations", "Director Revenue Operations", "falkenrath", "München", {}),
    ("C011", "Sabine", "Ostermann", "Vorständin / CEO", "Vorstand (CEO)", "marktkorb", "Köln", {}),
    ("C012", "Peter", "Sjöberg", "CFO", "Vorstand (CFO)", "marktkorb", "Köln", {}),
    ("C013", "Miriam", "Voigt", "Head of Procurement", "Head of Procurement", "marktkorb", "Köln", {"namesake": True}),
    ("C014", "Miriam", "Voigt", "Teamleiterin Disposition", "Teamleiterin Disposition", "polarstern", "Bremen", {"namesake": True}),
    ("C015", "Joachim", "Wendt", "Geschäftsführer", "Geschäftsführer", "polarstern", "Bremen", {}),
    ("C016", "Tobias", "Fennel", "Co-Founder / CEO", "Co-Founder / CEO", "fennel", "Leipzig", {}),
    ("C017", "Rahel", "Quart", "Co-Founder / CTO", "Co-Founder / CTO", "fennel", "Leipzig", {}),
    ("C018", "Ulrich", "Maaßen", "Geschäftsführer", "Geschäftsführer", "emscher", "Düsseldorf", {}),
    ("C019", "Dagmar", "Tiedemann", "Leiterin Vertrieb Geschäftskunden", "Leiterin Vertrieb Geschäftskunden", "emscher", "Düsseldorf", {}),
    ("C020", "Annika", "Marlowe", "Co-Founder & CEO", "CEO", "marlowe", "Frankfurt am Main", {"dr": True}),
    ("C021", "Stefan", "Gerlach", "COO", "COO", "marlowe", "Frankfurt am Main", {}),
    ("C022", "Gerhard", "Hopfenstein", "Geschäftsführender Gesellschafter", "Geschäftsführer", "hopfenstein", "Bamberg", {}),
    ("C023", "Marlene", "Hopfenstein-Kraus", "Leitung Marketing & Vertrieb", "Leitung Marketing & Vertrieb", "hopfenstein", "Bamberg", {}),
    ("C024", "Werner", "Zeltner", "Geschäftsführer", "Geschäftsführer", "zeltner", "Esslingen am Neckar", {"dr": True}),
    ("C025", "Bernd", "Haas", "Leiter Einkauf", "Leiter Einkauf / Supply Chain", "zeltner", "Esslingen am Neckar", {}),
    ("C026", "Lukas", "Brandstetter", "Founder & Managing Director", "Geschäftsführer", "pixelmoor", "Hamburg", {}),
    ("C027", "Ines", "Sonnhalde", "Inhaberin / Geschäftsführerin", "Geschäftsführerin", "sonnhalde", "Freiburg im Breisgau", {}),
    ("C028", "Raphael", "Quirin", "Managing Partner", "Managing Partner", "quirin", "München", {}),
    ("C029", "Elena", "Brandt-Wolf", "Partner", "Partner", "quirin", "München", {"dr": True}),
    ("C030", "Matthias", "Waldeck", "Geschäftsführer", "Geschäftsführer", "waldeck", "Hannover", {"dr": True}),
    ("C031", "Silke", "Brüning", "Prokuristin, Leitung Finanzen", "Prokuristin / Leitung Finanzen", "waldeck", "Hannover", {}),
    ("C032", "Nils", "Vektorov", "Co-Founder & CEO", "CEO", "vektor", "Berlin", {}),
    ("C033", "Carla", "Jensen", "Chief Commercial Officer", "CCO", "vektor", "Berlin", {}),
    ("C034", "Frank", "Grünewald", "Geschäftsführer", "Geschäftsführer", "gruenewald", "Dresden", {}),
    ("C035", "Heike", "Ulbricht", "Kaufmännische Leiterin", "Kaufmännische Leitung", "gruenewald", "Dresden", {}),
    ("C036", "Stefanie", "Pichler", "Managing Partner", "Geschäftsführerin", "enzian", "Wien", {"mag": True}),
    ("C037", "Reto", "Ammann", "CEO", "CEO", "limmat", "Zürich", {"dr": True}),
    ("C038", "Priska", "Gut", "Head of Business Development", "Head of Business Development", "limmat", "Zürich", {}),
    ("C039", "Yasmin", "Kaya", "Co-Founder & CEO", "CEO", "kolibri", "Berlin", {}),
    ("C040", "Oliver", "Strehl", "VP Sales EMEA", "VP Sales EMEA", "kolibri", "Berlin", {}),
    ("C041", "Leonie", "Brockmann", "Gründerin", "Geschäftsführerin", "eisvogel", "Münster", {}),
    ("C042", "Philipp", "Kessler", "Geschäftsführer", "Geschäftsführer", "moselrhein", "Trier", {}),
    ("C043", "Maximilian", "Dörr", "Founder & CEO", "CEO", "indigo", "Karlsruhe", {}),
    ("C044", "Svenja", "Rapp", "Head of Partnerships", "Head of Partnerships", "indigo", "Karlsruhe", {}),
    ("C045", "Tarek", "Haddad", "Senior Account Executive", "Senior Account Executive", "quellwerk", "Berlin", {"jobchange": True}),
]
PERSONS = []
for pid, first, last, t_en, t_de, ck, loc, ex in P:
    c = CO[ck]
    pat = c.pattern
    local = {"first.last": f"{first}.{last}", "f.last": f"{first[0]}.{last}", "first": first,
             "firstlast": f"{first}{last}"}[pat]
    email = translit(local).lower().replace(" ", "").replace("'", "") + "@" + c.domain
    n = int(hashlib.md5(pid.encode()).hexdigest(), 16)
    ext = c.tel.split(" ")
    direct = f"{ext[0]} {''.join(ext[1:])}{(n % 90) + 10}"
    PERSONS.append(dict(id=pid, first=first, last=last, title_li=t_en, title_site=t_de, co=c, loc=loc,
                        email=email, phone=direct, n=n, **ex))
PBY = {p["id"]: p for p in PERSONS}


def full(p, style=0):
    pre = "Dr. " if p.get("dr") else ("Mag. " if p.get("mag") else "")
    return [f"{p['first']} {p['last']}", f"{pre}{p['first']} {p['last']}", f"{p['last']}, {p['first']}",
            f"{p['first'][0]}. {p['last']}", f"{p['first']} {p['last']}".upper()][style % 5]


# =========================================================================== 1. OpenRegister
def openregister():
    # --- (a) pasted blocks from the web UI: messy German text, 9 companies
    blocks = []
    pick = ["hansewerk-log", "hansewerk-it", "quellwerk", "falkenrath", "marktkorb", "polarstern", "emscher", "zeltner", "indigo"]
    for i, k in enumerate(pick):
        c = CO[k]
        style = i % 3
        name = c.legal
        if k == "indigo":
            name = "Indigo Bridge Software GmbH  (früher: Indigo Systems GmbH)"
        lines = []
        if style == 0:
            lines += [f"{name}", f"{c.court} · {c.reg}", f"Sitz: {c.city}", f"Geschäftsanschrift: {c.street}, {c.plz} {c.city}",
                      f"Gegenstand: {c.industry} – Erbringung von Dienstleistungen und Handel (Auszug)",
                      f"Stammkapital: {c.capital:,.2f} EUR".replace(",", "X").replace(".", ",").replace("X", "."),
                      f"Gründung/Eintragung: {dfmt(c.founded, 1)}", "Vertretung:"]
            lines += [f"   - {m}, einzelvertretungsberechtigt" for m in c.mds]
            lines += ["Letzte Änderung: " + dfmt(TODAY - timedelta(days=R.randint(30, 600)), 1), "Status: aktiv"]
        elif style == 1:
            lines += [f"FIRMA: {name.upper()}", f"REGISTER: {c.reg}   GERICHT: {c.court}",
                      f"ADRESSE: {c.street} / {c.plz} {c.city}", f"KAPITAL: EUR {c.capital}",
                      f"WZ-CODE: {c.wz} ({c.industry})", "ORGANE: " + " | ".join(c.mds),
                      f"USt-ID: {c.ust}", "(keine Insolvenzbekanntmachung)"]
        else:
            lines += [f"{c.reg} - {name}", f"{c.street}", f"{c.plz} {c.city}", "",
                      f"Rechtsform: {'AG' if 'AG' in c.legal else 'GmbH & Co. KG' if 'KG' in c.legal else 'GmbH'}",
                      f"Gegründet {c.founded.year}", f"Geschäftsführung: {', '.join(c.mds)}",
                      f"Anmerkung: Zweigniederlassung?  ja/nein unklar -> nachfragen" if k == "polarstern" else ""]
        blocks.append("\n".join(x for x in lines if x is not None))
    txt = ("# OpenRegister – meine Notizen (aus Browser kopiert, Dez 2026)\n# TODO: Gesellschafterliste fehlt noch bei den meisten\n\n"
           + "\n\n-----\n\n".join(blocks)
           + "\n\n-----\n\nNicht gefunden: Enzian Consulting (AT), Limmat Robotics (CH) -> kein DE-Register!\n"
             "Quellwerk: HRB-Nr. mit 'B' wichtig sonst falsches Gericht\n")
    write("openregister/handelsregister-auszuege.txt", txt)

    # --- (b) raw API dumps, different shapes per file
    def api(c, v):
        base = {"id": "DE-" + hashlib.md5(c.reg.encode()).hexdigest()[:10].upper(),
                "name": c.legal, "legal_form": "UG (haftungsbeschränkt)" if "UG" in c.legal else
                ("AG" if c.legal.endswith("AG") else "GmbH & Co. KG" if "KG" in c.legal else "GmbH"),
                "register": {"court": c.court, "type": c.reg.split()[0], "number": " ".join(c.reg.split()[1:])},
                "address": {"street": c.street, "postal_code": c.plz, "city": c.city, "country": "DE"},
                "capital": {"amount": c.capital, "currency": "EUR"},
                "incorporated": c.founded.isoformat(), "status": "active", "nace": c.wz,
                "officers": [{"name": m.split(" (")[0], "role": "Geschäftsführer" if "AG" not in c.legal else "Vorstand",
                              "since": (c.founded + timedelta(days=R.randint(0, 2500))).isoformat()} for m in c.mds],
                "retrieved_at": "2026-12-04T09:" + f"{R.randint(0, 59):02d}:00Z"}
        if v == 1:
            base["officers"][0]["since"] = None
            base["_note"] = "partial: shareholders require paid extract"
        if v == 2:
            base = {"result": {"company": base}, "meta": {"credits_used": 2, "api": "v1"}}
        return base
    for i, k in enumerate(["quellwerk", "falkenrath", "marktkorb", "marlowe", "kolibri", "vektor", "pixelmoor", "gruenewald"]):
        write(f"openregister/api-dumps/{slug(CO[k].legal)}.json", json.dumps(api(CO[k], i % 3), indent=2 if i % 2 else None,
                                                                              ensure_ascii=bool(i % 2)))


# =========================================================================== 2. Sales Navigator
def sales_navigator():
    # --- (a) saved leads export (semicolon, BOM, quotes, mixed headers/languages)
    hdr = ["First Name", "Last Name", "Title", "Company", "Geography", "Lead status", "Notes", "Profile URL", "Degree", "Saved on"]
    rows = [hdr]
    stat = ["New", "Contacted", "Replied", "Saved", "Saved", "New"]
    for p in PERSONS[:]:
        c = p["co"]
        comp = c.brand if p["n"] % 3 else c.legal
        if c.key == "indigo":
            comp = "Indigo Systems"  # stale name
        if c.key == "polarstern":
            comp = "Polarstern Freight"
        title = p["title_li"]
        first, last = p["first"], p["last"]
        if p["n"] % 11 == 0:
            first, last = translit(first), translit(last)
        if p.get("dr") and p["n"] % 2:
            first = "Dr. " + first
        geo = f"{p['loc']}, Germany" if c.country == "DE" else f"{p['loc']}, {'Austria' if c.country == 'AT' else 'Switzerland'}"
        if p["n"] % 4 == 0:
            geo = f"Greater {p['loc'].split(' ')[0]} Area"
        note = ""
        if p["id"] in ("C007",):
            note = "NOT the Jens Albrecht from Falkenrath! check company"
        elif p["id"] == "C013":
            note = "other Miriam Voigt is Polarstern Freight (Bremen)"
        elif p["id"] == "C045":
            note = "left Quellwerk Oct 2026?? new role unknown"
        elif p["n"] % 5 == 0:
            note = R.choice(["met at Logistik Summit Nord", "intro via Quirin", "opened mail 3x", "wants demo Q1",
                             "CFO decides budget", "Termin Jan?", "no reply since Nov"])
        rows.append([first, last, title, comp, geo, R.choice(stat), note,
                     f"https://www.linkedin.com/sales/lead/{li_id(p['id'])},NAME_SEARCH",
                     R.choice(["1st", "2nd", "2nd", "3rd"]), dfmt(TODAY - timedelta(days=R.randint(2, 90)), p["n"] % 3)])
    # duplicates + weird rows
    rows.append(["Jana", "Sandmann", "CEO", "Quellwerk GmbH", "Berlin, Germany", "Saved", "dupe?", f"https://www.linkedin.com/sales/lead/{li_id('C005')},NAME_SEARCH", "2nd", "03.12.2026"])
    rows.append(["", "", "", "", "", "", "", "", "", ""])
    rows.append(["Export generated by Sales Navigator 2026-12-03 – 47 of 250 leads (free tier limit)", "", "", "", "", "", "", "", "", ""])
    write_csv("sales-navigator/saved-leads-export-2026-12-03.csv", rows, delim=";", enc="utf-8-sig")

    # --- (b) raw copy/paste from the Sales Navigator lead list UI
    out = ["Lead lists > Q4 DACH outreach (31)\n"]
    for p in R.sample(PERSONS, 14):
        c = p["co"]
        deg = R.choice(["1st", "2nd", "3rd"])
        out.append(f"{full(p, 1)}\n· {deg}\n{p['title_li']} at {c.brand}\n{p['loc']}, {'Germany' if c.country == 'DE' else 'Austria' if c.country == 'AT' else 'Switzerland'}\n"
                   f"{R.choice(['Saved', 'Messaged', 'Viewed'])} · {R.randint(1, 40)} {R.choice(['days', 'days', 'weeks'])} ago\n"
                   f"{R.choice(['3 shared connections', '1 shared connection', 'Posted on LinkedIn 2w ago', 'Changed jobs 4 months ago', ''])}\n"
                   f"{R.choice(['Message', 'Save', '...'])}\n")
    write("sales-navigator/lead-list-copy-paste.txt", "\n".join(out))

    # --- (c) account list (German UI)
    rows = [["Konto", "Branche", "Mitarbeiter (LinkedIn)", "Hauptsitz", "Wachstum 12 Mon.", "Entscheider gespeichert", "Website"]]
    for c in COS:
        rng = next(r for lim, r in [(10, "2-10"), (50, "11-50"), (200, "51-200"), (500, "201-500"), (1000, "501-1.000")] if c.emp <= lim)
        rows.append([c.brand, c.industry.split(" /")[0].split(" &")[0], rng, f"{c.city}, {'Deutschland' if c.country == 'DE' else 'Österreich' if c.country == 'AT' else 'Schweiz'}",
                     f"{R.choice(['+', '+', '-'])}{R.randint(1, 34)} %".replace(".", ","), len([p for p in PERSONS if p['co'] is c]), c.domain if R.random() > .3 else ""])
    write_csv("sales-navigator/account-list-dach-q4.csv", rows, delim=";", enc="cp1252" if False else "utf-8-sig")


# =========================================================================== 3. Crunchbase
def crunchbase():
    hdr = ["Organization Name", "Organization Name URL", "Industries", "Headquarters Location", "Description", "Founded Date",
           "Number of Employees", "Total Funding Amount", "Last Funding Type", "Last Funding Date", "Top 5 Investors", "Website", "Operating Status"]
    rows = [hdr]
    ords = {"Pre-Seed": 0, "Seed": 1, "Series A": 2, "Series B": 3}
    for c in COS:
        if not c.funding and c.rev is None or (not c.funding and R.random() < .55):
            continue
        tot = sum(f[2] for f in c.funding or [])
        last = c.funding[-1] if c.funding else None
        emp = next(r for lim, r in [(10, "1-10"), (50, "11-50"), (100, "51-100"), (250, "101-250"), (500, "251-500"), (1000, "501-1000")] if c.emp <= lim)
        rows.append([c.brand if R.random() > .3 else c.legal.replace(" GmbH", ""), f"https://www.crunchbase.com/organization/{slug(c.brand)}",
                     c.industry.replace(" & ", ", ").replace(" / ", ", "), f"{c.city}, {'Berlin, ' if False else ''}{'Germany' if c.country == 'DE' else 'Austria' if c.country == 'AT' else 'Switzerland'}",
                     f"{c.brand} provides {c.industry.lower()} solutions to mid-market and enterprise customers in the DACH region.",
                     dfmt(c.founded, R.choice([0, 3])), emp,
                     usd_short(tot, R.randint(0, 3)) if tot else "", last[0] if last else "", dfmt(last[1], R.choice([0, 3])) if last else "",
                     ", ".join(last[3][:5]) if last else "", f"https://{c.domain}" if R.random() > .25 else c.domain,
                     "Active" if c.key != "vektor" else "Active"])
    write_csv("crunchbase/organizations-export.csv", rows)

    rows = [["Organization", "Funding Type", "Announced Date", "Money Raised", "Money Raised Currency", "Money Raised (in USD)", "Lead Investors", "# Investors"]]
    for c in COS:
        for f in c.funding or []:
            if R.random() < .12:
                continue
            curr = "CHF" if c.country == "CH" else "EUR"
            amt = f[2] * (0.94 if curr == "CHF" else 1)
            rows.append([c.brand, f[0], dfmt(f[1], R.choice([0, 1, 2])), f"{amt:,.0f}", curr, f"{f[2] * USD:,.0f}", f[3][0], len(f[3])])
    R.shuffle(rows[1:])
    write_csv("crunchbase/funding-rounds.csv", rows)

    # pasted org summaries (browser copy)
    out = []
    for c in [x for x in COS if x.funding][:7]:
        t = sum(f[2] for f in c.funding)
        out.append(f"{c.brand}\n{c.industry}\n{c.city}, {c.country}\nFounded {c.founded.year}\n{c.emp} employees (est.)\n"
                   f"Total Funding: {usd_short(t, R.randint(0, 3))}\nLast round: {c.funding[-1][0]} – {dfmt(c.funding[-1][1], 3)}\n"
                   f"Investors: {', '.join(c.funding[-1][3])}\n{R.choice(['Similar companies: Dreiklang Telematik, Hanseatic Route Planning', 'Hub tags: DACH, B2B, SaaS', 'CB Rank (Company): ' + str(R.randint(12000, 190000)), 'Acquisitions: 0'])}\n"
                   f"https://www.crunchbase.com/organization/{slug(c.brand)}")
    write("crunchbase/pasted-org-summaries.txt", "\n\n===\n\n".join(out))


# =========================================================================== 4. PDFs (agencies)
CSS = """
body{font-family:Helvetica,Arial,sans-serif;font-size:10.5px;color:#222;margin:0}
h1{font-size:20px;margin:0 0 4px} h2{font-size:13px;border-bottom:1px solid #999;padding-bottom:3px;margin:18px 0 6px}
table{border-collapse:collapse;width:100%} td,th{border:1px solid #ccc;padding:4px 6px;text-align:left;vertical-align:top}
th{background:#eef1f5} .hd{display:flex;justify-content:space-between;border-bottom:3px solid #1d3b6b;padding-bottom:8px;margin-bottom:14px}
.logo{font-weight:bold;font-size:15px;color:#1d3b6b} .small{font-size:9px;color:#666} .box{border:1px solid #bbb;padding:8px;background:#fafafa}
.score{font-size:28px;font-weight:bold} .red{color:#b3261e} .grn{color:#1b6e2d} .two{columns:2;column-gap:20px}
"""


def render_pdfs(jobs):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for path, html in jobs:
            pg = b.new_page()
            pg.set_content(f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>{html}</body></html>")
            p = OUT / path
            p.parent.mkdir(parents=True, exist_ok=True)
            pg.pdf(path=str(p), format="A4", margin={"top": "18mm", "bottom": "18mm", "left": "16mm", "right": "16mm"})
            pg.close()
        b.close()


def eur(v):
    return f"{v:,.0f} €".replace(",", ".")


def credit_reports():
    jobs = []
    for i, k in enumerate(["hansewerk-log", "vektor", "zeltner", "gruenewald", "waldeck", "polarstern"]):
        c = CO[k]
        agency = "Kreditwacht Wirtschaftsauskunft GmbH" if i % 2 == 0 else "Bonitas Business Information AG"
        score = c.score or 2
        verdict = {1: "Ausgezeichnete Bonität", 2: "Gute Bonität", 3: "Befriedigende Bonität", 4: "Erhöhtes Risiko", 5: "Hohes Risiko"}[score]
        rev = c.rev or 3_000_000
        limit = {1: 250_000, 2: 100_000, 3: 40_000, 4: 10_000, 5: 0}[score]
        pay = {1: "pünktlich, teils mit Skonto", 2: "pünktlich", 3: "im Durchschnitt 12 Tage über Ziel", 4: "oft verzögert (35 Tage)", 5: "stark verzögert (60+ Tage), 3 Mahnverfahren"}[score]
        md = "".join(f"<tr><td>{m}</td><td>{'Vorstand' if 'AG' in c.legal else 'Geschäftsführer'}</td><td>seit {R.randint(2005, 2022)}</td></tr>" for m in c.mds)
        gs = "".join(f"<tr><td>{n}</td><td>{s} %</td></tr>" for n, s in R.sample([("Familie " + c.mds[0].split()[-1].split("(")[0], 60), ("Beteiligungsges. mbH", 25), ("Streubesitz/Mitarbeiter", 15)], 3))
        iban = "DE" + str(R.randint(10, 99)) + " " + " ".join(f"{R.randint(0, 9999):04d}" for _ in range(4)) + f" {R.randint(10, 99)}"
        if i % 2 == 0:
            html = f"""<div class=hd><div class=logo>{agency}</div><div class=small>Bonitätsauskunft · Auftrag {R.randint(10**7, 10**8)}<br>Stand: {dfmt(TODAY - timedelta(days=R.randint(3, 40)), 1)}</div></div>
<h1>{c.legal}</h1><div class=small>{c.street} · {c.plz} {c.city} · {c.reg} · {c.court}</div>
<h2>Bonitätsindex</h2><div class=box><span class="score {'red' if score >= 4 else 'grn'}">{score},0</span> &nbsp; <b>{verdict}</b> (Skala 1 = sehr gut … 6 = Zahlungseinstellung)<br>Empfohlenes Kreditlimit: <b>{eur(limit)}</b> · Zahlungsweise: {pay}</div>
<h2>Stammdaten</h2><table><tr><th>Gründung</th><td>{dfmt(c.founded, 1)}</td><th>Mitarbeiter</th><td>{c.emp}</td></tr><tr><th>Branche (WZ)</th><td>{c.wz} – {c.industry}</td><th>Umsatz Vorjahr</th><td>{eur(rev)}</td></tr><tr><th>USt-IdNr.</th><td>{c.ust}</td><th>Telefon</th><td>{phone(c.tel, i)}</td></tr><tr><th>Website</th><td>www.{c.domain}</td><th>Bankverbindung</th><td>{iban}</td></tr></table>
<h2>Verantwortliche</h2><table>{md}</table><h2>Gesellschafter</h2><table>{gs}</table>
<h2>Negativmerkmale</h2><p>{'KEINE' if score <= 3 else 'Mahnbescheid (' + dfmt(TODAY - timedelta(days=120), 1) + ') über ' + eur(48_300) + ' · Hinweis auf bestandsgefährdende Entwicklung (Going Concern)'}</p>
<p class=small>Diese Auskunft ist nur für den Empfänger bestimmt. Alle Angaben ohne Gewähr. Fiktive Beispieldaten.</p>"""
        else:
            html = f"""<div class=hd><div class=logo>{agency}</div><div class=small>CREDIT REPORT · Ref. BB-{R.randint(100000, 999999)}<br>Date: {dfmt(TODAY - timedelta(days=R.randint(3, 40)), 2)}</div></div>
<h1>{c.legal.upper()}</h1>
<table><tr><th>Rating</th><td><b class="{'red' if score >= 4 else 'grn'}">{'ABCDE'[score - 1] if score <= 5 else 'E'}{'+' if score == 2 else ''}</b> – {verdict}</td><th>Credit recommendation</th><td>up to EUR {limit:,}</td></tr></table>
<div class=two><h2>Company</h2><p>Address: {c.street}, {c.plz} {c.city}<br>Register: {c.reg} ({c.court})<br>Founded: {dfmt(c.founded, 3)}<br>Share capital: EUR {c.capital:,}<br>Employees: approx. {c.emp}<br>Turnover (last FY): EUR {rev / 1e6:.1f}m<br>Industry: {c.industry}<br>Tel: {phone(c.tel, i + 1)}<br>Web: {c.domain}</p>
<h2>Management</h2><p>{'<br>'.join(c.mds)}</p><h2>Payment behaviour</h2><p>{pay}.<br>DSO trend: {'rising' if score >= 3 else 'stable'}.</p><h2>Remarks</h2><p>{c.note or 'None'}. Subsidiary info: not reported.</p></div>"""
        jobs.append((f"agency-reports/credit/{slug(agency.split()[0])}-{slug(c.brand)}.pdf", html))
    return jobs


def market_report():
    rows = "".join(
        f"<tr><td>{c.brand}</td><td>{c.city}</td><td>{R.choice(['50–100', '11–50', '100–250', '250+']) if c.emp > 12 else '<11'}</td><td>{R.choice(['< €10m', '€10–50m', '€50–100m', 'n/a'])}</td><td>{('€' + str(round(sum(f[2] for f in c.funding) / 1e6)) + 'm') if c.funding else '–'}</td><td>{c.industry}</td></tr>"
        for c in R.sample(COS, 15)) + "".join(
        f"<tr><td>{n}</td><td>{ci}</td><td>{R.choice(['11–50', '51–100'])}</td><td>n/a</td><td>–</td><td>{ind}</td></tr>" for n, ci, ind in FAIR_DECOYS)
    quotes = "".join(f"<p><i>“{q}”</i><br><span class=small>– {p['full']}, {p['title']}, {p['co']}</span></p>" for q, p in [
        ("Wir haben unsere Dispositionskosten um 14 % gesenkt, seit wir Aufträge automatisch aus Excel ins ERP übernehmen.", dict(full=full(PBY['C003']), title="Leiterin IT & Digitalisierung", co="Hansewerk Logistik")),
        ("Die Dateneingabe zwischen CRM, Tabellen und Postfach ist unser größter Zeitfresser.", dict(full=full(PBY['C040']), title="VP Sales EMEA", co="Kolibri Pay")),
        ("Ohne saubere Stammdaten kein Forecast. Punkt.", dict(full=full(PBY['C010']), title="Director RevOps", co="Falkenrath Analytics"))])
    html = f"""<div class=hd><div class=logo>Meridian Insight Research</div><div class=small>Marktstudie Q4/2026 · 38 Seiten (Auszug) · Preis: 2.490 €</div></div>
<h1>DACH Logistics &amp; Supply-Chain Tech Landscape</h1><p class=small>Autoren: M. Siebert, K. Oyelaran · Veröffentlicht {dfmt(date(2026, 11, 19), 4)}</p>
<h2>Zusammenfassung</h2><p>Der DACH-Markt für Logistik- und Lieferketten-Software wächst 2026 um geschätzte 11,4 %. Manuelle Dateneingabe bleibt der wichtigste Engpass in Vertrieb und Backoffice: 63 % der befragten Mittelständler pflegen Kundendaten weiterhin in Tabellen. Funding-Vomarktkorb in der Region: 1,8 Mrd. € (+7 % ggü. Vj.).</p>
<h2>Anbieterübersicht (Auswahl)</h2><table><tr><th>Unternehmen</th><th>Sitz</th><th>Mitarbeiter</th><th>Umsatz (Schätzung)</th><th>Funding</th><th>Segment</th></tr>{rows}</table>
<p class=small>Mitarbeiterzahlen und Umsätze sind Schätzungen der Autoren; Funding gem. öffentlicher Quellen.</p>
<div style="page-break-before:always"></div><h2>Stimmen aus den Interviews</h2>{quotes}
<h2>Methodik</h2><p>n = 212 Interviews (Mai–Okt 2026), Gewichtung nach Unternehmensgröße. Fiktive Beispieldaten.</p>"""
    return ("agency-reports/meridian-dach-logistics-tech-landscape-q4-2026.pdf", html)


def exhibitor_catalog():
    ex = [c for c in COS if c.key in ("hansewerk-log", "polarstern", "falkenrath", "limmat", "marktkorb", "quellwerk", "indigo", "zeltner", "kolibri")]
    rows = ""
    for i, c in enumerate(ex):
        p = next(x for x in PERSONS if x["co"] is c)
        rows += f"<tr><td><b>{c.brand}</b><br><span class=small>{c.city}</span></td><td>Halle {R.randint(1, 4)} / Stand {R.choice('ABCD')}{R.randint(10, 99)}</td><td>{c.industry}</td><td>{full(p, 3 if i % 2 else 0)}<br><span class=small>{p['title_site']}<br>{phone(p['phone'], i)}</span></td></tr>"
    rows += "".join(f"<tr><td><b>{n}</b><br><span class=small>{ci}</span></td><td>Halle {R.randint(1, 4)} / Stand {R.choice('ABCD')}{R.randint(10, 99)}</td><td>{ind}</td><td>–</td></tr>" for n, ci, ind in FAIR_DECOYS)
    html = f"""<div class=hd><div class=logo>Logistik Summit Nord 2026</div><div class=small>Hamburg Messe · 24.–25. November 2026<br>Ausstellerverzeichnis (Stand 12.11.)</div></div>
<h1>Aussteller A–Z</h1><table><tr><th>Aussteller</th><th>Standort</th><th>Schwerpunkt</th><th>Ansprechpartner</th></tr>{rows}</table>
<p class=small>Änderungen vorbehalten. Fiktive Veranstaltung und Beispieldaten.</p>"""
    return ("trade-fair/aussteller-verzeichnis.pdf", html)


# =========================================================================== 5. everything else
def trade_fair_scans():
    rows = [["Scan ID", "Scanned at", "Name", "Company", "Position", "Email", "Phone", "Rating", "Qualification", "Notes"]]
    for i, p in enumerate(R.sample(PERSONS, 16)):
        c = p["co"]
        d = datetime_s(date(2026, 11, 24 + (i % 2)), R.randint(9, 17), R.randint(0, 59))
        em = p["email"] if R.random() > .25 else p["email"].replace("@", " @ ").upper() if R.random() > .5 else ""
        rows.append([f"LR-{4000 + i}", d, full(p, R.choice([0, 0, 1, 2])), c.brand if R.random() > .3 else c.legal.split(" GmbH")[0].upper(),
                     p["title_site"], em, phone(p["phone"], R.randint(0, 5)) if R.random() > .35 else "", "★" * R.randint(1, 5),
                     R.choice(["Hot", "Warm", "Cold", "", "Q: Budget 2027?"]),
                     R.choice(["wants pricing", "demo Jan", "send case study", "asks about ERP link", "", "has Excel hell", "talk to CFO"])])
    write_csv("trade-fair/badge-scans-logistik-summit.csv", rows, delim=",")


def datetime_s(d, h, m):
    return f"{d.day:02d}.{d.month:02d}.{d.year} {h}:{m:02d}"


def webinar():
    rows = [["Vorname", "Nachname", "E-Mail", "Firma", "Jobtitel", "Land", "Registriert am", "Teilgenommen", "Verweildauer (Min)"]]
    people = R.sample(PERSONS, 14)
    for p in people:
        c = p["co"]
        rows.append([p["first"], p["last"], p["email"] if R.random() > .2 else p["email"].split("@")[0] + "@gmail.com",
                     R.choice([c.brand, c.legal, c.brand.lower(), c.brand + " ", c.domain.split(".")[0]]), p["title_site"][:40],
                     c.country, dfmt(TODAY - timedelta(days=R.randint(5, 30)), 1) + f" {R.randint(8, 18)}:{R.randint(0, 59):02d}",
                     R.choice(["Ja", "Nein", "ja", "N"]), R.choice(["", "12", "47", "58", "3"])])
    rows.insert(5, ["test", "test", "test@test.de", "TEST", "", "DE", "01.12.2026 08:00", "Nein", ""])
    write_csv("webinar/zoom-registrants-revops-webinar.csv", rows, delim=";", enc="utf-8-sig")


def signatures():
    out = ["# aus Antwort-Mails kopiert (Posteingang)\n"]
    for p in R.sample(PERSONS, 10):
        c = p["co"]
        pre = "Dr. " if p.get("dr") else ""
        out.append(R.choice([
            f"Viele Grüße\n\n{pre}{p['first']} {p['last']}\n{p['title_site']}\n\n{c.legal}\n{c.street} | {c.plz} {c.city}\nT {phone(p['phone'], 0)}\nM {phone('170 ' + str(R.randint(1000000, 9999999)), 0) if R.random() > .5 else ''}\n{p['email']} | www.{c.domain}\n{c.reg}, {c.court}\nGeschäftsführung: {', '.join(m.split(' (')[0] for m in c.mds)}",
            f"Best,\n{p['first']}\n--\n{p['first']} {p['last']} · {p['title_li']}\n{c.brand} · {c.city}\n{phone(p['phone'], 1)}\n{p['email']}\nSent from my iPhone",
            f"Mit freundlichen Grüßen / Kind regards\n{pre}{p['first']} {p['last']}\n{p['title_site']}\n{c.legal} · {c.street}, {c.plz} {c.city}\nTel.: {phone(p['phone'], 3)} · Fax: {phone(c.tel + '9', 3)}\n{p['email']}\nSitz der Gesellschaft: {c.city} · {c.reg} · USt-IdNr. {c.ust}",
        ]))
    write("inbox/email-signatures-pasted.txt", "\n\n----- Original Message -----\n\n".join(out))


def business_cards():
    def ocr(s):
        swaps = {"l": "1", "O": "0", "rn": "m", "I": "l", "ß": "B", "ü": "u", "ä": "a", "é": "e"}
        out = ""
        for ch in s:
            out += swaps[ch] if ch in swaps and R.random() < .07 else ch
        return out
    out = ["# OCR-Export Visitenkarten-App (Summit, 24.11.) – Qualität: mittel\n"]
    for i, p in enumerate(R.sample(PERSONS, 9)):
        c = p["co"]
        lines = [f"{c.brand.upper()}", f"{full(p, 1)}", f"{p['title_site']}", f"T +49 {p['phone']}"[:30], f"{p['email']}", f"{c.street}", f"{c.plz} {c.city}", f"www.{c.domain}"]
        if R.random() > .6:
            lines.pop(R.randrange(3, 7))
        out.append(f"[Card {i + 1:02d} | conf {R.randint(61, 97)}%]\n" + "\n".join(ocr(x) for x in lines))
    write("trade-fair/visitenkarten-ocr.txt", "\n\n".join(out))


def impressum():
    for k in ["quellwerk", "fennel", "sonnhalde", "hopfenstein", "moselrhein"]:
        c = CO[k]
        mds = ", ".join(m.split(" (")[0] for m in c.mds)
        html = f"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Impressum – {c.brand}</title>
<style>body{{font-family:Georgia,serif;max-width:640px;margin:40px auto;color:#333}}</style></head><body>
<nav>Start | Produkt | Preise | Karriere | <b>Impressum</b> | Datenschutz</nav><h1>Impressum</h1>
<p><b>Angaben gemäß § 5 DDG</b></p><p>{c.legal}<br>{c.street}<br>{c.plz} {c.city}</p>
<p><b>Vertreten durch:</b><br>{mds}</p>
<p><b>Kontakt</b><br>Telefon: {phone(c.tel, R.randint(0, 5))}<br>E-Mail: {'info' if k != 'fennel' else 'hello'}<span style="display:none">x</span>@{c.domain}</p>
<p><b>Registereintrag</b><br>Eintragung im Handelsregister.<br>Registergericht: {c.court}<br>Registernummer: {c.reg}</p>
<p><b>Umsatzsteuer-ID</b><br>Umsatzsteuer-Identifikationsnummer gemäß § 27 a UStG: {c.ust}</p>
<p><b>Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV:</b><br>{c.mds[0].split(' (')[0]}, Anschrift wie oben</p>
<footer>© {R.choice([2023, 2024, 2025, 2026])} {c.brand}</footer></body></html>"""
        write(f"website-impressum/{c.domain}_impressum.html", html)


def job_postings():
    roles = ["Sales Operations Manager", "RevOps Analyst (m/w/d)", "Account Executive DACH", "Data Entry Specialist", "Head of Finance Operations",
             "Customer Success Manager", "Backoffice Assistent Rechnungswesen", "SDR / Business Development Representative", "ERP Project Manager"]
    rows = [["posted", "company", "title", "location", "source", "url", "signal"]]
    for c in R.sample(COS, 14):
        for _ in range(R.randint(1, 2)):
            t = R.choice(roles)
            rows.append([dfmt(TODAY - timedelta(days=R.randint(1, 60)), R.choice([0, 1, 4])), R.choice([c.brand, c.legal, c.brand.upper()]), t,
                         c.city if R.random() > .2 else "Remote (DE)", R.choice(["StepStone", "LinkedIn Jobs", "karriere-seite", "Indeed"]),
                         f"https://jobs.example/{slug(c.brand)}/{R.randint(10000, 99999)}",
                         R.choice(["hiring ops → pain around manual data entry", "growth", "", "backfill?", "ERP rollout?"])])
    write_csv("signals/job-postings-scrape.csv", rows)


def press():
    items = []
    for c in COS:
        if c.funding and R.random() > .3:
            f = c.funding[-1]
            items.append(f"{dfmt(f[1] + timedelta(days=3), 1)} | Handelsblatt Startups (Auszug)\n{c.brand} sammelt {eur_short(f[2], R.randint(0, 4))} in {f[0]}-Runde ein\n"
                         f"Das {c.city}er Unternehmen {c.brand} hat eine {f[0]}-Finanzierung abgeschlossen. Angeführt wurde die Runde von {f[3][0]}. Mit dem Kapital will {c.mds[0].split(' (')[0]} das Team von {c.emp - R.randint(5, 20)} auf rund {c.emp + R.randint(10, 40)} Mitarbeiter ausbauen.")
    items.append(f"{dfmt(TODAY - timedelta(days=21), 1)} | LogistikHeute\nHansewerk Logistik eröffnet neues Hub in Harburg\nGeschäftsführerin Katrin Hellwig kündigt 40 neue Stellen an. Die Hamburger Spedition (180 Mitarbeiter) investiert 6 Mio. EUR.")
    items.append(f"{dfmt(TODAY - timedelta(days=9), 1)} | Branchendienst IT-Mittelstand\nPersonalie: Tarek Haddad wechselt von Quellwerk zu Kolibri Pay\nDer bisherige Senior AE verantwortet künftig Enterprise Sales.")
    items.append(f"{dfmt(TODAY - timedelta(days=15), 1)} | Gründerszene Berlin\nVektor Mobility: Gläubiger fordern Zahlung – Insolvenzantrag nicht ausgeschlossen\nDer E-Scooter-Anbieter (190 Mitarbeiter) bestätigte „angespannte Liquidität“.")
    R.shuffle(items)
    write("signals/press-clippings.txt", "\n\n".join(items))


def sdr_notes():
    t = f"""# Notizen Erik – Telefonate Woche 49 (Sprachnotizen transkribiert, ungeprüft)

Mo 30.11 – Katrin Hellwig von Hansewerk Logistik, nicht Hansewerk aus Kiel!! hat 180 Leute, will im Januar Demo. Direkt unter {phone(PBY['C001']['phone'], 1)}. Mail Hellwig@hansewerk-logistik.de (oder k.hellwig? egal, kam an)
Di 01.12 – Jens Albrecht (Quellwerk) hat zurückgerufen, will Preise. Das ist der Jens Albrecht mit dem Berliner Büro, NICHT der von Falkenrath
Di 01.12 – Miriam Voigt? Polarstern oder Marktkorb?? -> Disposition = Polarstern, Einkauf = Marktkorb. Bitte prüfen
Mi 02.12 – Svenja Rapp (Indigo Bridge, vorher Indigo Systems) sagt sie schickt Partnerliste, 2 Seiten
Mi 02.12 – Quirin Capital: Elena macht Intros, "ruf mal bei Quellwerk an" – Jana Sandmann kennt sie
Do 03.12 – Vektor Mobility: Carla Jensen meldet sich nicht mehr, Gerücht Insolvenz -> auf Eis legen
Do 03.12 – Zeltner: Bernd Haas Einkauf, Rechnungen laufen noch per Fax lol. ca. 560 MA. Prio hoch
Fr 04.12 – Enzian (Wien) wäre toll, aber kein Handelsregister DE. Frau Pichler ist Mag., nicht Dr.
Fr 04.12 – Neue Nr von Peter Sjöberg (Marktkorb): {phone('171 5550142', 2)} - vorher falsch im Sheet
TODO: Tarek Haddad ist jetzt bei Kolibri Pay (Pressemeldung) -> im CRM Firma ändern
TODO: Fennel & Quart: nur 14 Leute, evtl zu klein? Pre-Seed 1,2 Mio
"""
    write("inbox/sdr-call-notes-kw49.txt", t)


def vcards():
    out = []
    for p in R.sample(PERSONS, 6):
        c = p["co"]
        out.append(f"BEGIN:VCARD\nVERSION:3.0\nN:{p['last']};{p['first']};;{'Dr.' if p.get('dr') else ''};\nFN:{full(p, 1)}\nORG:{c.legal}\nTITLE:{p['title_site']}\n"
                   f"TEL;TYPE=WORK,VOICE:{phone(p['phone'], 0)}\nEMAIL;TYPE=INTERNET:{p['email']}\nADR;TYPE=WORK:;;{c.street};{c.city};;{c.plz};{c.country}\nURL:https://{c.domain}\nEND:VCARD")
    write("inbox/summit-contacts.vcf", "\n".join(out))


def gtm_sheet():
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads Q4"
    ws.append(["Leads Q4 – DACH Outreach (WIP!!)"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["zuletzt aktualisiert: 4.12. – Spalten nicht ganz konsistent, sorry"])
    ws.append([])
    ws.append(["Name", "Firma", "Rolle", "Mail", "Tel.", "Stadt", "Quelle", "Status", "Notiz", "MA?", "Funding?", "HRB"])
    for c in ws[4]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="FFF2CC")
    for i, p in enumerate(R.sample(PERSONS, 30)):
        c = p["co"]
        known_hrb = R.random() > .65
        ws.append([R.choice([full(p, 0), full(p, 0), full(p, 2), full(p, 3)]),
                   R.choice([c.brand, c.legal, c.brand, c.brand.split()[0]]),
                   R.choice([p["title_li"], p["title_site"], p["title_li"][:12], ""]),
                   (p["email"] if R.random() > .45 else "") if i % 3 else (p["email"].split("@")[0] + "@" + c.domain.split(".")[0] + ".com" if R.random() > .6 else ""),
                   (phone(p["phone"], R.randint(0, 5)) if R.random() > .5 else ""),
                   R.choice([p["loc"], p["loc"], p["loc"].split(" ")[0], c.city.upper()]),
                   R.choice(["Sales Nav", "Summit", "Webinar", "Empfehlung", "LinkedIn", "Crunchbase?", ""]),
                   R.choice(["neu", "kontaktiert", "Antwort", "n.a.", "", "Demo geplant", "Sent"]),
                   R.choice(["", "", "ruft zurück", "Dubletten prüfen!", "siehe Notizen KW49", "CFO entscheidet", "falsche Firma?"]),
                   R.choice([c.emp, str(c.emp) + "?", f"~{c.emp}", "", f"{max(1, c.emp - 20)}-{c.emp + 20}"]),
                   R.choice([eur_short(c.funding[-1][2], R.randint(0, 3)), "", "ja"]) if c.funding else R.choice(["", "", "nein", "-"]),
                   c.reg if known_hrb else ""])
    # trailing junk
    ws.append([])
    ws.append(["TODO", "HRB für alle nachtragen", "", "", "", "", "", "", "", "", "", ""])
    ws.append(["Total", "=COUNTA(A5:A34)"])
    for col, w in zip("ABCDEFGHIJKL", [22, 24, 26, 32, 20, 16, 14, 14, 24, 10, 14, 16]):
        ws.column_dimensions[col].width = w
    ws2 = wb.create_sheet("Notizen")
    ws2.append(["Datum", "Wer", "Was"])
    for d, w, t in [("2.12.", "Erik", "Jens Albrecht x2 – Quellwerk vs Falkenrath"), ("3.12.", "Lena", "Tarek Haddad Jobwechsel!"),
                    ("3.12.", "Jonas", "Vektor raus (Bonität 5)"), ("4.12.", "Erik", "Kolibri Pay ist Kolibri Payments GmbH, Berlin HRB 245118 B")]:
        ws2.append([d, w, t])
    ws3 = wb.create_sheet("alt (nicht benutzen)")
    ws3.append(["Name", "Firma", "Mail"])
    for p in R.sample(PERSONS, 6):
        ws3.append([full(p, 2), p["co"].brand, p["email"].replace(p["co"].domain, p["co"].domain.replace(".de", ".com"))])
    p = OUT / "gtm-working-sheet.xlsx"
    p.parent.mkdir(parents=True, exist_ok=True)
    wb.save(p)


def golden():
    rows = [["contact_id", "first_name", "last_name", "title", "company_legal_name", "company_brand", "register_court", "register_no", "street", "postal_code",
             "city", "country", "domain", "email", "direct_phone", "employees", "industry", "founded", "funding_total_eur", "last_round", "last_round_date",
             "investors", "credit_score_1best_5worst", "notes"]]
    for p in PERSONS:
        c = p["co"]
        t = sum(f[2] for f in c.funding or [])
        last = (c.funding or [None])[-1]
        notes = c.note
        if p["id"] == "C045":
            notes = "moved to Kolibri Pay (Okt 2026): CRM company should be Kolibri Payments GmbH"
        if p.get("namesake"):
            notes += " | namesake: check company before merging"
        rows.append([p["id"], p["first"], p["last"], p["title_site"], c.legal, c.brand, c.court, c.reg, c.street, c.plz, c.city, c.country, c.domain,
                     p["email"], "+49 " + p["phone"] if c.country == "DE" else p["phone"], c.emp, c.industry, c.founded.isoformat(), t or "",
                     last[0] if last else "", last[1].isoformat() if last else "", "; ".join(last[3]) if last else "", c.score or "", notes.strip(" |")])
    write_csv("_ground-truth/golden-crm.csv", rows)


README = """# CRM source data (synthetic, intentionally messy)

Fictional companies and people. Role-play: a GTM / sales person must build a clean CRM (HubSpot-style, see `../hubspot-clone/`)
from these scattered sources. Every source spells the same fact differently, some conflict, some are stale.

Regenerate: `uv run python "use cases/crm/make_data.py"` (deterministic).
The clean answer is in `_ground-truth/golden-crm.csv` (only for evals; hide it from the agent under test).

| Source (from `../data.csv`) | Files | What is tedious |
|---|---|---|
| OpenRegister | `openregister/handelsregister-auszuege.txt`, `openregister/api-dumps/*.json` | free text in 3 layouts; JSON in 3 shapes; no AT/CH companies; HRB with/without `B`; Indigo renamed |
| Sales Navigator | `sales-navigator/*.csv`, `lead-list-copy-paste.txt` | `;` + BOM, brand vs legal name, stale employer, duplicates, namesakes (2x Jens Albrecht, 2x Miriam Voigt), job changer |
| Crunchbase | `crunchbase/*.csv`, `pasted-org-summaries.txt` | USD in 4 formats, 4 date formats, missing rounds, brand names |
| **More sources (ours)** | | |
| Credit agencies (PDF) | `agency-reports/credit/*.pdf` | two layouts (DE / EN), rating scales differ, revenue, shareholders, IBAN |
| Market research (PDF) | `agency-reports/meridian-*.pdf` | one big table with estimates + decoy companies + quotes |
| Trade fair | `trade-fair/aussteller-verzeichnis.pdf`, `badge-scans-*.csv`, `visitenkarten-ocr.txt`, `inbox/summit-contacts.vcf` | PDF catalog, lead-scan export with ★ and uppercase emails, OCR typos, vCards |
| Webinar | `webinar/zoom-registrants-*.csv` | freemail addresses, company free text, test row |
| Inbox | `inbox/email-signatures-pasted.txt`, `inbox/sdr-call-notes-kw49.txt` | signatures in 3 styles; call notes with corrections ("not the Jens Albrecht from Falkenrath") |
| Websites | `website-impressum/*.html` | legal name, MDs, VAT id inside Impressum HTML |
| Signals | `signals/job-postings-scrape.csv`, `signals/press-clippings.txt` | buying signals, funding news, a job change, an insolvency warning |
| **Friendly layer (`make_data_rich.py`)** | | |
| Websites (open `sites/index.html`) | `sites/registerportal/`, `leadscout/`, `fundtrack/`, `summit/`, `newsroom/`, `company-sites/<domain>/` | six fictional portals + ten company sites: team pages in 3 layouts, details spread over many pages; LeadScout is *fresher* than its own CSV export |
| Excel | `excel/*.xlsx` | LeadScout export, FundTrack Pro (3 sheets to join), register bulk extract (3 sheets), summit lead retrieval (merged title), marketing list (hidden column, dupes), credit batch check, **`_ziel-crm-import-vorlage.xlsx` = target template** |
| More PDFs | `registry-extracts/`, `fundtrack-printouts/`, `annual-reports/`, `exports/leadscout-leadliste-export.pdf`, `trade-fair/teilnehmerliste.pdf`, `directories/`, `newsletters/` | register extracts, funding profile printouts, balance-sheet excerpts, 2-column attendee list, phone-book directory, newsletter |
| The GTM person's own sheet | `gtm-working-sheet.xlsx` | 3 tabs, inconsistent columns, junk rows, formulas, half-filled |

Traps worth testing: namesake companies (Hansewerk Logistik HH vs Hansewerk GmbH Kiel), namesake people, renamed company (Indigo Systems -> Indigo Bridge),
job change (Tarek Haddad), non-DE companies missing in OpenRegister, bad credit (Vektor), duplicate saved lead (Jana Sandmann), decoy companies.
Domains/emails are made up; they may still exist in reality. Do not send real mail.
"""


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    openregister()
    sales_navigator()
    crunchbase()
    trade_fair_scans()
    webinar()
    signatures()
    business_cards()
    impressum()
    job_postings()
    press()
    sdr_notes()
    vcards()
    gtm_sheet()
    golden()
    write("README.md", README)
    render_pdfs(credit_reports() + [market_report(), exhibitor_catalog()])
    import make_data_rich  # second layer: websites, more PDFs, Excel

    make_data_rich.main()


if __name__ == "__main__":
    main()
