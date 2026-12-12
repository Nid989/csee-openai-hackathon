"""Second layer of the CRM source data: user-friendly formats (websites, PDFs, Excel).

Called from make_data.main() (same companies / people / truth), or run alone:
    uv run python "use cases/crm/make_data_rich.py"      # does NOT wipe data/, only (re)writes its own files

Portals are fictional lookalikes with generic styling (no real brands):
  Registerportal ~ company register, LeadScout ~ sales-lead tool, FundTrack ~ funding database,
  SummitHub ~ trade fair site, plus the companies' own websites and a newsroom.
"""

from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from make_data import (  # noqa: E402
    CO, COS, CSS, FAIR_DECOYS, OUT, PERSONS, TODAY, USD, dfmt, eur_short, full, phone, slug,
    usd_short, write,
)
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

R = random.Random(777)
DE = [c for c in COS if c.country == "DE"]
PEOPLE_BY_CO = {c.key: [p for p in PERSONS if p["co"] is c] for c in COS}
H = lambda s: (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))  # noqa: E731


def page(title: str, css: str, body: str, nav: str = "") -> str:
    return (f"<!doctype html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{H(title)}</title><style>{css}</style></head><body>{nav}{body}</body></html>")


def site(path: str, html: str) -> None:
    write(f"sites/{path}", html)


# ============================================================================ website 1: Registerportal
REG_CSS = """body{font-family:system-ui,sans-serif;margin:0;background:#f4f1ea;color:#222}
header{background:#2b2b2b;color:#fff;padding:14px 28px;display:flex;gap:24px;align-items:center}header b{font-size:18px}header a{color:#ddd;text-decoration:none;font-size:14px}
main{max-width:920px;margin:24px auto;padding:0 20px}h1{font-size:24px}h2{font-size:15px;text-transform:uppercase;letter-spacing:.05em;color:#555;border-bottom:2px solid #c9c2b0;padding-bottom:4px;margin-top:28px}
table{width:100%;border-collapse:collapse;background:#fff}td,th{padding:7px 10px;border-bottom:1px solid #e5e0d3;text-align:left;font-size:14px}th{width:220px;color:#555;font-weight:600;background:#faf8f3}
.tag{background:#e3efe0;color:#27632a;padding:2px 8px;border-radius:10px;font-size:12px}.lock{background:#eee;color:#888;padding:14px;border:1px dashed #bbb;font-size:13px}
input{padding:8px;width:60%;border:1px solid #bbb}a{color:#14527a}.small{font-size:12px;color:#777}"""


def registerportal():
    nav = "<header><b>Registerportal</b><a href='index.html'>Suche</a><a>Neu eingetragen</a><a>Preise</a><a>API</a></header>"
    rows = "".join(f"<tr><td><a href='firma/{slug(c.legal)}.html'>{H(c.legal)}</a></td><td>{c.reg}</td><td>{c.court.replace('Amtsgericht ', 'AG ')}</td><td>{c.city}</td></tr>" for c in DE)
    site("registerportal/index.html", page("Registerportal – Firmensuche", REG_CSS,
         f"<main><h1>Firmensuche</h1><p><input placeholder='Firmenname oder HRB-Nr.' value=''> <button>Suchen</button></p>"
         f"<p class=small>{len(DE)} Treffer · nur deutsche Register (HRA/HRB/GnR/PR/VR)</p><table><tr><th style='width:40%'>Firma</th><th>Register</th><th>Gericht</th><th>Sitz</th></tr>{rows}</table></main>", nav))
    for c in DE:
        mds = "".join(f"<tr><th>{'Vorstand' if 'AG' in c.legal else 'Geschäftsführer'}</th><td>{H(m)}<br><span class=small>*{R.randint(1, 28)}.{R.randint(1, 12)}.{R.randint(1960, 1990)}, {c.city if R.random() > .4 else 'Hamburg'}</span></td></tr>" for m in c.mds)
        hist = ""
        if c.old_name:
            hist = f"<tr><th>Frühere Firma</th><td>{H(c.old_name)} (Umfirmierung {dfmt(date(2025, 4, R.randint(1, 28)), 1)})</td></tr>"
        docs = "".join(f"<li>{t} – {dfmt(date(R.randint(2023, 2026), R.randint(1, 12), R.randint(1, 28)), R.choice([1, 4]))}</li>" for t in R.sample(["Jahresabschluss", "Gesellschafterliste", "Satzung (Neufassung)", "Handelsregisterauszug", "Änderung Geschäftsführung"], 3))
        extra = f"<tr><th>Telefon</th><td>{phone(c.tel, R.randint(0, 5))}</td></tr>" if R.random() > .6 else ""
        body = f"""<main><p class=small><a href='../index.html'>← Suche</a></p><h1>{H(c.legal)} <span class=tag>aktiv</span></h1>
<h2>Stammdaten</h2><table>
<tr><th>Registergericht</th><td>{c.court}</td></tr><tr><th>Register</th><td>{c.reg}</td></tr>{hist}
<tr><th>Geschäftsanschrift</th><td>{c.street}<br>{c.plz} {c.city}</td></tr><tr><th>Stammkapital</th><td>{c.capital:,.0f} EUR</td></tr>
<tr><th>Gegenstand</th><td>{c.industry} (WZ {c.wz})</td></tr><tr><th>Eingetragen seit</th><td>{dfmt(c.founded, R.choice([1, 4]))}</td></tr>{extra}</table>
<h2>Organe</h2><table>{mds}</table>
<h2>Gesellschafter</h2><div class=lock>🔒 Gesellschafterliste nur mit Credits abrufbar (2 Credits).</div>
<h2>Dokumente</h2><ul>{docs}</ul><p class=small>Daten ohne Gewähr. Fiktive Beispieldaten.</p></main>"""
        site(f"registerportal/firma/{slug(c.legal)}.html", page(c.legal, REG_CSS, body, nav.replace("href='index.html'", "href='../index.html'")))


