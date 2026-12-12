// Workflow "marble": what Erik did in Workflow.mp4 -- Google the company, read its website + imprint, look the founders up on LinkedIn,
// then create the Unternehmen in the CRM and afterwards the founders as contacts. Helpers come from cua_replay.js.
//   phases: marble-company | marble-felix | marble-christophe
const STEP = PHASE.replace(/^marble-/, "");
const FOUNDERS = {
  felix:      { q: "Felix Roesner Marble Cognition LinkedIn", re: /Felix R/, first: "Felix", last: "Rösner", title: "Co-founder & CEO" },
  christophe: { q: "Christophe Schmit Marble Cognition LinkedIn", re: /Christophe Schmit/, first: "Christophe", last: "Schmit", title: "Co-founder & CTO" },
};
const goImprint = async (br) => { await newTab(br, "marblecognition.com"); const no = await linkWith(br, /^Necessary only$/, "button"); if (no) { await br.app.click(no.element_token); await cua.sleep(700); } await follow(br, /^Imprint$/); };

if (STEP === "company") {
  const crm = await openWindow(ROOT + "/fake-crm/index.html?reset=1");
  await rows(crm, "Guten Tag");
  await crmCompanyForm(crm);
  const br = await openWindow("https://www.google.com/?hl=de");
  // 1. Google the company, open its website, accept only the necessary cookies
  await searchHere(br, "Marble Cognition"); mark("src", "Google the company");
  await follow(br, /https:\/\/(www\.)?marblecognition\.com/);
  const no = await linkWith(br, /^Necessary only$/, "button"); if (no) { await br.app.click(no.element_token); await cua.sleep(800); }
  mark("src", "Open the company website");
  // 2. the imprint (footer link) has the legal name and the address
  await follow(br, /^Imprint$/); mark("src", "Open the imprint");
  await copyFrom(br, "Marble Cognition GmbH", { mode: "line" });
  got.name = (await pasteInto(crm, "Name des Unternehmens")).replace(/\s*GmbH.*$/, "");
  await setField(crm, "Name des Unternehmens", got.name);
  // 3. domain from the address bar
  await copyAddress(br);
  got.domain = (await pasteInto(crm, "Domainname")).replace(/^(https?:\/\/[^\/]+).*$/, "$1/");
  await setField(crm, "Domainname", got.domain);
  mark("crm", "Copy name and domain into the CRM");
  await setField(crm, "Branche", "Tech");
  await setField(crm, "Ort", "München");
  await setField(crm, "Anzahl der Mitarbeiter", "14");
  mark("crm", "Fill in the company");
  await clickLast(crm, "button", "Erstellen"); mark("crm", "Save the company");
}

if (STEP === "felix" || STEP === "christophe") {
  const f = FOUNDERS[STEP];
  const crm = await findWindow(/Ship IT CRM/);
  const br = await browserWin();
  await crmContactForm(crm);
  // LinkedIn: google the person, open the profile, mark the name
  await newTab(br, f.q); mark("src", "Search the founder on LinkedIn");
  await follow(br, (t) => f.re.test(t) && /linkedin/i.test(t));
  await cua.sleep(2500); mark("src", "Open the LinkedIn profile");
  let name = null;
  try {
    const h = (await br.app.query({ role: "heading" })).find((x) => f.re.test(x.value || x.label || ""));
    if (h) { await copyFrom(br, (h.value || h.label).trim(), { mode: "line" }); const v = await pasteInto(crm, "Vorname"); if (f.re.test(v)) name = v; }
  } catch (e) { console.log("profile copy failed:", String(e).slice(0, 100)); }
  const first = f.first, last = f.last;
  await setField(crm, "Vorname", first); await setField(crm, "Nachname", last);
  // contact data: the imprint of the company website
  await goImprint(br); mark("src", "Open the imprint for the e-mail");
  await copyFrom(br, "hello@marblecognition.com", { mode: "line", exact: true });
  const email = ((await pasteInto(crm, "E-Mail")).match(/[\w.+-]+@[\w.-]+\.\w+/) || ["hello@marblecognition.com"])[0];
  await setField(crm, "E-Mail", email);
  await setField(crm, "Jobbezeichnung", f.title);
  await crm.app.setValue({ role: "popupbutton", name: "Unternehmen" }, "Marble Cognition");
  mark("crm", "Fill in the contact");
  await clickLast(crm, "button", "Erstellen"); mark("crm", "Save the contact");
  got.person = { first, last, email, title: f.title };
}
return got;
