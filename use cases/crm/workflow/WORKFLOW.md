# Example workflow: "Fennel & Quart → CRM"

A GTM person got a new target account and has to build the CRM record from sources that each know a
different part of it. The same job takes a human ~10 minutes of tab hopping and retyping.

| # | Source (tab) | What the person reads | Why it is tedious |
|---|---|---|---|
| 1 | `sites/registerportal/firma/fennel-quart-software-gmbh.html` | legal name, court, HRB, address, industry | address is two lines, industry carries a WZ code |
| 2 | `sites/fundtrack/org/fennel-quart.html` | domain, last funding round | date + amount in other formats |
| 3 | `sites/company-sites/fennelquart.dev/` `index`, `kontakt`, `team` | headcount ("rund 14"), phone, **team e-mails written `name [at] domain`** | de-obfuscate, phone format differs from the CRM |
| 4 | `sites/leadscout/` profiles | confirms titles, source = LinkedIn | one profile per person |
| → | `fake-crm/index.html` | **write**: 1 company, 2 contacts linked to it, 1 note with register + funding | 3 forms, 18 fields |

Result checked after the run: company `Fennel & Quart Software GmbH` (Leipzig, 14 employees, `fennelquart.dev`),
`tobias@fennelquart.dev` (Co-Founder / CEO), `rahel@fennelquart.dev` (Co-Founder / CTO), both linked to the company,
note "Quellen: Amtsgericht Leipzig, HRB 38219. FundTrack: … Pre-Seed …".

## Video (done)
**Main video: `video/cua-driver-run/recording.mp4`** (2 min 19 s, whole screen, recorded by cua-driver itself): CRM on the left, the source page on the right; for every data point the text is **marked** (native selection highlight, held ~1 s), copied with cmd+C, pasted with cmd+V into the CRM field, and the leftovers of the paste are fixed (`aktiv`, `(WZ 62.01)`, `[at]`, `Telefon `, `bei …`).
Second video: `video/fennel-quart-to-crm.mp4` (66 s, Playwright, captions + yellow highlights, no real copy/paste).
`video/result.json` holds what was read from the pages and the CRM state read back afterwards.
It is produced by `replay_demo.py` (Playwright, headless Chromium):

```bash
uv run python "use cases/crm/workflow/replay_demo.py"          # ~70 s, rewrites the mp4
uv run python "use cases/crm/workflow/replay_demo.py" --fast   # smoke test, no pauses
```

Values are read from the pages (not hard-coded). The script asserts the CRM ended with the company, 2 contacts and 1 note.

## cua-driver replay (real copy and paste)
`cua_replay.js` is a `run_script` for cua-driver, run in two phases (`company`, `contacts`) by `run_cua_replay.sh`, which also tiles the
windows (CRM left half, each source page right half). Per data point, like a human: open the source page, **mark** the text, cmd+C,
click the CRM field, cmd+V, fix what came along.

| Data point | Source | How it is marked | Paste brings along → fix |
|---|---|---|---|
| Company name | register | triple-click on the heading | `… GmbH aktiv` → drop the badge |
| City | register | triple-click on the address line | `04229 Leipzig` → drop the ZIP |
| Industry | register | triple-click | `Developer tools (WZ 62.01)` → drop the code |
| Domain | funding database | triple-click | clean |
| Employees | company site | double-click on the word `14` inside a sentence | `14` |
| Phone | company site | triple-click | `Telefon 0341-5019228` → drop the label |
| Name, e-mail | team page | press-drag over exactly that text (cards are inline blocks, a triple-click would take the neighbour card along) | e-mail `tobias [at] fennelquart.dev` → `@` |
| Job title | lead tool | triple-click | `Co-Founder / CEO bei Fennel & Quart` → drop `bei …` |

### Status: runs end to end (live run 2026-12-12)
`./run_cua_replay.sh` finished `ok: true` in both phases (about 2.5 min) and ended on the company page showing `Kontakte (2)`. Things the live run taught us (already in the script):
- **`window_not_key`:** never type into Chrome's address bar (cmd+L makes Chrome demand focus). Each page is opened with
  `launch_app` + `--new-window <url>` and the new window is found by diffing `list_windows`.
- **Empty page tree:** Chrome builds its web accessibility tree after the first read, so reads retry.
- **`query({text})` matches whole labels only**, so the script lists all `statictext`/`heading` rows and filters in JS.
- **Labels vs inputs:** `query({name})` also returns the label text; the script skips `AXStaticText` to reach the input.
- **Copy/paste needs the foreground:** Chrome drops background key events and ignores background mouse selection, so mark/copy/paste use
  `delivery_mode:"foreground"` (the window is briefly fronted). The script takes over the Mac while it runs. Scripts cannot call
  `clipboard_read`/`invoke_menu`; success is proven by reading each CRM field after the paste (see the `console` output).
- **Pixel clicks:** element frames are screen points; pixel clicks take window-local screenshot pixels, so the script converts with
  `bounds.width / screenshot_width`.
- **Tiling:** Chrome ignores `--window-size`; a small watcher in `run_cua_replay.sh` calls `set_window_frame` on each new window.
- **Flaky paste:** a paste that does not land is retried (3x) and every field is re-asserted before saving.

```bash
cua-driver permissions grant                     # once; Accessibility + Screen Recording
use\ cases/crm/workflow/run_cua_replay.sh            # run, then close the windows it opened
use\ cases/crm/workflow/run_cua_replay.sh --record --keep   # + cua-driver video (workflow/video/cua-run-<time>/recording.mp4), keep windows
```

## Variants (same CRM target, harder sources)
- **B: Excel + PDF.** Contacts from `data/excel/summit-lead-retrieval.xlsx` (Numbers/Excel window) and credit score from
  `agency-reports/credit/*.pdf` (Preview). Shows cross-app copying, which is what cua-driver is for.
- **C: namesakes.** Qualify "Jens Albrecht" (two different people) or "Hansewerk Logistik vs Hansewerk GmbH" before creating.
  The agent has to ask or decide, and the CRM's duplicate-email check is the safety net.
- **D: stale export.** Start from `sales-navigator/saved-leads-export-*.csv`, notice via LeadScout that Tarek Haddad moved
  to Kolibri Pay, and update instead of creating.