# ============================================================================ website 2: LeadScout
LS_CSS = """body{font-family:Inter,system-ui,sans-serif;margin:0;background:#eef2f7;color:#1c2733}
.top{background:#0b3d66;color:#fff;padding:12px 24px;display:flex;gap:20px}.top b{margin-right:12px}.top a{color:#cfe3f5;text-decoration:none;font-size:14px}
.wrap{max-width:980px;margin:20px auto;padding:0 16px}.card{background:#fff;border-radius:10px;padding:18px;margin-bottom:14px;box-shadow:0 1px 3px #0001}
h1{font-size:22px;margin:0 0 4px}h2{font-size:15px;margin:0 0 8px}.muted{color:#6b7a8c;font-size:13px}table{width:100%;border-collapse:collapse}
td,th{padding:9px 8px;border-bottom:1px solid #e6ebf1;font-size:14px;text-align:left}th{color:#6b7a8c;font-weight:600}.pill{background:#e1eefc;color:#0b3d66;border-radius:999px;padding:2px 9px;font-size:12px;margin-right:4px}
.warn{background:#fff4d6;color:#7a5a00;padding:6px 10px;border-radius:6px;font-size:13px}a{color:#0b5fa5}"""


def leadscout():
    nav = lambda d: f"<div class=top><b>LeadScout</b><a href='{d}index.html'>Leads</a><a href='{d}accounts.html'>Accounts</a><a>Suchen</a><a>Einstellungen</a></div>"  # noqa: E731
    rows = ""
    for p in PERSONS:
        c = p["co"]
        co_now = CO["kolibri"] if p["id"] == "C045" else c
        rows += (f"<tr><td><a href='lead/{p['id'].lower()}.html'>{H(full(p, 1))}</a></td><td>{H(p['title_li'])}</td><td>{H(co_now.brand)}</td>"
                 f"<td>{p['loc']}</td><td>{R.choice(['Gespeichert', 'Kontaktiert', 'Geantwortet', 'Neu'])}</td></tr>")
    site("leadscout/index.html", page("LeadScout – Leads", LS_CSS, f"{nav('')}<div class=wrap><div class=card><h1>Leadliste: DACH Q4</h1><p class=muted>{len(PERSONS)} Leads · zuletzt synchronisiert {dfmt(TODAY, 1)}</p>"
         f"<table><tr><th>Name</th><th>Position</th><th>Unternehmen</th><th>Ort</th><th>Status</th></tr>{rows}</table></div></div>"))
    arows = "".join(f"<tr><td><a href='account/{slug(c.brand)}.html'>{H(c.brand)}</a></td><td>{c.industry.split(' /')[0]}</td><td>{c.emp}</td><td>{c.city}</td><td>{R.choice(['+', '+', '-'])}{R.randint(1, 30)} %</td></tr>" for c in COS)
    site("leadscout/accounts.html", page("LeadScout – Accounts", LS_CSS, f"{nav('')}<div class=wrap><div class=card><h1>Accounts</h1><table><tr><th>Account</th><th>Branche</th><th>Mitarbeiter</th><th>Sitz</th><th>Wachstum</th></tr>{arows}</table></div></div>"))
    for c in COS:
        dm = "".join(f"<li><a href='../lead/{p['id'].lower()}.html'>{H(full(p, 1))}</a> – {H(p['title_li'])}</li>" for p in PEOPLE_BY_CO[c.key])
        site(f"leadscout/account/{slug(c.brand)}.html", page(c.brand, LS_CSS, f"{nav('../')}<div class=wrap><div class=card><h1>{H(c.brand)}</h1><p class=muted>{c.industry} · {c.city} · {c.emp} Mitarbeiter · {c.domain}</p><h2>Gespeicherte Entscheider</h2><ul>{dm or '<li>–</li>'}</ul></div></div>"))
    for p in PERSONS:
        c = p["co"]
        now = CO["kolibri"] if p["id"] == "C045" else c
        prev = f"<tr><td>{H(c.brand)}</td><td>Senior Account Executive</td><td>2023 – Okt 2026</td></tr>" if p["id"] == "C045" else (
            f"<tr><td>{H(R.choice(['Vektor', 'Quirin Capital', 'Papillon Packaging AG', 'Dreiklang Telematik GmbH', 'Ostseekai Spedition GmbH']))}</td><td>{H(R.choice(['Sales Manager', 'Projektleiter', 'Teamlead', 'Consultant']))}</td><td>{R.randint(2014, 2019)} – {R.randint(2020, 2023)}</td></tr>")
        warn = "<p class=warn>⚠ Hat kürzlich den Arbeitgeber gewechselt – Daten in Ihrer Exportdatei sind eventuell veraltet.</p>" if p["id"] == "C045" else ""
        pre = "Dr. " if p.get("dr") else ""
        body = f"""{nav('../')}<div class=wrap><div class=card><h1>{pre}{H(p['first'])} {H(p['last'])}</h1><p>{H(p['title_li'])} bei <a href='../account/{slug(now.brand)}.html'>{H(now.brand)}</a></p>
<p class=muted>{p['loc']} · {R.choice(['1.', '2.', '2.', '3.'])} Grad · {R.randint(120, 900)}+ Kontakte</p>{warn}
<span class=pill>{R.choice(['3 gemeinsame Kontakte', '1 gemeinsamer Kontakt', 'Gleiche Gruppe: Logistik DACH'])}</span><span class=pill>{R.choice(['Hat letzte Woche gepostet', 'Neu in Rolle', 'Folgt Ihrem Unternehmen'])}</span></div>
<div class=card><h2>Erfahrung</h2><table><tr><th>Unternehmen</th><th>Rolle</th><th>Zeitraum</th></tr><tr><td>{H(now.brand)}</td><td>{H(p['title_li'])}</td><td>{R.randint(2017, 2025)} – heute</td></tr>{prev}</table></div>
<div class=card><h2>Info</h2><p>{R.choice(['Leidenschaft für Prozessautomatisierung und skalierbare Vertriebsorganisationen.', 'Verantwortlich für Wachstum und Partnerschaften im DACH-Raum.', 'Gründer, Vater, Segler. Mehr unter ' + now.domain, 'Ich verbinde Menschen, Daten und Prozesse.'])}</p>
<p class=muted>Notiz (privat): {H(R.choice(['Kontakt via Summit', 'noch kein Reply', 'wichtig: Einkauf entscheidet', 'Dublette prüfen']))}</p></div></div>"""
        site(f"leadscout/lead/{p['id'].lower()}.html", page(full(p, 1), LS_CSS, body))


