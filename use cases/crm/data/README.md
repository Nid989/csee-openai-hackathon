# CRM source data (synthetic, intentionally messy)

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
