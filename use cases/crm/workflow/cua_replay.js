// cua-driver replay of the workflow "Fennel & Quart -> CRM" (see WORKFLOW.md).
// Body of an async function for the `run_script` tool; run it with ./run_cua_replay.sh, which fills in __ROOT__
// (url-encoded path of "use cases/crm") and __PHASE__ ("company" | "contacts") and tiles the windows
// (CRM on the left half, the source page on the right half).
//
// What the viewer sees for every data point, like a human GTM person:
//   1. open the source page            2. MARK the text (triple-click = native selection highlight, held ~1 s)
//   3. cmd+C                           4. click the CRM field    5. cmd+V    6. fix what the paste brought along
//
// Learned from live runs: no keystrokes into the address bar (Chrome demands focus -> window_not_key), so pages open with
// launch_app + --new-window and the window is found by diffing list_windows; Chrome builds its web accessibility tree after
// a first read, so reads retry; click/hotkey run with delivery_mode "foreground" because Chrome drops background key events
// and ignores background mouse selection.

const ROOT = "file://__ROOT__";
const PHASE = "__PHASE__";
const CHROME = "com.google.Chrome";
const FINDER_TITLE = "__FINDER__";                 // the Finder window run_cua_replay.sh opened on the registry folder
const MARK_MS = 1000;                            // how long the selection stays visible before copying

const windows = async () => (await cua.call("list_windows", { app: "Google Chrome" })).windows || [];

async function openWindow(url) {
  const before = new Set((await windows()).map((w) => w.window_id));
  await cua.call("launch_app", { bundle_id: CHROME, creates_new_application_instance: true, additional_arguments: ["--new-window", url] });
  for (let i = 0; i < 30; i++) {
    await cua.sleep(300);
    const w = (await windows()).find((x) => !before.has(x.window_id) && x.title);
    if (w) { await cua.sleep(500); return { id: w.window_id, pid: w.pid, app: await cua.getApp({ pid: w.pid, windowId: w.window_id }) }; }
  }
  throw new Error("Chrome window did not appear for " + url);
}
async function findWindow(titleRe) {
  const w = (await windows()).find((x) => titleRe.test(x.title));
  if (!w) throw new Error("no window titled " + titleRe);
  return { id: w.window_id, pid: w.pid, app: await cua.getApp({ pid: w.pid, windowId: w.window_id }) };
}

// text rows of a page (static text + headings), retried while Chrome has not built the tree yet
async function rows(win, needle, exact = false) {
  for (let i = 0; i < 8; i++) {
    const all = [...(await win.app.query({ role: "statictext" })), ...(await win.app.query({ role: "heading" }))];
    const hit = all.filter((r) => exact ? (r.value || r.label || "").trim() === needle : (r.value || r.label || "").includes(needle));
    if (hit.length) return hit;
    if (exact) { const t = (await win.app.query({ text: needle })).filter((r) => (r.value || r.label || "").trim() === needle); if (t.length) return t; }
    await win.app.getState({ query: needle, include_screenshot: false });
    await cua.sleep(500);
  }
  throw new Error("not found on page: " + needle);
}

// element frame (screen points) -> window-local screenshot pixels, which is what pixel clicks take
async function toPixels(win, frame, fx = 0.5) {
  const st = await win.app.getState({ max_elements: 400 });          // default screenshot: refreshes the pixel context
  const b = (await windows()).find((x) => x.window_id === win.id).bounds;
  const s = b.width / st.screenshot_width;
  return [Math.round((frame.x + frame.w * fx - b.x) / s), Math.round((frame.y + frame.h / 2 - b.y) / s)];
}
async function toPixelsIn(win, frame, appName, fx = 0.5) {
  const st = await win.app.getState({ max_elements: 400 });
  const b = (await cua.call("list_windows", { app: appName })).windows.find((x) => x.window_id === win.id).bounds;
  const s = b.width / st.screenshot_width;
  return [Math.round((frame.x + frame.w * fx - b.x) / s), Math.round((frame.y + frame.h / 2 - b.y) / s)];
}
const click = (win, x, y, count = 1) => cua.call("click", { pid: win.pid, window_id: win.id, x, y, count, delivery_mode: "foreground" });
const hotkey = (win, keys) => cua.call("hotkey", { pid: win.pid, window_id: win.id, keys, delivery_mode: "foreground" });