# ============================================================================ website 3: FundTrack
FT_CSS = """body{font-family:Georgia,serif;margin:0;background:#fff;color:#1a1a1a}.bar{border-bottom:1px solid #ddd;padding:14px 32px;display:flex;gap:28px;align-items:baseline}.bar b{font-size:20px;color:#6a1b9a;font-family:system-ui}
.bar a{font-family:system-ui;font-size:14px;color:#555;text-decoration:none}.wrap{max-width:900px;margin:28px auto;padding:0 20px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.tile{border:1px solid #e0e0e0;border-radius:8px;padding:12px}.tile a{color:#6a1b9a;font-weight:bold;text-decoration:none}table{width:100%;border-collapse:collapse;font-family:system-ui;font-size:14px}th,td{text-align:left;padding:8px;border-bottom:1px solid #eee}
.kv{display:grid;grid-template-columns:180px 1fr;gap:6px 14px;font-family:system-ui;font-size:14px}.kv dt{color:#777}.kv dd{margin:0}h1{margin:0 0 6px}.chip{background:#f3e5f5;color:#6a1b9a;padding:2px 8px;border-radius:4px;font-size:12px;font-family:system-ui}"""


def fundtrack():
    orgs = [c for c in COS if c.funding or c.rev]
    nav = lambda d: f"<div class=bar><b>FundTrack</b><a href='{d}index.html'>Organisationen</a><a>Investoren</a><a>Deals</a><a>Hubs</a></div>"  # noqa: E731
    tiles = "".join(f"<div class=tile><a href='org/{slug(c.brand)}.html'>{H(c.brand)}</a><br><span class=chip>{c.funding[-1][0] if c.funding else 'Bootstrapped'}</span><br>{c.city}, {c.country}</div>" for c in orgs)
    site("fundtrack/index.html", page("FundTrack – Organisationen", FT_CSS, f"{nav('')}<div class=wrap><h1>Organisationen in DACH</h1><div class=grid>{tiles}</div></div>"))
    for c in orgs:
        rr = ""
        for f in c.funding or []:
            amt = f[2] * (0.94 if c.country == "CH" else 1)
            cur = "CHF" if c.country == "CH" else "EUR"
            rr += f"<tr><td>{dfmt(f[1], R.choice([3, 4]))}</td><td>{f[0]}</td><td>{amt:,.0f} {cur}<br><small>≈ ${f[2] * USD:,.0f}</small></td><td>{H(', '.join(f[3]))}</td></tr>"
        tot = sum(f[2] for f in c.funding or [])
        ppl = "".join(f"<li>{H(full(p, 0))} – {H(p['title_li'])}</li>" for p in PEOPLE_BY_CO[c.key][:2])
        body = f"""{nav('../')}<div class=wrap><h1>{H(c.brand)}</h1><p><span class=chip>{c.industry}</span></p>
<dl class=kv><dt>Sitz</dt><dd>{c.city}, {c.country}</dd><dt>Gegründet</dt><dd>{dfmt(c.founded, R.choice([3, 4]))}</dd><dt>Mitarbeiter</dt><dd>{R.choice([f'{max(1, c.emp - 10)}–{c.emp + 15}', f'~{c.emp}'])}</dd>
<dt>Website</dt><dd>{c.domain}</dd><dt>Gesamtfinanzierung</dt><dd>{usd_short(tot, R.randint(0, 3)) if tot else '—'}</dd><dt>Status</dt><dd>Aktiv</dd></dl>
<h2>Finanzierungsrunden</h2>{'<table><tr><th>Datum</th><th>Runde</th><th>Betrag</th><th>Investoren</th></tr>' + rr + '</table>' if rr else '<p>Keine Runden bekannt.</p>'}
<h2>Personen</h2><ul>{ppl or '<li>keine Daten</li>'}</ul></div>"""
        site(f"fundtrack/org/{slug(c.brand)}.html", page(c.brand + " – FundTrack", FT_CSS, body))


