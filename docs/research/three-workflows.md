# Three workflows, one way of spotting them (plain language)

Research note, 2026-12-12. Not committed. This note sets the LinkedIn × Excel demo aside and uses the three
workflows we actually have to support. It restates the earlier notes (`workflow-forecasting.md`,
`workflow-templates.md`) without jargon.

## 1. The three workflows have the same shape

Each one is: **take one item from a source, carry its details into a target system, mark the item
done, repeat for the next item.**

| | Source (the item) | Target system | Details carried over | Done when |
|---|---|---|---|---|
| **1. Invoices → ERP** | a PDF in the *Invoices* folder (one file) | ERP (web, e.g. Odoo or SAP Fiori, or a desktop app) | supplier, invoice number, date, amount, VAT | the invoice number exists in the ERP, or the file was moved to a *Done* folder |
| **2. Leads → CRM** | a row in the leads Excel sheet | CRM (web, e.g. Salesforce or HubSpot) | name, email, company, phone | the contact exists in the CRM, or the row's status says so |
| **3. Market outreach** | a row in the leads Excel sheet | LinkedIn-like site | name (to search), then a message | message sent, row marked *Sent* |

Why this matters: we do not build one detector per app. We describe each workflow as a short
**recipe** (data), and one matcher handles all of them. The recipes are already learned and stored;
adding workflow 4 means loading its recipe, not writing new code.

## 2. Each workflow as a recipe

A recipe lists the steps in plain terms, which item it works on, what links the source to the target, and how we know it is done.