// mark + copy: select the text of the element containing `needle`, hold it so the highlight is visible, cmd+C.
//   mode "line" (default): triple-click = the whole line/paragraph (may drag a neighbour along, like a real user's)
//   mode "word": double-click on `word` inside the text      mode "drag": press-drag over exactly this element's text
// Returns the marked text.
async function copyFrom(win, needle, { mode = "line", word, exact = false } = {}) {
  let [row] = await rows(win, needle, exact);
  for (let i = 0; i < 12; i++) {                  // bring it into view first (footers, long pages)
    const b = (await windows()).find((x) => x.window_id === win.id).bounds;
    const y = row.frame.y - b.y;
    if (y > 150 && y < b.height - 70) break;
    await cua.call("scroll", { pid: win.pid, window_id: win.id, direction: y < 150 ? "up" : "down", amount: 8, delivery_mode: "foreground" });
    await cua.sleep(500);
    [row] = await rows(win, needle, exact);
  }
  const text = (row.value || row.label).trim();
  const f = row.frame;
  if (mode === "drag") {
    const [x0, y] = await toPixels(win, f, 0);
    const [x1] = await toPixels(win, f, 1);
    await cua.call("drag", { pid: win.pid, window_id: win.id, from_x: x0 + 1, from_y: y, to_x: x1 - 1, to_y: y, delivery_mode: "foreground" });
  } else {
    const fx = mode === "word" ? (text.indexOf(word) + word.length / 2) / text.length : 0.5;
    const [x, y] = await toPixels(win, f, fx);
    await click(win, x, y, mode === "word" ? 2 : 3);
  }
  await cua.sleep(MARK_MS);                      // the highlighted text is the "mark" in the video
  await hotkey(win, ["cmd", "c"]);
  await cua.sleep(250);
  console.log("copied", JSON.stringify(text));
  return text;
}


// ---- realistic side steps -------------------------------------------------------------------------------------------
// type into the focused window (foreground, like a person at the keyboard)
async function typeText(win, text) {
  try { await cua.call("type_text", { pid: win.pid, window_id: win.id, text, delivery_mode: "foreground" }); }
  catch (e) { await cua.call("type_text", { pid: win.pid, window_id: win.id, text }); }
}
const press = (win, key) => cua.call("press_key", { pid: win.pid, window_id: win.id, key, delivery_mode: "foreground" });

// "just google it": open google.com in a new window, click the search box, type the query, press Enter
async function googleSearch(query) {
  const g = await openWindow("https://www.google.com/?hl=de");
  for (let i = 0; i < 6; i++) {                                    // EU cookie wall: decline and carry on
    await g.app.getState({ max_elements: 300, include_screenshot: false });
    const no = (await g.app.query({ role: "button" })).find((b) => /^(Alle ablehnen|Ablehnen)$/.test(b.label || ""));
    if (no) { await g.app.click(no.element_token); await cua.sleep(800); break; }
    if ((await g.app.query({ name: "Suche" })).some((x) => x.role !== "AXStaticText")) break;
    await cua.sleep(500);
  }
  const box = (await g.app.query({ name: "Suche" })).find((x) => x.role !== "AXStaticText");
  if (!box) throw new Error("no google search box");
  const [x, y] = await toPixels(g, box.frame, 0.4);
  await click(g, x, y);
  await cua.sleep(400);
  await typeText(g, query);
  await cua.sleep(700);
  await press(g, "return");
  await rows(g, "ergebnisse");                                   // results are in
  console.log("googled", JSON.stringify(query));
  return g;
}

// "open the file from Finder": select the file, right-click -> Öffnen mit -> Google Chrome. run_cua_replay.sh leaves Finder
// frontmost with this window key, and a browser window as the last-used Chrome window: Chrome opens the file as a tab there.
async function openFromFinder(fileName) {
  const fin = (await cua.call("list_windows", { app: "Finder" })).windows.find((w) => w.title === FINDER_TITLE);
  if (!fin) throw new Error("no Finder window titled " + FINDER_TITLE + " (run_cua_replay.sh opens it)");
  const f = { id: fin.window_id, pid: fin.pid, app: await cua.getApp({ pid: fin.pid, windowId: fin.window_id }) };
  for (let i = 0; i < 6; i++) {
    await f.app.getState({ max_elements: 300, include_screenshot: false });
    if ((await f.app.query({ role: "cell", name: fileName })).length) break;
    await cua.sleep(400);
  }
  const cell = (await f.app.query({ role: "cell", name: fileName }))[0];
  if (!cell) throw new Error("file not visible in Finder: " + fileName);
  const [x, y] = await toPixelsIn(f, cell.frame, "Finder", 0.2);
  await click(f, x, y);                                            // select the row
  await cua.sleep(700);
  await cua.call("right_click", { pid: f.pid, window_id: f.id, x, y, delivery_mode: "foreground" });
  await cua.sleep(900);
  await f.app.getState({ max_elements: 700, include_screenshot: false });
  await f.app.click((await f.app.query({ role: "menuitem", name: "Öffnen mit" }))[0].element_token);
  await cua.sleep(900);
  await f.app.getState({ max_elements: 800, include_screenshot: false });
  await f.app.click((await f.app.query({ role: "menuitem", name: "Google Chrome" }))[0].element_token);
  await cua.sleep(2500);
  console.log("opened from Finder", fileName);
}