# ============================================================================ website 4: company sites
def company_sites():
    looks = [("#0e7490", "system-ui"), ("#b45309", "Georgia,serif"), ("#15803d", "Trebuchet MS,sans-serif"), ("#7c3aed", "Verdana,sans-serif"), ("#be123c", "Arial,sans-serif")]
    for i, k in enumerate(["hansewerk-log", "quellwerk", "falkenrath", "fennel", "hopfenstein", "sonnhalde", "moselrhein", "pixelmoor", "indigo", "zeltner"]):
        c = CO[k]
        col, font = looks[i % len(looks)]
        css = f"body{{margin:0;font-family:{font};color:#222}}header{{background:{col};color:#fff;padding:16px 36px;display:flex;gap:22px;align-items:center}}header b{{font-size:20px;margin-right:auto}}header a{{color:#fff;text-decoration:none}}.hero{{padding:60px 36px;background:linear-gradient(90deg,{col}22,#fff)}}main{{padding:24px 36px;max-width:900px}}.card{{display:inline-block;width:240px;margin:8px;padding:12px;border:1px solid #ddd;border-radius:8px;vertical-align:top}}table{{border-collapse:collapse}}td,th{{padding:6px 12px;border-bottom:1px solid #ddd;text-align:left}}footer{{padding:20px 36px;color:#777;font-size:12px;border-top:1px solid #eee}}"
        nav = f"<header><b>{H(c.brand)}</b><a href='index.html'>Start</a><a href='team.html'>Team</a><a href='karriere.html'>Karriere</a><a href='kontakt.html'>Kontakt</a><a href='impressum.html'>Impressum</a></header>"
        foot = f"<footer>© {H(c.legal)} · {c.street}, {c.plz} {c.city}</footer>"
        d = f"company-sites/{c.domain}/"
        site(d + "index.html", page(c.brand, css, f"{nav}<div class=hero><h1>{H(c.industry)} – seit {c.founded.year}</h1><p>{H(c.brand)} beschäftigt heute rund {c.emp} Mitarbeiter in {c.city}.</p></div><main><p>Aktuelle News: {R.choice(['Neues Büro eröffnet', 'Wir sind auf dem Logistik Summit Nord (Halle 2)', 'Neue Produktversion 4.2', 'Wir suchen Verstärkung im Vertrieb'])}</p></main>{foot}"))
        team = PEOPLE_BY_CO[k]
        style = i % 3
        if style == 0:
            tb = "".join(f"<div class=card><b>{H(full(p, 1))}</b><br>{H(p['title_site'])}<br><small>{H(p['email'].replace('@', ' [at] '))}</small></div>" for p in team)
        elif style == 1:
            tb = "<table><tr><th>Name</th><th>Funktion</th><th>Telefon</th></tr>" + "".join(f"<tr><td>{H(full(p, 2))}</td><td>{H(p['title_site'])}</td><td>{phone(p['phone'], R.randint(0, 5))}</td></tr>" for p in team) + "</table>"
        else:
            tb = "<p>" + "<br>".join(f"{H(full(p, 1))}, {H(p['title_site'])}" for p in team) + "</p><p>Weitere Kolleginnen und Kollegen auf Anfrage.</p>"
        site(d + "team.html", page("Team – " + c.brand, css, f"{nav}<main><h1>Unser Team</h1>{tb}</main>{foot}"))
        roles = R.sample(["Sales Operations Manager", "Account Executive", "Data Entry Specialist", "ERP Project Manager", "Backoffice Assistent"], 2)
        site(d + "karriere.html", page("Karriere", css, f"{nav}<main><h1>Offene Stellen</h1><ul>{''.join(f'<li>{r} (m/w/d) – {c.city}</li>' for r in roles)}</ul></main>{foot}"))
        site(d + "kontakt.html", page("Kontakt", css, f"{nav}<main><h1>Kontakt</h1><p>{H(c.legal)}<br>{c.street}<br>{c.plz} {c.city}</p><p>Telefon {phone(c.tel, i)}<br>E-Mail: info@{c.domain}</p></main>{foot}"))
        site(d + "impressum.html", page("Impressum", css, f"{nav}<main><h1>Impressum</h1><p>{H(c.legal)}, {c.street}, {c.plz} {c.city}</p><p>Vertreten durch: {H(', '.join(m.split(' (')[0] for m in c.mds))}</p><p>{c.court}, {c.reg}<br>USt-IdNr. {c.ust}</p></main>{foot}"))