**Workflow 1: invoice into ERP**
1. Open a PDF from the *Invoices* folder (Finder → Preview or Acrobat).
2. Switch to the ERP and open "new vendor bill" (or similar).
3. Fill supplier, invoice number, date, amount, VAT. Copied **or typed**: both count.
4. Save. Optionally move the PDF to *Done*.
- **The item** is the file. We know which file from the document window's file path, so no guessing.
- **The link** between source and target: a value typed or pasted into an ERP field equals a value
  in *that* PDF (we read the PDF's text directly from the file). An invoice number or amount match is
  very strong evidence.
- **Hard parts**: Preview shows the PDF as a picture to the accessibility system, so we read the file
  itself instead. Scanned invoices need text recognition (OCR). An ERP running in remote desktop or
  Citrix shows no accessibility info (see §4).

**Workflow 2: lead into CRM**
1. Select a lead row in Excel.
2. Switch to the CRM, "new contact".
3. Fill name, email, company, phone from the row.
4. Save; maybe mark the row in Excel.
- **The item** is the row.
- **The link**: CRM field values equal the row's cells.
- **Done check**: the CRM shows the contact, or the row status changed.

**Workflow 3: market outreach** (today's demo)
1. Select a lead row, copy the name.
2. Search the person on the LinkedIn-like site, open the profile.
3. Write and send a message.
4. Mark the row *Sent*.
- **The item** is the row.
- **The link**: the copied name is pasted into the search box.

## 3. Telling them apart, as early as possible

- **Workflow 1** is clear from the first step: a PDF from the *Invoices* folder plus the ERP. The
  offer can come after the first field is filled for the first invoice ("I can do this one and the
  other 11 invoices").
- **Workflows 2 and 3 start the same way** (a row in the leads sheet). So the system **waits** and
  says nothing until the first sign of the target:
  - the user switches to the CRM → workflow 2; to the LinkedIn-like site → workflow 3;
  - or the first value carried over: an email going into a CRM field points to 2, a name going into
    a search box points to 3.

  The sheet itself can help: which sheet or column the user works in (e.g. a *CRM status* column vs an
  *Outreach status* column).
- Before the workflows go live, we compare all recipes against each other once and write down "the
  earliest step where each one is distinct". That is the earliest an offer can ever come, and it
  shows which pairs (2 and 3 here) need the extra wait.

The rest is as before:
- The quick matcher scores every step against all recipes, and a step that fits no recipe costs a little.
- When unsure, it asks the AI one short question ("CRM entry or outreach, or neither?").
- A user who wanders off does not lose the half-done item. The pet offers to finish when they
  leave, and shows "you were here" when they come back.
- On approval, the computer-use agent finishes the remaining items.

## 4. Reading any app the same way (web and Mac apps)

**One reader for everything: the operating system's accessibility system.** macOS (AX), Windows (UI
Automation) and Linux (AT-SPI) each describe what is on screen as a tree of elements: "button
*Save*", "text field *Invoice number*, value 2024-117", "cell B5". Screen readers use it, so most
apps support it.

**Web pages come through the same door.** Browsers translate every page into that same tree,
following a W3C standard (Core-AAM / HTML-AAM: how HTML and ARIA elements map to the Mac, Windows
and Linux accessibility roles). A *Save* button on the ERP website and a *Save* button in a Mac app
both arrive as "button, Save". One reader, no special web code needed.

How to set it up on macOS:
1. **Turn on the browser's tree.** Chrome only builds its accessibility tree when an assistive tool
   asks. Either set `AXEnhancedUserInterface` on Chrome's window, or start Chrome with
   `--force-renderer-accessibility` (our demo Chrome is started by `demo/chrome.sh`, so the flag is
   easy to add). Electron apps (many desktop CRMs) use the `AXManualAccessibility` attribute.
2. **Listen, don't scan.** Subscribe to accessibility notifications (focus changed, value changed,
   selected text changed, window opened). Then read only the focused element and a few parents (its
   form, its label). Reading a whole app's tree on macOS takes seconds; reading one element is instant.
3. **Turn every element into the same step format**: app, window/document (title, file path, URL),
   element kind (button, text field, cell, link), its label, the field it belongs to, the value
   (masked), and the action (click, type, copy, paste, save).
4. **Add extra detail where an app offers it**, as an addition, not a requirement:
   - web: the page address and stable element ids (we already read the DOM via Chrome's debugging port);
   - Excel: sheet, column header, row (we already read this);
   - documents: the open file's path, so the PDF text can be read directly;
   - clipboard: what was copied from where.
5. **Fallback for apps that show nothing**:
   - Remote desktop or Citrix, some old Java or SAP GUI screens, and canvas apps expose no tree.
   - There: take a screenshot cropped around the click and read it with OCR or a vision model that
     rebuilds the tree from pixels (Screen2AX does this for macOS). Use this only at the moment of an
     action, not continuously.
   - SAP GUI also has its own scripting interface, if the company allows it.

Tools that already do this:
- `cua-driver` (already used by our CUA agent) reads accessibility trees on macOS, Windows and Linux.
- `xa11y` is one Python/Rust API over Mac AX, Windows UI Automation and Linux AT-SPI.

Permissions on macOS: Accessibility, and on newer versions Screen Recording. Privacy stays as now:
watch only allowlisted apps, mask values, never read password fields.

## 5. Old words → plain words

| Earlier notes said | Means |
|---|---|
| fast line, profile-HMM spotter | quick matcher: scores each step against every recipe, instantly, no AI |
| slow line, LLM verifier | AI double-check: asked one short question only when the matcher is unsure |
| template, process tree | recipe: the steps of a workflow, which may repeat, which may be skipped, which order is free |
| hypothesis | a guess: "the user is doing workflow 2 on row 5, at step 3" |
| checkpoint | progress check: something we can see is true (contact saved, status says *Sent*) |
| data-flow edge | link: the same value appears in the source and in the target |
| suspend / resume | paused guess when the user wanders off, picked up again when they return |
| shared memory, learning loops | the matcher keeps the AI's past answers and gets better, so the AI is asked less over time |

## Sources

- W3C Core Accessibility API Mappings (how web roles map to Mac AX, Windows UIA, Linux ATK): https://www.w3.org/TR/2023/CRD-core-aam-1.2-20231012/ ; HTML-AAM: https://www.w3.org/TR/2021/WD-html-aam-1.0-20210810
- Chromium accessibility overview (tree built only when assistive tech is detected; `AXEnhancedUserInterface`; `--force-renderer-accessibility`): https://chromium.googlesource.com/chromium/src/+/HEAD/docs/accessibility/overview.md ; how it works: https://chromium.googlesource.com/chromium/src/+/main/docs/accessibility/browser/how_a11y_works_3.md
- Electron accessibility (`AXManualAccessibility`): https://electronjs.org/docs/latest/tutorial/accessibility
- macOS accessibility notifications (AXObserver; focus and value changed): https://docs.rs/crate/axuielement/latest/source/src/ax_observer.rs ; Apple accessibility-dev list: https://lists.apple.com/archives/accessibility-dev/2002/Nov/msg00081.html
- xa11y, one API over AX / UIA / AT-SPI: https://pypi.org/project/xa11y/ ; design notes (macOS reads one attribute at a time, whole trees take seconds): https://crowecawcaw.github.io/general/2026/05/30/accessibility-for-computer-use.html
- Screen2AX, rebuilding macOS accessibility from screenshots: https://arxiv.org/abs/2507.16704
- Citrix and SAP GUI limits, OCR fallback, SAP GUI scripting: https://docs.uipath.com/studio/standalone/latest/user-guide/about-automating-citrix-technologies , https://forum.uipath.com/t/sap-automation-in-citrix-a-virtual-environment/9443 , https://docs.uipath.com/studio/docs/sap-wingui-configuration-steps