// paste into the CRM form field behind `label`; returns what ended up in the field
async function fieldRow(crm, label) {
  for (let i = 0; i < 6; i++) {
    await crm.app.getState({ max_elements: 400, include_screenshot: false });   // fresh tokens
    const r = [...(await crm.app.query({ name: label })), ...(await crm.app.query({ name: label + " *" }))].find((x) => x.role !== "AXStaticText");
    if (r) return r;
    await cua.sleep(300);
  }
  throw new Error("no input for label: " + label);
}
async function pasteInto(crm, label) {
  for (let attempt = 1; attempt <= 3; attempt++) {
    const before = ((await fieldRow(crm, label)).value || "").trim();
    const r = await fieldRow(crm, label);
    const [x, y] = await toPixels(crm, r.frame, 0.3);
    await click(crm, x, y);
    await hotkey(crm, ["cmd", "v"]);
    await cua.sleep(350);
    const v = ((await fieldRow(crm, label)).value || "").trim();
    console.log("pasted into", label, "->", JSON.stringify(v));
    if (v && v !== before) return v;
    console.log("paste did not land, retry", attempt);
  }
  throw new Error("paste into " + label + " failed");
}
async function setField(crm, label, value) {    // the "fix what the paste brought along" step
  const r = await fieldRow(crm, label);
  try { await crm.app.setValue(r.element_token, value); }
  catch (e) { await crm.app.setValue({ role: r.role, name: r.label }, value); }   // token went stale (window was re-tiled): address by role + label
}
async function clickByName(crm, role, name, nth = 0) { await crm.app.click({ role, name, nth }); await cua.sleep(500); }
async function clickLast(crm, role, name) {
  const r = await crm.app.query({ role, name });
  if (!r.length) throw new Error("no " + role + " '" + name + "'");
  await crm.app.click(r[r.length - 1].element_token);
  await cua.sleep(600);
}

// ---- tab-based browsing in ONE browser window (right half), like the recorded human workflows -----------------------
async function browserWin() {
  const w = (await windows()).filter((x) => x.title && !/Ship IT CRM/.test(x.title) && x.bounds.x > 100).sort((a, b) => b.window_id - a.window_id)[0];
  if (!w) throw new Error("no browser window on the right half");
  return { id: w.window_id, pid: w.pid, app: await cua.getApp({ pid: w.pid, windowId: w.window_id }) };
}
// new tab, type into the address bar (search or URL), Enter
async function newTab(br, text) {
  await hotkey(br, ["cmd", "t"]); await cua.sleep(800);
  await typeText(br, text); await cua.sleep(600);
  await press(br, "return"); await cua.sleep(3500);
  console.log("tab:", text);
}
// type a query into the search box of the Google page that is open in this window
async function searchHere(br, query) {
  for (let i = 0; i < 14; i++) {
    if (i === 6) { await hotkey(br, ["cmd", "r"]); await cua.sleep(2500); }   // blank page: reload once
    await br.app.getState({ max_elements: 300, include_screenshot: false });
    const no = (await br.app.query({ role: "button" })).find((b) => /^(Alle ablehnen|Ablehnen)$/.test(b.label || ""));
    if (no) { await br.app.click(no.element_token); await cua.sleep(800); break; }
    if ((await br.app.query({ name: "Suche" })).some((x) => x.role !== "AXStaticText")) break;
    await cua.sleep(500);
  }
  const box = (await br.app.query({ name: "Suche" })).find((x) => x.role !== "AXStaticText");
  const [x, y] = await toPixels(br, box.frame, 0.4);
  await click(br, x, y); await cua.sleep(400);
  await typeText(br, query); await cua.sleep(700);
  await press(br, "return");
  await rows(br, "ergebnisse");
  console.log("googled", JSON.stringify(query));
}
const linkWith = async (g, re, role = "link") => {
  for (let i = 0; i < 5; i++) {
    await g.app.getState({ max_elements: 900, include_screenshot: false });
    const l = (await g.app.query({ role })).find((x) => (typeof re === "function" ? re(x.label || "") : re.test(x.label || "")));
    if (l) return l;
    await cua.sleep(700);
  }
  return null;
};
async function follow(br, re, role = "link") {
  const l = await linkWith(br, re, role);
  if (!l) throw new Error("no " + role + " matching " + re);
  await br.app.click(l.element_token); await cua.sleep(3500);
}
// the address bar: click it (selects the URL), cmd+C, Esc. Returns the URL
async function copyAddress(br) {
  const bar = (await br.app.query({ name: "Adress- und Suchleiste" }))[0];
  const [bx, by] = await toPixels(br, bar.frame, 0.5);
  await click(br, bx, by); await cua.sleep(900);
  await hotkey(br, ["cmd", "c"]); await cua.sleep(500);
  await press(br, "escape");
  return bar.value || "";
}
const mark = (half, label) => console.log("STEP|" + Date.now() + "|" + half + "|" + label);
async function crmCompanyForm(crm) {
  await clickByName(crm, "link", "Unternehmen");
  await clickByName(crm, "button", "Erstellen", 0);
  await clickByName(crm, "button", "Unternehmen");
  await cua.sleep(600);
}
async function crmContactForm(crm) {
  await clickByName(crm, "button", "Erstellen", 0);
  await clickByName(crm, "button", "Kontakt");
  await cua.sleep(600);
}