# ============================================================================ website 5+6: SummitHub, newsroom, start page
def summit_and_news():
    css = "body{font-family:system-ui;margin:0;background:#0f172a;color:#e2e8f0}header{padding:20px 32px;background:#1e293b}header b{font-size:22px;color:#fbbf24}main{max-width:900px;margin:24px auto;padding:0 20px}a{color:#7dd3fc}table{width:100%;border-collapse:collapse}td,th{padding:9px;border-bottom:1px solid #334155;text-align:left}.c{background:#1e293b;padding:14px;border-radius:8px;margin:10px 0}"
    hd = "<header><b>Logistik Summit Nord 2026</b> · Hamburg Messe · 24.–25.11. &nbsp; <a href='index.html'>Start</a> <a href='aussteller.html'>Aussteller</a> <a href='sprecher.html'>Sprecher</a></header>"
    ex = [c for c in COS if c.key in ("hansewerk-log", "polarstern", "falkenrath", "limmat", "marktkorb", "quellwerk", "indigo", "zeltner", "kolibri", "emscher")]
    rows = "".join(f"<tr><td>{H(c.brand)}</td><td>Halle {R.randint(1, 4)}, {R.choice('ABCD')}{R.randint(10, 99)}</td><td>{c.industry}</td><td>{c.domain}</td></tr>" for c in ex)
    rows += "".join(f"<tr><td>{n}</td><td>Halle {R.randint(1, 4)}, {R.choice('ABCD')}{R.randint(10, 99)}</td><td>{ind}</td><td></td></tr>" for n, ci, ind in FAIR_DECOYS)
    site("summit/index.html", page("Logistik Summit Nord", css, f"{hd}<main><h1>Willkommen</h1><p>Zwei Tage, 140 Aussteller, 60 Vorträge.</p></main>"))
    site("summit/aussteller.html", page("Aussteller", css, f"{hd}<main><h1>Aussteller</h1><table><tr><th>Firma</th><th>Stand</th><th>Schwerpunkt</th><th>Web</th></tr>{rows}</table></main>"))
    sp = "".join(f"<div class=c><b>{H(full(p, 1))}</b><br>{H(p['title_site'])}, {H(p['co'].brand)}<br><i>„{R.choice(['Dateneingabe war gestern', 'Vom Zettel zum Workflow', 'Wie wir 14 % Dispokosten sparen', 'Automatisierung im Mittelstand'])}“</i> · {R.choice(['Mo', 'Di'])} {R.randint(9, 16)}:{R.choice(['00', '30'])}</div>" for p in R.sample(PERSONS, 8))
    site("summit/sprecher.html", page("Sprecher", css, f"{hd}<main><h1>Sprecher</h1>{sp}</main>"))

    ncss = "body{font-family:Georgia,serif;max-width:720px;margin:30px auto;padding:0 16px;line-height:1.55}h1{font-size:26px}.m{color:#888;font-size:13px;font-family:system-ui}"
    arts = []
    for c in [x for x in COS if x.funding]:
        f = c.funding[-1]
        t = f"{c.brand} sammelt {eur_short(f[2], R.randint(0, 4))} ein"
        body = (f"<p class=m>{dfmt(f[1] + timedelta(days=2), 1)} · Wirtschaftsblatt Nord (Auszug)</p><h1>{H(t)}</h1>"
                f"<p>{H(c.brand)} aus {c.city} hat eine {f[0]}-Runde abgeschlossen. Investoren: {H(', '.join(f[3]))}. „Wir wachsen von {c.emp - 12} auf über {c.emp + 20} Köpfe“, sagt {H(c.mds[0].split(' (')[0])}.</p>")
        site(f"newsroom/{slug(c.brand)}-{f[1].year}.html", page(t, ncss, body))
        arts.append((f"{slug(c.brand)}-{f[1].year}.html", t, f[1]))
    t = "Personalie: Tarek Haddad wechselt zu Kolibri Pay"
    site("newsroom/personalie-haddad.html", page(t, ncss, f"<p class=m>{dfmt(date(2026, 12, 3), 1)} · Branchendienst</p><h1>{t}</h1><p>Der Senior Account Executive verlässt Quellwerk nach drei Jahren und verantwortet bei Kolibri Pay Enterprise Sales.</p>"))
    arts.append(("personalie-haddad.html", t, date(2026, 12, 3)))
    site("newsroom/index.html", page("Newsroom", ncss, "<h1>Newsroom</h1><ul>" + "".join(f"<li><a href='{u}'>{H(t)}</a> <span class=m>{d.isoformat()}</span></li>" for u, t, d in sorted(arts, key=lambda x: x[2], reverse=True)) + "</ul>"))

    cs = "body{font-family:system-ui;max-width:720px;margin:40px auto;padding:0 16px}li{margin:8px 0}"
    items = [("registerportal/index.html", "Registerportal", "Handelsregister-Daten (nur DE)"), ("leadscout/index.html", "LeadScout", "Leads & Accounts"), ("fundtrack/index.html", "FundTrack", "Funding-Datenbank"),
             ("summit/index.html", "Logistik Summit Nord", "Messe-Website"), ("newsroom/index.html", "Newsroom", "Presse")]
    items += [(f"company-sites/{c.domain}/index.html", c.brand, "Firmenwebsite") for c in COS if (OUT / f"sites/company-sites/{c.domain}").exists()]
    site("index.html", page("GTM Lesezeichen", cs, "<h1>Lesezeichen (GTM)</h1><p>Alle Quellen, die ich für das CRM durchklicke.</p><ul>" + "".join(f"<li><a href='{u}'>{H(n)}</a> – {d}</li>" for u, n, d in items) + "</ul>"))


