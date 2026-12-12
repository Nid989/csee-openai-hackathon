/* Seed / test data for the Sprocket CRM (HubSpot-style clone).
   Deterministic: the same data on every reset. All names, companies and
   domains are fictional (.example domains are reserved and never resolve). */
(function () {
  const CONTACT_STAGES = [
    ['subscriber', 'Abonnent'],
    ['lead', 'Lead'],
    ['mql', 'Marketing-qualifizierter Lead'],
    ['sql', 'Vertriebsqualifizierter Lead'],
    ['opportunity', 'Opportunity'],
    ['customer', 'Kunde'],
    ['evangelist', 'Evangelist'],
    ['other', 'Sonstige'],
  ];
  const DEAL_STAGES = [
    ['appointment', 'Termin vereinbart', 0.2],
    ['qualified', 'Qualifiziert zum Kauf', 0.4],
    ['presentation', 'Präsentation geplant', 0.6],
    ['decision', 'Entscheidungsträger involviert', 0.8],
    ['contract', 'Vertrag gesendet', 0.9],
    ['won', 'Abschluss gewonnen', 1],
    ['lost', 'Abschluss verloren', 0],
  ];
  window.CONTACT_STAGES = CONTACT_STAGES;
  window.DEAL_STAGES = DEAL_STAGES;
  window.OWNERS = ['Erik Kiessig', 'Lena Vogel', 'Jonas Berger'];

  window.makeSeed = function (opts) {
    opts = opts || {};
    let seed = 20261212;
    const rnd = () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296;
    const pick = (a) => a[Math.floor(rnd() * a.length)];
    const BASE = Date.UTC(2026, 11, 12, 9, 0);
    const iso = (daysAgo) => new Date(BASE - daysAgo * 86400000).toISOString();
    const day = (offset) => new Date(BASE + offset * 86400000).toISOString().slice(0, 10);
    const slug = (s) =>
      s.toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, '');

    const S = {
      v: 1,
      user: { name: 'Erik Kiessig', first: 'Erik', credits: 0 },
      ui: { breezeOpen: false, collapsed: {}, guideHidden: {}, chats: [], chatId: null },
      companies: [], contacts: [], deals: [], segments: [], forms: [], campaigns: [],
      emails: [], pages: [], posts: [], dashboards: [], workflows: [], tasks: [],
      meetings: [], calls: [], notes: [], apps: [], aeo: { domain: 'sprocket-demo.example', prompts: [] },
    };

    // Dashboards and the app marketplace exist even in an empty account.
    S.dashboards = [
      { id: 'd1', name: 'Vertriebsübersicht', widgets: ['kpi_pipeline', 'kpi_won', 'deals_by_stage', 'top_deals'] },
      { id: 'd2', name: 'Marketing-Performance', widgets: ['contacts_by_stage', 'contacts_by_month', 'email_perf', 'form_subs'] },
      { id: 'd3', name: 'Aktivitäten', widgets: ['tasks_open', 'activity_feed', 'kpi_contacts'] },
    ];
    S.apps = [
      { id: 'a1', name: 'Mailbox-Sync', cat: 'E-Mail', desc: 'Verbindet Ihr Postfach und protokolliert E-Mails automatisch.', on: true },
      { id: 'a2', name: 'Kalender-Sync', cat: 'Meetings', desc: 'Synchronisiert Termine mit Ihrem Kalender.', on: true },
      { id: 'a3', name: 'Slack-Benachrichtigungen', cat: 'Kommunikation', desc: 'Neue Leads und Deal-Updates direkt im Team-Channel.', on: false },
      { id: 'a4', name: 'Buchhaltung Connect', cat: 'Finanzen', desc: 'Überträgt gewonnene Deals als Rechnungen.', on: false },
      { id: 'a5', name: 'Webinar-Tool', cat: 'Marketing', desc: 'Webinar-Anmeldungen werden zu Kontakten.', on: false },
      { id: 'a6', name: 'Daten-Import Plus', cat: 'Daten', desc: 'Importiert Kontakte aus Excel, CSV und anderen CRMs.', on: false },
    ];
    S.workflows = [
      { id: 'w1', name: 'Willkommens-Serie für neue Leads', object: 'contact', trigger: 'form_submitted', enabled: true, enrolled: 18,
        actions: [{ type: 'set_stage', value: 'lead' }, { type: 'create_task', value: 'Neuen Lead innerhalb von 24 h kontaktieren' }, { type: 'wait', value: '2' }, { type: 'send_email', value: 'Willkommen bei Sprocket' }] },
      { id: 'w2', name: 'Lead-Qualifizierung', object: 'contact', trigger: 'stage_changed', enabled: true, enrolled: 7,
        actions: [{ type: 'notify', value: 'Vertrieb informieren' }, { type: 'create_task', value: 'Qualifizierungsgespräch führen' }] },
      { id: 'w3', name: 'Deal gewonnen – Onboarding', object: 'deal', trigger: 'deal_won', enabled: true, enrolled: 4,
        actions: [{ type: 'create_task', value: 'Onboarding-Kickoff planen' }, { type: 'send_email', value: 'Willkommen als Kunde' }] },
      { id: 'w4', name: 'Reaktivierung inaktiver Kontakte', object: 'contact', trigger: 'contact_created', enabled: false, enrolled: 0,
        actions: [{ type: 'wait', value: '30' }, { type: 'send_email', value: 'Wir vermissen Sie' }] },
    ];
    if (opts.empty) { S.workflows = []; return S; }

    // ---- companies
    const COMPANIES = [
      ['Nordlicht GmbH', 'Logistik', 'Hamburg', 'Deutschland', 240],
      ['Brandenburg Solar AG', 'Energie', 'Potsdam', 'Deutschland', 410],
      ['Alpenblick Hotels', 'Gastgewerbe', 'München', 'Deutschland', 95],
      ['Kellerwerk Maschinenbau', 'Maschinenbau', 'Stuttgart', 'Deutschland', 780],
      ['Fjordtech AS', 'Software', 'Oslo', 'Norwegen', 62],
      ['Sonnenfeld Bio KG', 'Lebensmittel', 'Freiburg', 'Deutschland', 38],
      ['Rheinmetrik AG', 'Software', 'Köln', 'Deutschland', 155],
      ['Veldt & Partner', 'Beratung', 'Berlin', 'Deutschland', 27],
      ['Tannenhof Pharma', 'Pharma', 'Frankfurt', 'Deutschland', 530],
      ['Lumen Retail BV', 'Handel', 'Amsterdam', 'Niederlande', 320],
      ['Eisenach Automotive', 'Automobil', 'Eisenach', 'Deutschland', 1200],
      ['Baltic Freight OÜ', 'Logistik', 'Tallinn', 'Estland', 74],
    ];
    COMPANIES.forEach((c, i) => {
      S.companies.push({
        id: 'co' + (i + 1), name: c[0], domain: slug(c[0]) + '.example', industry: c[1], city: c[2], country: c[3],
        employees: c[4], phone: '+49 30 5550 ' + (1000 + i * 37), owner: OWNERS()[i % 3], created: iso(150 - i * 9),
      });
    });
    function OWNERS() { return window.OWNERS; }

    // ---- contacts
    const FIRST = ['Anna', 'Lukas', 'Sophie', 'Maximilian', 'Marie', 'Felix', 'Laura', 'Jan', 'Julia', 'Tim', 'Hannah', 'Paul', 'Lea', 'Noah', 'Mia', 'Elias', 'Clara', 'Ben', 'Emma', 'Finn', 'Lina', 'Leon', 'Nele', 'Moritz', 'Johanna', 'Jonathan', 'Katharina', 'David', 'Sarah', 'Tobias'];
    const LAST = ['Schneider', 'Fischer', 'Weber', 'Meyer', 'Wagner', 'Becker', 'Schulz', 'Hoffmann', 'Koch', 'Richter', 'Klein', 'Wolf', 'Schröder', 'Neumann', 'Schwarz', 'Zimmermann', 'Braun', 'Krüger', 'Hofmann', 'Hartmann', 'Lange', 'Schmitt', 'Werner', 'Krause', 'Meier', 'Lehmann', 'Köhler', 'Herrmann', 'König', 'Walter'];
    const TITLES = ['Geschäftsführer', 'Head of Sales', 'Marketing Manager', 'Einkaufsleiter', 'CTO', 'Office Manager', 'Vertriebsleiter', 'Projektleiterin', 'CFO', 'Operations Lead'];
    const SOURCES = ['Website', 'Newsletter', 'Messe', 'Empfehlung', 'LinkedIn', 'Webinar'];
    const STAGE_POOL = ['lead', 'lead', 'lead', 'mql', 'mql', 'sql', 'opportunity', 'customer', 'customer', 'subscriber', 'subscriber', 'evangelist', 'other'];
    for (let i = 0; i < 30; i++) {
      const first = FIRST[i], last = LAST[(i * 7 + 3) % LAST.length];
      const co = i < 26 ? S.companies[i % S.companies.length] : null;
      S.contacts.push({
        id: 'c' + (i + 1), first, last,
        email: slug(first) + '.' + slug(last) + '@' + (co ? co.domain : 'mail.example'),
        phone: '+49 151 5550' + String(1000 + i * 13),
        companyId: co ? co.id : '', title: pick(TITLES), stage: STAGE_POOL[i % STAGE_POOL.length],
        owner: OWNERS()[i % 3], source: SOURCES[i % SOURCES.length], created: iso(120 - i * 4),
      });
    }
    // two contacts used by the demo workflows: one duplicate-prone, one without email
    S.contacts[28].email = '';
    S.contacts[27].email = 'jonathan.krause@nordlicht.example';
    // T0023 (pet demo, Leads -> CRM): lead L005 from demo/leads.xlsx is already a contact, so saving
    // it again shows "existiert bereits" and the pet asks "update or skip?"
    S.contacts.push({
      id: 'c31', first: 'Tom', last: 'Becker', email: 'tom.becker@fjord-systems.example',
      phone: '+49 151 55501403', companyId: '', title: 'Director of Sales', stage: 'lead',
      owner: OWNERS()[0], source: 'Messe', created: iso(30),
    });

    // ---- deals
    const DEALS = [
      ['Nordlicht – Flottenmanagement-Lizenz', 48000, 'decision', 'co1', 'c1', 20],
      ['Brandenburg Solar – Rollout 2027', 125000, 'contract', 'co2', 'c2', 12],
      ['Alpenblick – Buchungsportal', 18500, 'qualified', 'co3', 'c3', 40],
      ['Kellerwerk – Wartungsvertrag', 92000, 'presentation', 'co4', 'c4', 33],
      ['Fjordtech – Partnerschaft', 36000, 'appointment', 'co5', 'c5', 60],
      ['Sonnenfeld – Webshop-Integration', 9800, 'won', 'co6', 'c6', -10],
      ['Rheinmetrik – Analytics-Paket', 54000, 'decision', 'co7', 'c7', 25],
      ['Veldt & Partner – Beratungsretainer', 22000, 'qualified', 'co8', 'c8', 45],
      ['Tannenhof – Compliance-Modul', 76000, 'presentation', 'co9', 'c9', 50],
      ['Lumen Retail – Kassensystem', 31000, 'lost', 'co10', 'c10', -20],
      ['Eisenach – Lieferantenportal', 210000, 'contract', 'co11', 'c11', 8],
      ['Baltic Freight – Tracking-Add-on', 14500, 'won', 'co12', 'c12', -5],
      ['Nordlicht – Schulungspaket', 6200, 'appointment', 'co1', 'c13', 70],
      ['Kellerwerk – Erweiterung Standort 2', 64000, 'qualified', 'co4', 'c17', 55],
    ];
    DEALS.forEach((d, i) => {
      S.deals.push({ id: 'd' + (i + 1), name: d[0], amount: d[1], stage: d[2], companyId: d[3], contactId: d[4], owner: OWNERS()[i % 3], close: day(d[5]), created: iso(90 - i * 5) });
    });

    // ---- segments
    S.segments = [
      { id: 'sg1', name: 'Aktive Leads', type: 'aktiv', rules: [{ field: 'stage', op: 'is', value: 'lead' }], created: iso(80) },
      { id: 'sg2', name: 'Bestandskunden', type: 'aktiv', rules: [{ field: 'stage', op: 'is', value: 'customer' }], created: iso(80) },
      { id: 'sg3', name: 'Newsletter-Abonnenten', type: 'aktiv', rules: [{ field: 'source', op: 'is', value: 'Newsletter' }], created: iso(60) },
      { id: 'sg4', name: 'Software-Branche', type: 'aktiv', rules: [{ field: 'industry', op: 'contains', value: 'Software' }], created: iso(30) },
      { id: 'sg5', name: 'Messe-Kontakte', type: 'aktiv', rules: [{ field: 'source', op: 'is', value: 'Messe' }, { field: 'stage', op: 'is', value: 'lead' }], created: iso(14) },
    ];

    // ---- forms
    const F = (key, label, type, required) => ({ key, label, type: type || 'text', required: !!required });
    S.forms = [
      { id: 'f1', name: 'Kontaktformular', status: 'veröffentlicht', created: iso(100), fields: [F('first', 'Vorname', 'text', 1), F('last', 'Nachname', 'text', 1), F('email', 'E-Mail', 'email', 1), F('message', 'Nachricht', 'textarea')], submissions: [] },
      { id: 'f2', name: 'Newsletter-Anmeldung', status: 'veröffentlicht', created: iso(95), fields: [F('first', 'Vorname'), F('email', 'E-Mail', 'email', 1)], submissions: [] },
      { id: 'f3', name: 'Demo anfragen', status: 'veröffentlicht', created: iso(40), fields: [F('first', 'Vorname', 'text', 1), F('last', 'Nachname', 'text', 1), F('email', 'E-Mail', 'email', 1), F('company', 'Unternehmen'), F('phone', 'Telefon', 'tel')], submissions: [] },
      { id: 'f4', name: 'Webinar-Registrierung', status: 'entwurf', created: iso(6), fields: [F('first', 'Vorname', 'text', 1), F('email', 'E-Mail', 'email', 1)], submissions: [] },
    ];
    [['f1', 'Sophie', 'Weber', 'sophie.weber@mail.example', 'Wir interessieren uns für eine Demo.', 12],
     ['f1', 'Peter', 'Lindner', 'peter.lindner@mail.example', 'Bitte um Rückruf.', 8],
     ['f2', 'Mara', '', 'mara@mail.example', '', 5],
     ['f2', 'Ole', '', 'ole@mail.example', '', 3],
     ['f3', 'Katrin', 'Roth', 'katrin.roth@fjordtech.example', '', 2],
     ['f3', 'Daniel', 'Voigt', 'daniel.voigt@lumen.example', '', 1]].forEach((s, i) => {
      const f = S.forms.find((x) => x.id === s[0]);
      f.submissions.push({ id: 'fs' + (i + 1), at: iso(s[5]), data: { first: s[1], last: s[2], email: s[3], message: s[4] } });
    });

    // ---- campaigns, emails, pages, posts
    S.campaigns = [
      { id: 'ca1', name: 'Winter-Webinar 2026', status: 'aktiv', start: day(-20), end: day(10), budget: 4500, owner: OWNERS()[0], assets: [{ t: 'forms', id: 'f4' }, { t: 'emails', id: 'e4' }] },
      { id: 'ca2', name: 'Produktlaunch Q1', status: 'geplant', start: day(25), end: day(80), budget: 12000, owner: OWNERS()[1], assets: [{ t: 'pages', id: 'p2' }] },
      { id: 'ca3', name: 'Newsletter Dezember', status: 'aktiv', start: day(-11), end: day(19), budget: 800, owner: OWNERS()[0], assets: [{ t: 'emails', id: 'e2' }, { t: 'forms', id: 'f2' }] },
      { id: 'ca4', name: 'Messe-Follow-up Herbst', status: 'beendet', start: day(-75), end: day(-30), budget: 3200, owner: OWNERS()[2], assets: [{ t: 'emails', id: 'e3' }] },
    ];
    S.emails = [
      { id: 'e1', name: 'Willkommen bei Sprocket', subject: 'Willkommen! Hier startet Ihr Weg', preview: 'Ihre ersten Schritte', segmentId: 'sg1', status: 'gesendet', sent: 120, delivered: 117, opened: 64, clicked: 19, date: iso(60), body: 'Hallo {{Vorname}},\n\nschön, dass Sie da sind! In drei Schritten richten Sie Ihr Konto ein.\n\nBeste Grüße\nIhr Sprocket-Team' },
      { id: 'e2', name: 'Dezember-Newsletter', subject: 'Das war 2026: Rückblick und Ausblick', preview: 'Unsere Highlights', segmentId: 'sg3', status: 'entwurf', sent: 0, delivered: 0, opened: 0, clicked: 0, date: iso(4), body: 'Hallo {{Vorname}},\n\nhier sind unsere Highlights aus 2026 …' },
      { id: 'e3', name: 'Messe-Follow-up', subject: 'Danke für Ihren Besuch am Stand', preview: 'Schön, Sie getroffen zu haben', segmentId: 'sg5', status: 'gesendet', sent: 46, delivered: 45, opened: 31, clicked: 12, date: iso(33), body: 'Hallo {{Vorname}},\n\nvielen Dank für das nette Gespräch auf der Messe.' },
      { id: 'e4', name: 'Webinar-Einladung', subject: 'Einladung: Winter-Webinar am 18. Dezember', preview: 'Jetzt kostenlos anmelden', segmentId: 'sg1', status: 'geplant', sent: 0, delivered: 0, opened: 0, clicked: 0, date: iso(-3), body: 'Hallo {{Vorname}},\n\nwir laden Sie herzlich zu unserem Webinar ein.' },
    ];
    S.pages = [
      { id: 'p1', title: 'Startseite', slug: '/', status: 'veröffentlicht', updated: iso(12), views: 4210, body: 'Willkommen bei Sprocket – dem CRM für wachsende Teams.' },
      { id: 'p2', title: 'Preise', slug: '/preise', status: 'veröffentlicht', updated: iso(20), views: 1873, body: 'Starter, Professional und Enterprise im Vergleich.' },
      { id: 'p3', title: 'Über uns', slug: '/ueber-uns', status: 'veröffentlicht', updated: iso(45), views: 640, body: 'Wir sind ein kleines Team mit großen Zielen.' },
      { id: 'p4', title: 'Produktlaunch Q1 (Entwurf)', slug: '/launch', status: 'entwurf', updated: iso(2), views: 0, body: 'Coming soon …' },
    ];
    S.posts = [
      { id: 'b1', title: '5 Wege, Leads schneller zu qualifizieren', author: OWNERS()[1], status: 'veröffentlicht', updated: iso(18), views: 982, body: 'Lead-Qualifizierung ist der Hebel Nr. 1 im Vertrieb …' },
      { id: 'b2', title: 'Was ein gutes CRM heute leisten muss', author: OWNERS()[0], status: 'veröffentlicht', updated: iso(35), views: 1544, body: 'Ein CRM ist mehr als eine Adressliste …' },
      { id: 'b3', title: 'Checkliste: Datenqualität im Vertrieb', author: OWNERS()[2], status: 'veröffentlicht', updated: iso(52), views: 421, body: 'Dubletten, fehlende E-Mails, veraltete Phasen …' },
      { id: 'b4', title: 'Jahresrückblick 2026 (Entwurf)', author: OWNERS()[0], status: 'entwurf', updated: iso(1), views: 0, body: 'Ein Jahr voller Meilensteine …' },
    ];

    // ---- tasks, meetings, calls, notes
    S.tasks = [
      { id: 't1', title: 'Angebot an Nordlicht nachfassen', due: day(1), done: false, type: 'E-Mail', contactId: 'c1', owner: OWNERS()[0] },
      { id: 't2', title: 'Vertrag Brandenburg Solar prüfen', due: day(2), done: false, type: 'Aufgabe', contactId: 'c2', owner: OWNERS()[0] },
      { id: 't3', title: 'Demo für Alpenblick vorbereiten', due: day(4), done: false, type: 'Aufgabe', contactId: 'c3', owner: OWNERS()[1] },
      { id: 't4', title: 'Rückruf Tannenhof', due: day(-2), done: false, type: 'Anruf', contactId: 'c9', owner: OWNERS()[0] },
      { id: 't5', title: 'Newsletter-Segment prüfen', due: day(6), done: false, type: 'Aufgabe', contactId: '', owner: OWNERS()[0] },
      { id: 't6', title: 'Messe-Leads importieren', due: day(-6), done: true, type: 'Aufgabe', contactId: '', owner: OWNERS()[2] },
    ];
    S.meetings = [
      { id: 'm1', title: 'Kickoff Brandenburg Solar', at: day(1) + 'T10:00', contactId: 'c2', location: 'Videocall', owner: OWNERS()[0] },
      { id: 'm2', title: 'Produktdemo Rheinmetrik', at: day(3) + 'T14:30', contactId: 'c7', location: 'Köln, Büro', owner: OWNERS()[0] },
      { id: 'm3', title: 'Quartalsgespräch Nordlicht', at: day(7) + 'T09:00', contactId: 'c1', location: 'Videocall', owner: OWNERS()[1] },
    ];
    S.calls = [
      { id: 'k1', at: iso(1), contactId: 'c4', outcome: 'Verbunden', duration: 12, note: 'Interesse an Wartungsvertrag, schickt Anforderungen.' },
      { id: 'k2', at: iso(3), contactId: 'c9', outcome: 'Mailbox', duration: 1, note: 'Nachricht hinterlassen.' },
    ];
    S.notes = [
      { id: 'n1', objType: 'contacts', objId: 'c1', kind: 'note', text: 'Erstgespräch geführt. Möchte Preise für 40 Fahrzeuge.', at: iso(14) },
      { id: 'n2', objType: 'contacts', objId: 'c2', kind: 'call', text: 'Telefonat zu Zeitplan Rollout, Entscheidung bis Jahresende.', at: iso(9) },
      { id: 'n3', objType: 'deals', objId: 'd2', kind: 'note', text: 'Vertragsentwurf versendet, Rechtsabteilung prüft.', at: iso(6) },
      { id: 'n4', objType: 'contacts', objId: 'c7', kind: 'email', text: 'Produktübersicht und Referenzen gesendet.', at: iso(4) },
    ];

    // ---- AEO (answer engine optimisation) tracked prompts
    const PROMPTS = [
      ['Welches CRM eignet sich für kleine Teams?', 'ChatGPT', 62, true, 2],
      ['Beste CRM-Software für den Mittelstand', 'Gemini', 38, true, 4],
      ['Wie organisiere ich meine Leads?', 'Perplexity', 75, true, 1],
      ['CRM mit E-Mail-Marketing und Workflows', 'ChatGPT', 21, false, 0],
      ['Günstige Alternativen zu Salesforce', 'Gemini', 12, false, 0],
      ['Wie führe ich ein CRM ein?', 'Perplexity', 54, true, 3],
    ];
    S.aeo.prompts = PROMPTS.map((p, i) => ({ id: 'ap' + (i + 1), prompt: p[0], engine: p[1], visibility: p[2], mentioned: p[3], position: p[4], checked: iso(i) }));
    return S;
  };
})();