const got = {};

if (PHASE === "company") {
  // The GTM person has the registry export as files. Side step: open it from Finder (right-click > Open with > Chrome) ...
  await openFromFinder("fennel-quart-software-gmbh.html");
  let src = await findWindow(/Fennel & Quart Software GmbH/);
  await cua.sleep(1200);
  // ... then open the CRM next to it, with the company form ready, so every copy has somewhere to go
  const crm = await openWindow(ROOT + "/fake-crm/index.html?reset=1");
  await rows(crm, "Guten Tag");
  await clickByName(crm, "link", "Unternehmen");
  await clickByName(crm, "button", "Erstellen", 0);
  await clickByName(crm, "button", "Unternehmen");
  await cua.sleep(600);

  // register: legal name (marked with its "aktiv" badge), address line, industry
  got.copiedName = await copyFrom(src, "Fennel & Quart Software GmbH");
  got.legal = (await pasteInto(crm, "Name des Unternehmens")).replace(/\s*aktiv$/, "");
  await setField(crm, "Name des Unternehmens", got.legal);

  await copyFrom(src, "04229");
  got.city = (await pasteInto(crm, "Ort")).replace(/^\d{5}\s+/, "");
  await setField(crm, "Ort", got.city);

  await copyFrom(src, "Developer tools");
  got.industry = (await pasteInto(crm, "Branche")).replace(/\s*\(WZ.*$/, "");
  await setField(crm, "Branche", got.industry);
}
if (PHASE === "company2") {
  const crm = await findWindow(/Ship IT CRM/);

  // funding database: domain
  let src = await openWindow(ROOT + "/data/sites/fundtrack/org/fennel-quart.html");
  await copyFrom(src, "fennelquart.dev");
  got.domain = await pasteInto(crm, "Domainname");

  // company website: headcount (one word inside a sentence), phone (a line that drags its neighbour along)
  src = await openWindow(ROOT + "/data/sites/company-sites/fennelquart.dev/index.html");
  await copyFrom(src, "Mitarbeiter", { mode: "word", word: "14" });
  got.employees = ((await pasteInto(crm, "Anzahl der Mitarbeiter")).match(/\d+/) || [""])[0];
  await setField(crm, "Anzahl der Mitarbeiter", got.employees);

  src = await openWindow(ROOT + "/data/sites/company-sites/fennelquart.dev/kontakt.html");
  await copyFrom(src, "Telefon");
  got.phone = ((await pasteInto(crm, "Telefonnummer")).match(/Telefon\s*([+\d][\d\s\/()+-]*\d)/) || [])[1];
  await setField(crm, "Telefonnummer", got.phone);

  await clickLast(crm, "button", "Erstellen");     // save the company
}

if (PHASE === "contacts") {
  const crm = await findWindow(/Ship IT CRM/);
  const team = await openWindow(ROOT + "/data/sites/company-sites/fennelquart.dev/team.html");
  got.people = [];
  for (const [i, [name, handle]] of [["Tobias Fennel", "tobias"], ["Rahel Quart", "rahel"]].entries()) {
    await clickByName(crm, "button", "Erstellen", 0);
    await clickByName(crm, "button", "Kontakt");
    await cua.sleep(600);
    // team page: name, then the obfuscated e-mail "name [at] domain"
    await copyFrom(team, name, { mode: "drag" });   // cards are inline blocks: a triple-click would drag the neighbour card along
    const full = await pasteInto(crm, "Vorname");
    const [first, ...rest] = full.split(/\s+/);
    await setField(crm, "Vorname", first);
    await setField(crm, "Nachname", rest.join(" "));
    await copyFrom(team, handle + " [at]", { mode: "drag" });
    const m = (await pasteInto(crm, "E-Mail")).match(/([\w.+-]+)\s*\[at\]\s*([\w.-]+)/);
    const email = m[1] + "@" + m[2];
    await setField(crm, "E-Mail", email);
    // lead tool: "Co-Founder / CEO bei Fennel & Quart" -> job title
    const lead = await openWindow(ROOT + "/data/sites/leadscout/lead/c0" + (16 + i) + ".html");
    await copyFrom(lead, " bei");
    const title = (await pasteInto(crm, "Jobbezeichnung")).replace(/\s+bei\s.*$/, "");
    await setField(crm, "Jobbezeichnung", title);
    // company + source are dropdowns: pick, no copy needed
    await crm.app.setValue({ role: "popupbutton", name: "Unternehmen" }, "Fennel & Quart Software GmbH");
    await crm.app.setValue({ role: "popupbutton", name: "Quelle" }, "LinkedIn");
    for (const [l, v] of [["Vorname", first], ["Nachname", rest.join(" ")], ["E-Mail", email], ["Jobbezeichnung", title]]) await setField(crm, l, v);
    await clickLast(crm, "button", "Erstellen");
    got.people.push({ first, last: rest.join(" "), email, title });
  }
  // verify: the company page lists both contacts
  await clickByName(crm, "link", "Unternehmen");
  await clickByName(crm, "link", "F& Fennel & Quart Software GmbH", 0);
  await rows(crm, "Kontakte (2)");
}

if (PHASE === "real") {
  // A real company, straight from the public web: google it, read the Wikipedia infobox, visit its website ------
  let crm;
  try { crm = await findWindow(/Ship IT CRM/); }
  catch (e) { crm = await openWindow(ROOT + "/fake-crm/index.html?reset=1"); await rows(crm, "Guten Tag"); }
  await clickByName(crm, "link", "Unternehmen");
  await clickByName(crm, "button", "Erstellen", 0);
  await clickByName(crm, "button", "Unternehmen");
  await cua.sleep(600);

  const g = await googleSearch("SAP SE Wikipedia");
  await cua.sleep(1800);
  await g.app.getState({ max_elements: 700, include_screenshot: false });
  const hit = (await g.app.query({ role: "link" })).find((l) => /de\.wikipedia\.org/.test(l.label || ""));
  if (!hit) throw new Error("no Wikipedia hit in the Google results");
  await g.app.click(hit.element_token);                             // first organic hit: Wikipedia
  await rows(g, "Mitarbeiterzahl");
  await cua.sleep(1200);

  // legal name (infobox heading), headcount (infobox cell)
  await copyFrom(g, "SAP SE", { mode: "drag", exact: true });
  got.realName = await pasteInto(crm, "Name des Unternehmens");
  await copyFrom(g, "weltweit", { mode: "drag" });
  got.realEmployees = ((await pasteInto(crm, "Anzahl der Mitarbeiter")).match(/[\d.]+/) || [""])[0].replace(/\./g, "");
  await setField(crm, "Anzahl der Mitarbeiter", got.realEmployees);
  // city + industry are links in the infobox: type them like someone who just read them
  await setField(crm, "Ort", "Walldorf");
  await setField(crm, "Branche", "Software");
  // the website: click through to the real site and take the domain from the address bar
  await g.app.getState({ max_elements: 1500, include_screenshot: false });
  const site = (await g.app.query({ role: "link" })).find((l) => /^www\.sap\.com$/.test(l.label || ""));
  if (!site) throw new Error("no website link in the infobox");
  await g.app.click(site.element_token);
  await cua.sleep(4000);
  await hotkey(g, ["cmd", "l"]);
  await cua.sleep(700);
  await hotkey(g, ["cmd", "c"]);
  await cua.sleep(500);
  await press(g, "escape");
  got.realDomain = (await pasteInto(crm, "Domainname")).replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/[\/?#].*$/, "");
  await setField(crm, "Domainname", got.realDomain);
  await clickLast(crm, "button", "Erstellen");
}
return got;