# ============================================================================ PDFs (more)
def render(jobs, landscape=False):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for path, html in jobs:
            pg = b.new_page()
            pg.set_content(f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>{html}</body></html>")
            p = OUT / path
            p.parent.mkdir(parents=True, exist_ok=True)
            pg.pdf(path=str(p), format="A4", landscape=landscape, margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
            pg.close()
        b.close()


def pdfs():
    jobs = []
    # registry extracts (official look)
    for c in R.sample(DE, 8):
        mds = "".join(f"<tr><td>{H(m)}</td><td>{'Vorstand' if 'AG' in c.legal else 'Geschäftsführer'}</td><td>einzelvertretungsberechtigt</td></tr>" for m in c.mds)
        hist = f"<p><b>Umfirmierung:</b> {c.old_name} → {c.legal} (2025)</p>" if c.old_name else ""
        jobs.append((f"registry-extracts/{slug(c.legal)}-auszug.pdf", f"""<div class=hd><div class=logo>Handelsregister · Aktueller Abdruck</div><div class=small>Abruf: {dfmt(TODAY - timedelta(days=R.randint(1, 20)), 1)} · {c.court}</div></div>
<h1>{H(c.legal)}</h1><table><tr><th>Nummer</th><td>{c.reg}</td><th>Rechtsform</th><td>{'AG' if 'AG' in c.legal else 'GmbH & Co. KG' if 'KG' in c.legal else 'UG' if 'UG' in c.legal else 'GmbH'}</td></tr>
<tr><th>Sitz</th><td>{c.city}</td><th>Anschrift</th><td>{c.street}, {c.plz} {c.city}</td></tr><tr><th>Stammkapital</th><td>{c.capital:,} EUR</td><th>Tag der Eintragung</th><td>{dfmt(c.founded, 1)}</td></tr></table>
<h2>Gegenstand des Unternehmens</h2><p>{c.industry}; Erwerb, Verwaltung und Veräußerung von Beteiligungen.</p>{hist}<h2>Vertretung</h2><table>{mds}</table>
<p class=small>Dieser Abdruck hat keine Beweiskraft. Fiktive Beispieldaten.</p>"""))
    # leadscout PDF export (table, landscape later)
    rows = "".join(f"<tr><td>{H(full(p, 2))}</td><td>{H(p['title_li'])[:34]}{'…' if len(p['title_li']) > 34 else ''}</td><td>{H((CO['kolibri'] if p['id'] == 'C045' else p['co']).brand)}</td><td>{p['loc']}</td><td>{R.choice(['1st', '2nd', '3rd'])}</td></tr>" for p in PERSONS)
    lead_html = f"<div class=hd><div class=logo>LeadScout · Export</div><div class=small>Leadliste „DACH Q4“ · {dfmt(TODAY, 1)} · Seite 1</div></div><table><tr><th>Name</th><th>Position (gekürzt)</th><th>Unternehmen</th><th>Ort</th><th>Grad</th></tr>{rows}</table>"
    # fundtrack profile printouts
    for c in [x for x in COS if x.funding][:6]:
        rr = "".join(f"<tr><td>{dfmt(f[1], 3)}</td><td>{f[0]}</td><td>{usd_short(f[2], R.randint(0, 3))}</td><td>{H(', '.join(f[3]))}</td></tr>" for f in c.funding)
        jobs.append((f"fundtrack-printouts/{slug(c.brand)}-profil.pdf", f"""<div class=hd><div class=logo style='color:#6a1b9a'>FundTrack</div><div class=small>Ausdruck {dfmt(TODAY, 1)} · fundtrack/org/{slug(c.brand)}</div></div>
<h1>{H(c.brand)}</h1><p>{c.industry} · {c.city}, {c.country} · gegründet {c.founded.year} · ca. {c.emp} Mitarbeiter</p><h2>Finanzierungsrunden</h2><table><tr><th>Datum</th><th>Runde</th><th>Betrag</th><th>Investoren</th></tr>{rr}</table>
<h2>Gründer / Management</h2><p>{H(', '.join(m.split(' (')[0] for m in c.mds))}</p>"""))
    # annual reports
    for c in [x for x in DE if x.rev][:5]:
        rev = c.rev
        net = int(rev * R.uniform(.02, .07))
        bs = int(rev * R.uniform(.5, .9))
        jobs.append((f"annual-reports/{slug(c.brand)}-jahresabschluss-2025.pdf", f"""<div class=hd><div class=logo>Jahresabschluss zum 31.12.2025</div><div class=small>{H(c.legal)} · {c.city}</div></div>
<h2>Gewinn- und Verlustrechnung (Kurzfassung)</h2><table><tr><th></th><th>2025 (€)</th><th>2024 (€)</th></tr><tr><td>Umsatzerlöse</td><td>{rev:,}</td><td>{int(rev / R.uniform(1.03, 1.15)):,}</td></tr><tr><td>Personalaufwand</td><td>{int(rev * .32):,}</td><td>{int(rev * .30):,}</td></tr><tr><td>Jahresüberschuss</td><td>{net:,}</td><td>{int(net / R.uniform(.8, 1.3)):,}</td></tr><tr><td>Bilanzsumme</td><td>{bs:,}</td><td>{int(bs / 1.06):,}</td></tr></table>
<h2>Anhang</h2><p>Durchschnittliche Zahl der Arbeitnehmer: {c.emp + R.randint(-6, 6)}. Geschäftsführung: {H(', '.join(m.split(' (')[0] for m in c.mds))}. Sitz: {c.street}, {c.plz} {c.city}. {c.reg}.</p><p class=small>Fiktive Beispieldaten.</p>"""))
    # attendee list, 2 columns
    names = [(full(p, 2), p["title_site"], p["co"].brand) for p in R.sample(PERSONS, 30)]
    FN, LN = ["Sven", "Nadine", "Cem", "Birgit", "Olaf", "Tanja", "Rudi", "Hanna", "Kai", "Vera"], ["Lorenz", "Pohl", "Yildiz", "Marx", "Stein", "Falk", "Brandl", "Eder", "Lund", "Roth"]
    names += [(f"{R.choice(LN)}, {R.choice(FN)}", R.choice(["Einkauf", "Disposition", "Vertrieb", "IT"]), R.choice(FAIR_DECOYS)[0]) for _ in range(30)]
    R.shuffle(names)
    li = "".join(f"<p style='margin:3px 0'><b>{H(n)}</b><br><span class=small>{H(t)} · {H(co)}</span></p>" for n, t, co in names)
    jobs.append(("trade-fair/teilnehmerliste.pdf", f"<div class=hd><div class=logo>Logistik Summit Nord 2026</div><div class=small>Teilnehmerliste (nur mit Einwilligung) · Stand 20.11.</div></div><div class=two>{li}</div>"))
    # directory
    ent = "".join(f"<p style='margin:4px 0'><b>{H(c.legal)}</b> · {c.street}, {c.plz} {c.city} · Tel. {phone(c.tel, R.randint(0, 5))}{'' if R.random() > .4 else ' · Fax ' + phone(c.tel + '9', 1)}<br><span class=small>{c.industry}</span></p>" for c in R.sample(DE, 14))
    jobs.append(("directories/branchenbuch-nord-2026.pdf", f"<div class=hd><div class=logo>Branchenbuch Nord 2026</div><div class=small>Auszug · Wirtschaft &amp; Handel</div></div><div class=two>{ent}</div>"))
    # newsletter
    n1 = "".join(f"<li><b>{H(c.brand)}</b> ({c.city}): {c.funding[-1][0]}-Runde über {eur_short(c.funding[-1][2], R.randint(0, 4))}, Lead: {H(c.funding[-1][3][0])}.</li>" for c in [x for x in COS if x.funding][:6])
    jobs.append(("newsletters/dach-startup-weekly-kw49.pdf", f"<div class=hd><div class=logo>DACH Startup Weekly</div><div class=small>KW 49 / 2026</div></div><h2>Finanzierungen der Woche</h2><ul>{n1}</ul><h2>Personalien</h2><ul><li>Tarek Haddad: von Quellwerk zu Kolibri Pay (Enterprise Sales)</li><li>Elena Brandt-Wolf (Quirin Capital) verstärkt den Beirat von Marlowe Health.</li></ul><h2>Warnsignal</h2><p>Vektor Mobility: Liquiditätsengpass, Gläubigertreffen am 18.12.</p>"))
    render(jobs)
    render([("exports/leadscout-leadliste-export.pdf", lead_html)], landscape=True)


# ============================================================================ Excel
HF = PatternFill("solid", fgColor="1F3864")
HFONT = Font(bold=True, color="FFFFFF")


def style(ws, widths, hdr_row=1, freeze=True):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for c in ws[hdr_row]:
        c.fill, c.font = HF, HFONT
        c.alignment = Alignment(wrap_text=True, vertical="center")
    if freeze:
        ws.freeze_panes = ws.cell(row=hdr_row + 1, column=1)
    ws.auto_filter.ref = f"A{hdr_row}:{get_column_letter(ws.max_column)}{ws.max_row}"


def save(wb, path):
    p = OUT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    wb.save(p)


def excels():
    # 1. LeadScout export
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(["Vorname", "Nachname", "Position", "Unternehmen", "Standort", "Branche", "Profil-Link", "Kontaktgrad", "Gespeichert am", "Notiz"])
    for p in PERSONS:
        c = p["co"]
        ws.append([p["first"], p["last"], p["title_li"], c.brand if R.random() > .4 else c.legal, p["loc"], c.industry.split(" /")[0],
                   f"https://leadscout.example/lead/{p['id'].lower()}", R.choice(["1", "2", "2", "3"]), TODAY - timedelta(days=R.randint(1, 90)),
                   R.choice(["", "", "Summit", "Replied", "dupe?"])])
    for r in ws.iter_rows(min_row=2, min_col=9, max_col=9):
        r[0].number_format = "DD.MM.YYYY"
    style(ws, [14, 16, 34, 26, 20, 22, 36, 11, 14, 16])
    ws2 = wb.create_sheet("Accounts")
    ws2.append(["Account", "Domain", "Mitarbeiter (Band)", "Hauptsitz", "Wachstum 12M", "Offene Stellen"])
    for c in COS:
        ws2.append([c.brand, c.domain if R.random() > .3 else "", f"{max(1, c.emp - 15)}-{c.emp + 25}", c.city, R.randint(-5, 35) / 100, R.randint(0, 12)])
    for r in ws2.iter_rows(min_row=2, min_col=5, max_col=5):
        r[0].number_format = "0%"
    style(ws2, [24, 26, 18, 18, 14, 14])
    save(wb, "excel/leadscout-export-2026-12.xlsx")

    # 2. FundTrack Pro: 3 sheets (needs joining)
    wb = Workbook()
    ws = wb.active
    ws.title = "Organizations"
    ws.append(["Org ID", "Name", "Website", "HQ", "Founded", "Employees", "Total raised (USD)", "Status"])
    ids = {}
    for i, c in enumerate([x for x in COS if x.funding or R.random() > .6], 1):
        oid = f"ORG-{1000 + i}"
        ids[c.key] = oid
        ws.append([oid, c.brand, c.domain, f"{c.city}, {c.country}", c.founded, f"{max(1, c.emp - 10)}-{c.emp + 20}", round(sum(f[2] for f in c.funding or []) * USD) or None, "Active"])
    for r in ws.iter_rows(min_row=2, min_col=5, max_col=5):
        r[0].number_format = "YYYY-MM-DD"
    for r in ws.iter_rows(min_row=2, min_col=7, max_col=7):
        r[0].number_format = '"$"#,##0'
    style(ws, [11, 24, 26, 22, 12, 12, 18, 10])
    ws2 = wb.create_sheet("Rounds")
    ws2.append(["Org ID", "Type", "Announced", "Amount", "Currency", "Lead investor"])
    for c in COS:
        for f in c.funding or []:
            if c.key in ids and R.random() > .1:
                ws2.append([ids[c.key], f[0], dfmt(f[1], R.choice([3, 1])), f[2] * (0.94 if c.country == "CH" else 1), "CHF" if c.country == "CH" else "EUR", f[3][0]])
    style(ws2, [11, 12, 16, 14, 10, 26])
    ws3 = wb.create_sheet("People")
    ws3.append(["Org ID", "Name", "Role"])
    for c in COS:
        if c.key in ids:
            for p in PEOPLE_BY_CO[c.key][:2]:
                ws3.append([ids[c.key], full(p, R.choice([0, 2])), p["title_li"]])
    style(ws3, [11, 26, 34])
    save(wb, "excel/fundtrack-pro-export.xlsx")

    # 3. Registerportal bulk: normalized sheets
    wb = Workbook()
    ws = wb.active
    ws.title = "Unternehmen"
    ws.append(["Register", "Gericht", "Firma", "Rechtsform", "Stammkapital", "WZ", "Eingetragen"])
    ws2 = wb.create_sheet("Organe")
    ws2.append(["Register", "Name", "Funktion", "Vertretung"])
    ws3 = wb.create_sheet("Anschriften")
    ws3.append(["Register", "Straße", "PLZ", "Ort", "Land"])
    for c in DE:
        ws.append([c.reg, c.court, c.legal, "AG" if "AG" in c.legal else "UG" if "UG" in c.legal else "GmbH & Co. KG" if "KG" in c.legal else "GmbH", c.capital, c.wz, c.founded])
        for m in c.mds:
            ws2.append([c.reg, m.split(" (")[0], "Vorstand" if "AG" in c.legal else "Geschäftsführer", "einzeln"])
        ws3.append([c.reg, c.street, int(c.plz) if R.random() > .5 else c.plz, c.city, "DE"])
    for r in ws.iter_rows(min_row=2, min_col=7, max_col=7):
        r[0].number_format = "DD.MM.YYYY"
    style(ws, [16, 30, 40, 14, 14, 8, 14])
    style(ws2, [16, 30, 18, 14])
    style(ws3, [16, 28, 8, 22, 6])
    save(wb, "excel/registerportal-bulk-extract.xlsx")

    # 4. SummitHub lead retrieval (formatted, merged title)
    wb = Workbook()
    ws = wb.active
    ws.title = "Scans"
    ws.append(["Lead Retrieval – Logistik Summit Nord 2026 · Stand B42 · exportiert 26.11."])
    ws.merge_cells("A1:H1")
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Zeit", "Name", "Firma", "Position", "E-Mail", "Telefon", "Bewertung", "Notiz"])
    for i, p in enumerate(R.sample(PERSONS, 18)):
        ws.append([f"{24 + i % 2}.11. {R.randint(9, 17)}:{R.randint(0, 59):02d}", full(p, R.choice([0, 1, 2])), p["co"].brand, p["title_site"],
                   p["email"] if R.random() > .2 else None, phone(p["phone"], R.randint(0, 5)) if R.random() > .4 else None,
                   R.choice(["🔥", "🔥", "👍", "🧊"]), R.choice(["Preise schicken", "Demo Jan", "CFO einbinden", "", "kennt Marktkorb"])])
    style(ws, [14, 26, 22, 30, 32, 20, 10, 24], hdr_row=2)
    save(wb, "excel/summit-lead-retrieval.xlsx")

    # 5. marketing contact list (hidden col, dupes, mixed)
    wb = Workbook()
    ws = wb.active
    ws.title = "Kontakte Q3"
    ws.append(["Anrede", "Name", "Firma", "E-Mail", "Opt-in", "Quelle", "Letzter Kontakt", "Intern-ID", "Score"])
    pool = R.sample(PERSONS, 22)
    pool += R.sample(pool, 3)  # duplicates
    for p in pool:
        ws.append([R.choice(["Herr", "Frau", ""]), f"{p['first']} {p['last']}".replace("ß", "ss") if R.random() > .8 else f"{p['last']}, {p['first']}", p["co"].legal if R.random() > .5 else p["co"].brand,
                   p["email"].upper() if R.random() > .8 else p["email"], R.choice(["Ja", "Nein", "Double-Opt-In", ""]), R.choice(["Webinar", "Newsletter", "Messe", "Kaltakquise"]),
                   dfmt(TODAY - timedelta(days=R.randint(5, 200)), R.choice([0, 1, 5])), f"M-{R.randint(1000, 9999)}", R.randint(0, 100)])
    ws.column_dimensions["H"].hidden = True
    style(ws, [8, 26, 34, 34, 14, 14, 16, 10, 8])
    ws.sheet_properties.tabColor = "FFC000"
    save(wb, "excel/marketing-kontakte-q3.xlsx")

    # 6. credit batch check
    wb = Workbook()
    ws = wb.active
    ws.title = "Bonitätsprüfung"
    ws.append(["Firma", "Ort", "Register-Nr.", "Score (1-6)", "Limit (€)", "Zahlungsweise", "Prüfdatum"])
    for c in R.sample(DE, 12):
        ws.append([c.legal.upper() if R.random() > .7 else c.legal, c.city, c.reg, c.score or "", {1: 250000, 2: 100000, 3: 40000, 4: 10000, 5: 0}.get(c.score or 2), R.choice(["pünktlich", "ok", "verspätet", ""]), TODAY - timedelta(days=R.randint(5, 60))])
    for r in ws.iter_rows(min_row=2, min_col=5, max_col=5):
        r[0].number_format = "#,##0 €"
    for r in ws.iter_rows(min_row=2, min_col=7, max_col=7):
        r[0].number_format = "DD.MM.YY"
    style(ws, [40, 20, 16, 12, 12, 16, 12])
    save(wb, "excel/bonitaetspruefung-batch-dez.xlsx")

    # 7. target: CRM import template (almost empty)
    wb = Workbook()
    ws = wb.active
    ws.title = "Kontakte-Import"
    ws.append(["Vorname", "Nachname", "E-Mail", "Telefonnummer", "Unternehmen", "Position", "Lifecycle-Phase", "Kontaktbesitzer", "Quelle"])
    ws.append(["Beispiel", "Mustermann", "beispiel@firma.example", "+49 30 1234567", "Musterfirma GmbH", "Geschäftsführer", "lead", "Erik Kiessig", "Messe"])
    style(ws, [14, 16, 28, 18, 24, 22, 16, 16, 12])
    ws2 = wb.create_sheet("Unternehmen-Import")
    ws2.append(["Firmenname", "Domain", "Branche", "Stadt", "Land", "Mitarbeiter", "Telefon"])
    style(ws2, [26, 24, 20, 16, 12, 12, 18])
    save(wb, "excel/_ziel-crm-import-vorlage.xlsx")


def main():
    registerportal()
    leadscout()
    fundtrack()
    company_sites()
    summit_and_news()
    pdfs()
    excels()
    n = sum(1 for f in (OUT).rglob("*") if f.is_file())
    print(f"rich layer done; {n} files total in {OUT}")


if __name__ == "__main__":
    main()
