/* Sprocket CRM pages, part 1: generic CRUD machinery, home, contacts, companies, deals, segments. */
(function () {
  'use strict';
  const A = window.A; const esc = A.esc;
  const V = {};
  const vs = (c) => V[c] || (V[c] = { q: '', sort: null, dir: 1, page: 0, sel: new Set() });
  const PAGE = 25;
  const COLL = (A.COLL = {});
  const S = () => A.S;

  const companyOpts = () => [['', '– kein Unternehmen –'], ...S().companies.map((c) => [c.id, c.name])];
  const contactOpts = () => [['', '– kein Kontakt –'], ...S().contacts.map((c) => [c.id, A.fullName(c)])];
  const stageOpts = () => CONTACT_STAGES.map((s) => [s[0], s[1]]);
  const dealStageOpts = () => DEAL_STAGES.map((s) => [s[0], s[1]]);
  const SOURCES = ['Website', 'Newsletter', 'Messe', 'Empfehlung', 'LinkedIn', 'Webinar', 'Manuell'];
  A.SOURCES = SOURCES;

  // ------------------------------------------------------------------ collections
  COLL.contacts = {
    key: 'contacts', title: 'Kontakte', single: 'Kontakt', route: 'kontakte', tid: 'contact', prefix: 'c',
    cols: [
      { k: 'name', label: 'Name', val: (c) => A.fullName(c), render: (c) => `<a class="lnk" href="#/kontakte/${c.id}" data-testid="link-contact-${c.id}">${A.avatar(A.fullName(c))} ${esc(A.fullName(c))}</a>` },
      { k: 'email', label: 'E-Mail', val: (c) => c.email, render: (c) => c.email ? esc(c.email) : '<span class="sub">–</span>' },
      { k: 'phone', label: 'Telefonnummer', val: (c) => c.phone },
      { k: 'company', label: 'Primäres Unternehmen', val: (c) => A.companyName(c.companyId), render: (c) => c.companyId ? `<a href="#/unternehmen/${c.companyId}">${esc(A.companyName(c.companyId))}</a>` : '' },
      { k: 'stage', label: 'Lebenszyklusphase', val: (c) => A.stageLabel(c.stage), render: (c) => A.chip(A.stageLabel(c.stage), A.stageColor(c.stage)) },
      { k: 'owner', label: 'Kontakt-Inhaber', val: (c) => c.owner },
      { k: 'created', label: 'Erstellungsdatum', val: (c) => c.created, render: (c) => A.date(c.created) },
    ],
    search: (c) => [A.fullName(c), c.email, c.phone, A.companyName(c.companyId), c.title].join(' '),
    filters: [
      { k: 'stage', label: 'Lebenszyklusphase', opts: stageOpts, test: (r, v) => r.stage === v },
      { k: 'owner', label: 'Kontakt-Inhaber', opts: () => OWNERS.map((o) => [o, o]), test: (r, v) => r.owner === v },
    ],
    fields: () => [
      { name: 'first', label: 'Vorname' }, { name: 'last', label: 'Nachname' },
      { name: 'email', label: 'E-Mail', type: 'email' }, { name: 'phone', label: 'Telefonnummer', type: 'tel' },
      { name: 'companyId', label: 'Unternehmen', type: 'select', options: companyOpts() },
      { name: 'title', label: 'Jobbezeichnung' },
      { name: 'stage', label: 'Lebenszyklusphase', type: 'select', options: stageOpts(), def: 'lead' },
      { name: 'source', label: 'Quelle', type: 'select', options: SOURCES, def: 'Manuell' },
      { name: 'owner', label: 'Kontakt-Inhaber', type: 'select', options: OWNERS, def: S().user.name },
    ],
    validate: (v, rec) => {
      if (!v.first && !v.last && !v.email) return 'Bitte geben Sie mindestens einen Namen oder eine E-Mail-Adresse an.';
      if (v.email) { const d = S().contacts.find((c) => c.email && c.email.toLowerCase() === v.email.toLowerCase() && (!rec || c.id !== rec.id)); if (d) return `Ein Kontakt mit dieser E-Mail-Adresse existiert bereits: ${A.fullName(d)}.`; }
      return null;
    },
    afterCreate: (n) => A.fire && A.fire('contact_created', n),
    onDelete: (r) => { S().deals.forEach((d) => { if (d.contactId === r.id) d.contactId = ''; }); S().tasks.forEach((t) => { if (t.contactId === r.id) t.contactId = ''; }); S().notes = S().notes.filter((n) => !(n.objType === 'contacts' && n.objId === r.id)); },
  };
  COLL.companies = {
    key: 'companies', title: 'Unternehmen', single: 'Unternehmen', route: 'unternehmen', tid: 'company', prefix: 'co',
    cols: [
      { k: 'name', label: 'Name des Unternehmens', val: (c) => c.name, render: (c) => `<a class="lnk" href="#/unternehmen/${c.id}" data-testid="link-company-${c.id}">${A.avatar(c.name, 'sq')} ${esc(c.name)}</a>` },
      { k: 'owner', label: 'Inhaber', val: (c) => c.owner },
      { k: 'created', label: 'Erstellungsdatum', val: (c) => c.created, render: (c) => A.date(c.created) },
      { k: 'phone', label: 'Telefonnummer', val: (c) => c.phone },
      { k: 'city', label: 'Ort', val: (c) => c.city },
      { k: 'country', label: 'Land/Region', val: (c) => c.country },
      { k: 'industry', label: 'Branche', val: (c) => c.industry },
      { k: 'employees', label: 'Mitarbeiter', val: (c) => c.employees, render: (c) => A.num(c.employees) },
    ],
    search: (c) => [c.name, c.domain, c.city, c.industry, c.country].join(' '),
    filters: [{ k: 'industry', label: 'Branche', opts: () => [...new Set(S().companies.map((c) => c.industry))].sort().map((x) => [x, x]), test: (r, v) => r.industry === v }],
    fields: () => [
      { name: 'name', label: 'Name des Unternehmens', required: true }, { name: 'domain', label: 'Domainname' },
      { name: 'industry', label: 'Branche' }, { name: 'city', label: 'Ort' }, { name: 'country', label: 'Land/Region', def: 'Deutschland' },
      { name: 'employees', label: 'Anzahl der Mitarbeiter', type: 'number' }, { name: 'phone', label: 'Telefonnummer', type: 'tel' },
      { name: 'owner', label: 'Unternehmensinhaber', type: 'select', options: OWNERS, def: S().user.name },
    ],
    validate: (v, rec) => { const d = S().companies.find((c) => c.name.toLowerCase() === v.name.toLowerCase() && (!rec || c.id !== rec.id)); return d ? 'Ein Unternehmen mit diesem Namen existiert bereits.' : null; },
    onDelete: (r) => { S().contacts.forEach((c) => { if (c.companyId === r.id) c.companyId = ''; }); S().deals.forEach((d) => { if (d.companyId === r.id) d.companyId = ''; }); },
  };
  COLL.deals = {
    key: 'deals', title: 'Deals', single: 'Deal', route: 'deals', tid: 'deal', prefix: 'd',
    cols: [
      { k: 'name', label: 'Deal-Name', val: (d) => d.name, render: (d) => `<a class="lnk" href="#/deals/${d.id}" data-testid="link-deal-${d.id}">${esc(d.name)}</a>` },
      { k: 'stage', label: 'Deal-Phase', val: (d) => A.dealStageLabel(d.stage), render: (d) => A.chip(A.dealStageLabel(d.stage), d.stage === 'won' ? 'green' : d.stage === 'lost' ? 'red' : 'blue') },
      { k: 'amount', label: 'Betrag', val: (d) => d.amount, render: (d) => A.eur(d.amount) },
      { k: 'close', label: 'Abschlussdatum', val: (d) => d.close, render: (d) => A.date(d.close) },
      { k: 'company', label: 'Unternehmen', val: (d) => A.companyName(d.companyId), render: (d) => d.companyId ? `<a href="#/unternehmen/${d.companyId}">${esc(A.companyName(d.companyId))}</a>` : '' },
      { k: 'owner', label: 'Deal-Inhaber', val: (d) => d.owner },
    ],
    search: (d) => [d.name, A.companyName(d.companyId), d.owner].join(' '),
    filters: [{ k: 'stage', label: 'Deal-Phase', opts: dealStageOpts, test: (r, v) => r.stage === v }, { k: 'owner', label: 'Deal-Inhaber', opts: () => OWNERS.map((o) => [o, o]), test: (r, v) => r.owner === v }],
    fields: () => [
      { name: 'name', label: 'Deal-Name', required: true }, { name: 'amount', label: 'Betrag (EUR)', type: 'number' },
      { name: 'stage', label: 'Deal-Phase', type: 'select', options: dealStageOpts(), def: 'appointment' },
      { name: 'close', label: 'Abschlussdatum', type: 'date' },
      { name: 'companyId', label: 'Unternehmen', type: 'select', options: companyOpts() },
      { name: 'contactId', label: 'Kontakt', type: 'select', options: contactOpts() },
      { name: 'owner', label: 'Deal-Inhaber', type: 'select', options: OWNERS, def: S().user.name },
    ],
    onDelete: (r) => { S().notes = S().notes.filter((n) => !(n.objType === 'deals' && n.objId === r.id)); },
  };

  // ------------------------------------------------------------------ generic form / delete / export
  function openForm(coll, id, preset) {
    const C = COLL[coll]; const rec = id ? S()[coll].find((r) => r.id === id) : null;
    A.formModal({
      title: rec ? `${C.single} bearbeiten` : `${C.single} erstellen`, testid: `form-${C.tid}`,
      fields: C.fields(rec), values: rec || preset || {}, submit: rec ? 'Speichern' : 'Erstellen',
      onSubmit: (v) => {
        const err = C.validate && C.validate(v, rec); if (err) return err;
        if (rec) { const was = rec.stage; Object.assign(rec, v); if (coll === 'deals' && was !== rec.stage) A.dealStageChanged(rec, was); if (coll === 'contacts' && was !== rec.stage) A.fire && A.fire('stage_changed', rec); }
        else { const n = Object.assign({ id: A.uid(C.prefix), created: A.nowIso() }, v); S()[coll].unshift(n); C.afterCreate && C.afterCreate(n); if (coll === 'deals' && n.stage === 'won') A.fire && A.fire('deal_won', n); }
        A.save(); A.toast(`${C.single} ${rec ? 'gespeichert' : 'erstellt'}`); A.rerender(); A.updateBell();
      },
    });
  }
  A.openForm = openForm;
  A.dealStageChanged = (d, was) => { if (d.stage === 'won' && was !== 'won') A.fire && A.fire('deal_won', d); };
  function del(coll, id) {
    const C = COLL[coll]; const r = S()[coll].find((x) => x.id === id); if (!r) return;
    A.confirm(`${C.single} „${r.name || A.fullName(r)}" wirklich löschen?`, () => {
      C.onDelete && C.onDelete(r); S()[coll] = S()[coll].filter((x) => x.id !== id); A.save(); A.toast(`${C.single} gelöscht`);
      if (A.path().split('/').length > 1) A.go(C.route); else A.rerender();
    }, 'Löschen');
  }
  A.actions.new = (el) => openForm(el.dataset.coll, null, el.dataset.company ? { companyId: el.dataset.company } : null);
  A.actions.edit = (el) => openForm(el.dataset.coll, el.dataset.id);
  A.actions.del = (el) => del(el.dataset.coll, el.dataset.id);
  A.actions['new-contact'] = (el) => openForm('contacts', null, el && el.dataset && el.dataset.company ? { companyId: el.dataset.company } : null);
  A.actions['new-company'] = () => openForm('companies');
  A.actions['new-deal'] = (el) => openForm('deals', null, el && el.dataset && (el.dataset.company || el.dataset.contact) ? { companyId: el.dataset.company || '', contactId: el.dataset.contact || '' } : null);

  A.exportCsv = (coll) => {
    const C = COLL[coll]; const q = (s) => '"' + String(s == null ? '' : s).replace(/"/g, '""') + '"';
    const csv = [C.cols.map((c) => q(c.label)).join(';'), ...S()[coll].map((r) => C.cols.map((c) => q(c.val ? c.val(r) : r[c.k])).join(';'))].join('\n');
    A.textModal(`${C.title} als CSV (${S()[coll].length} Datensätze)`, csv);
  };
  A.actions.export = (el) => A.exportCsv(el.dataset.coll);

  // ------------------------------------------------------------------ generic list
  function rowsFor(coll) {
    const C = COLL[coll], v = vs(coll); let rows = S()[coll].slice();
    if (v.q) { const q = v.q.toLowerCase(); rows = rows.filter((r) => C.search(r).toLowerCase().includes(q)); }
    (C.filters || []).forEach((f) => { if (v['f_' + f.k]) rows = rows.filter((r) => f.test(r, v['f_' + f.k])); });
    if (v.sort) { const col = C.cols.find((c) => c.k === v.sort); const g = (r) => { const x = col.val ? col.val(r) : r[col.k]; return typeof x === 'string' ? x.toLowerCase() : x; }; rows.sort((a, b) => (g(a) > g(b) ? 1 : g(a) < g(b) ? -1 : 0) * v.dir); }
    return rows;
  }
  function drawList(coll) {
    const C = COLL[coll], v = vs(coll); const body = document.getElementById('list-body'); if (!body) return;
    const rows = rowsFor(coll); const pages = Math.max(1, Math.ceil(rows.length / PAGE)); if (v.page >= pages) v.page = pages - 1;
    const slice = rows.slice(v.page * PAGE, v.page * PAGE + PAGE);
    const cnt = document.getElementById('list-count'); if (cnt) cnt.textContent = `${A.num(rows.length)} Datensätze`;
    const allSel = slice.length && slice.every((r) => v.sel.has(r.id));
    body.innerHTML = `${v.sel.size ? `<div class="bulk" data-testid="bulk-bar"><b>${v.sel.size} ausgewählt</b><button class="btn sm danger" data-action="bulk-del" data-coll="${coll}" data-testid="bulk-delete">${A.ic('trash')} Löschen</button><button class="btn sm ghost" data-action="sel-none" data-coll="${coll}">Auswahl aufheben</button></div>` : ''}
      <div class="tbl-wrap"><table class="tbl" data-testid="table-${coll}"><thead><tr><th class="chk"><input type="checkbox" data-change="sel-all" data-coll="${coll}" ${allSel ? 'checked' : ''} aria-label="Alle auswählen"></th>
      ${C.cols.map((c) => `<th class="sortable" data-action="list-sort" data-coll="${coll}" data-k="${c.k}">${esc(c.label)}${v.sort === c.k ? (v.dir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('')}<th></th></tr></thead>
      <tbody>${slice.map((r) => `<tr data-testid="row-${C.tid}-${r.id}"><td class="chk"><input type="checkbox" data-change="sel-one" data-coll="${coll}" data-id="${r.id}" ${v.sel.has(r.id) ? 'checked' : ''} aria-label="Zeile auswählen"></td>
        ${C.cols.map((c) => `<td>${c.render ? c.render(r) : esc(c.val ? c.val(r) : r[c.k])}</td>`).join('')}
        <td class="act"><button class="icon-btn" title="Bearbeiten" data-action="edit" data-coll="${coll}" data-id="${r.id}" data-testid="edit-${C.tid}-${r.id}">${A.ic('edit')}</button><button class="icon-btn" title="Löschen" data-action="del" data-coll="${coll}" data-id="${r.id}" data-testid="delete-${C.tid}-${r.id}">${A.ic('trash')}</button></td></tr>`).join('') || `<tr><td colspan="${C.cols.length + 2}"><div class="empty">Keine ${esc(C.title)} gefunden.</div></td></tr>`}</tbody></table></div>
      ${pages > 1 ? `<div class="pager"><button class="btn sm" data-action="list-page" data-coll="${coll}" data-d="-1" ${v.page === 0 ? 'disabled' : ''}>Zurück</button>Seite ${v.page + 1} von ${pages}<button class="btn sm" data-action="list-page" data-coll="${coll}" data-d="1" ${v.page >= pages - 1 ? 'disabled' : ''}>Weiter</button></div>` : ''}`;
  }
  A.drawList = drawList;
  A.actions['list-sort'] = (el) => { const v = vs(el.dataset.coll); if (v.sort === el.dataset.k) v.dir = -v.dir; else { v.sort = el.dataset.k; v.dir = 1; } drawList(el.dataset.coll); };
  A.actions['list-page'] = (el) => { vs(el.dataset.coll).page += Number(el.dataset.d); drawList(el.dataset.coll); };
  A.actions['sel-none'] = (el) => { vs(el.dataset.coll).sel.clear(); drawList(el.dataset.coll); };
  A.actions['bulk-del'] = (el) => { const coll = el.dataset.coll, v = vs(coll), C = COLL[coll]; A.confirm(`${v.sel.size} ${C.title} wirklich löschen?`, () => { S()[coll].filter((r) => v.sel.has(r.id)).forEach((r) => C.onDelete && C.onDelete(r)); S()[coll] = S()[coll].filter((r) => !v.sel.has(r.id)); v.sel.clear(); A.save(); A.toast('Datensätze gelöscht'); drawList(coll); }, 'Löschen'); };
  A.inputs['list-q'] = (el) => { const v = vs(el.dataset.coll); v.q = el.value; v.page = 0; drawList(el.dataset.coll); };
  A.inputs['list-f'] = (el) => { const v = vs(el.dataset.coll); v['f_' + el.dataset.fk] = el.value; v.page = 0; drawList(el.dataset.coll); };
  A.inputs['sel-one'] = (el) => { const v = vs(el.dataset.coll); el.checked ? v.sel.add(el.dataset.id) : v.sel.delete(el.dataset.id); drawList(el.dataset.coll); };
  A.inputs['sel-all'] = (el) => { const coll = el.dataset.coll, v = vs(coll); const rows = rowsFor(coll).slice(v.page * PAGE, v.page * PAGE + PAGE); rows.forEach((r) => (el.checked ? v.sel.add(r.id) : v.sel.delete(r.id))); drawList(coll); };

  function listPage(coll, extraHead) {
    const C = COLL[coll], v = vs(coll);
    const filters = (C.filters || []).map((f) => `<select class="in" data-change="list-f" data-coll="${coll}" data-fk="${f.k}" data-testid="filter-${f.k}"><option value="">${esc(f.label)}: Alle</option>${f.opts().map(([k, l]) => `<option value="${esc(k)}" ${v['f_' + f.k] === k ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`).join('');
    return {
      title: C.title, after: () => drawList(coll),
      html: `<div class="page"><div class="page-head"><h1>${C.title}</h1><span class="count" id="list-count"></span><span class="grow"></span>${extraHead || ''}
        <button class="btn" data-action="export" data-coll="${coll}" data-testid="btn-export">${A.ic('down')} Exportieren</button>
        <button class="btn primary" data-action="new" data-coll="${coll}" data-testid="btn-new-${C.tid}">${C.single} erstellen</button></div>
        <div class="toolbar"><input type="search" placeholder="${C.title} durchsuchen" value="${esc(v.q)}" data-input="list-q" data-coll="${coll}" data-testid="list-search" aria-label="${C.title} durchsuchen">${filters}</div><div id="list-body"></div></div>`,
    };
  }
  A.listPage = listPage;

  // ------------------------------------------------------------------ activity timeline + quick actions
  const KIND = { note: ['note', 'Notiz'], email: ['mail', 'E-Mail'], call: ['phone', 'Anruf'] };
  function timeline(coll, id) {
    const items = [];
    S().notes.filter((n) => n.objType === coll && n.objId === id).forEach((n) => items.push({ at: n.at, icon: KIND[n.kind][0], kind: KIND[n.kind][1], text: n.text }));
    if (coll === 'contacts') {
      S().tasks.filter((t) => t.contactId === id).forEach((t) => items.push({ at: t.due + 'T12:00', icon: 'task', kind: 'Aufgabe' + (t.done ? ' (erledigt)' : ''), text: t.title }));
      S().meetings.filter((m) => m.contactId === id).forEach((m) => items.push({ at: m.at, icon: 'cal', kind: 'Meeting', text: m.title + ' · ' + m.location }));
      S().calls.filter((k) => k.contactId === id).forEach((k) => items.push({ at: k.at, icon: 'phone', kind: 'Anruf · ' + k.outcome, text: k.note }));
      S().forms.forEach((f) => f.submissions.filter((s) => s.contactId === id).forEach((s) => items.push({ at: s.at, icon: 'form', kind: 'Formular-Einsendung', text: f.name })));
    }
    items.sort((a, b) => String(b.at).localeCompare(String(a.at)));
    return items.map((i) => `<div class="tl-item"><div class="tl-ic">${A.ic(i.icon)}</div><div><div class="k">${esc(i.kind)} · ${A.date(i.at)}</div><p>${esc(i.text)}</p></div></div>`).join('') || '<div class="empty">Noch keine Aktivitäten.</div>';
  }
  function qaBar(coll, id) {
    return `<div class="qa">${[['note', 'note', 'Notiz'], ['mail', 'email', 'E-Mail'], ['phone', 'call', 'Anruf']].map((x) => `<button data-action="add-note" data-coll="${coll}" data-id="${id}" data-kind="${x[1]}" data-testid="qa-${x[1]}"><span class="circ">${A.ic(x[0])}</span>${x[2]}</button>`).join('')}
      ${coll === 'contacts' ? `<button data-action="new-task" data-contact="${id}" data-testid="qa-task"><span class="circ">${A.ic('task')}</span>Aufgabe</button><button data-action="new-meeting" data-contact="${id}" data-testid="qa-meeting"><span class="circ">${A.ic('cal')}</span>Termin</button>` : ''}</div>`;
  }
  A.actions['add-note'] = (el) => {
    const { coll, id, kind } = el.dataset;
    A.formModal({ title: KIND[kind][1] + ' erfassen', testid: 'form-note', fields: [{ name: 'text', label: KIND[kind][1], type: 'textarea', required: true, rows: 5 }], submit: 'Erfassen',
      onSubmit: (v) => { S().notes.unshift({ id: A.uid('n'), objType: coll, objId: id, kind, text: v.text, at: A.nowIso() }); A.save(); A.toast(KIND[kind][1] + ' erfasst'); A.rerender(); } });
  };
  const prop = (k, v) => `<div class="prop"><div class="k">${esc(k)}</div><div class="val">${v || '<span class="sub">–</span>'}</div></div>`;
  const back = (r, l) => `<div style="margin-bottom:10px"><a href="#/${r}" data-testid="back">← ${l}</a></div>`;
  const miniRow = (href, t, s, right) => `<div class="list-row"><div class="grow"><a class="t" href="${href}">${esc(t)}</a><div class="s">${esc(s || '')}</div></div>${right || ''}</div>`;
  const notFound = (r, l) => ({ title: 'Nicht gefunden', html: `<div class="page"><div class="empty"><h2>Datensatz nicht gefunden</h2><a href="#/${r}">Zurück zu ${l}</a></div></div>` });

  // ------------------------------------------------------------------ segments logic
  const FIELD_DEFS = [['stage', 'Lebenszyklusphase'], ['source', 'Quelle'], ['email', 'E-Mail'], ['company', 'Unternehmen'], ['industry', 'Branche'], ['title', 'Jobbezeichnung'], ['owner', 'Kontakt-Inhaber'], ['created', 'Erstellt (Tage)']];
  const OPS = [['is', 'ist'], ['is_not', 'ist nicht'], ['contains', 'enthält'], ['within', 'in den letzten (Tagen)']];
  A.segMatch = (c, r) => {
    const co = A.company(c.companyId) || {};
    const val = { stage: c.stage, source: c.source, email: c.email || '', company: co.name || '', industry: co.industry || '', title: c.title || '', owner: c.owner }[r.field];
    const rv = String(r.value || '').toLowerCase();
    if (r.field === 'created') return (Date.now() - new Date(c.created).getTime()) / 86400000 <= Number(r.value || 0);
    const v = String(val == null ? '' : val).toLowerCase();
    if (r.op === 'is') return v === rv; if (r.op === 'is_not') return v !== rv; return v.includes(rv);
  };
  A.segMembers = (sg) => (sg.type === 'statisch' ? S().contacts.filter((c) => (sg.contactIds || []).includes(c.id)) : S().contacts.filter((c) => sg.rules.every((r) => A.segMatch(c, r))));
  const ruleRow = (r) => `<div class="step" data-rule><select class="in" data-rule-field data-change="rule-field">${FIELD_DEFS.map(([k, l]) => `<option value="${k}" ${r.field === k ? 'selected' : ''}>${l}</option>`).join('')}</select>
    <select class="in" data-rule-op>${OPS.map(([k, l]) => `<option value="${k}" ${r.op === k ? 'selected' : ''}>${l}</option>`).join('')}</select>${ruleValue(r.field, r.value)}
    <button type="button" class="icon-btn" data-action="rule-del" aria-label="Filter entfernen">${A.ic('x')}</button></div>`;
  const ruleValue = (field, value) => field === 'stage' ? `<select class="in grow" data-rule-value>${stageOpts().map(([k, l]) => `<option value="${k}" ${value === k ? 'selected' : ''}>${l}</option>`).join('')}</select>`
    : field === 'source' ? `<select class="in grow" data-rule-value>${SOURCES.map((k) => `<option ${value === k ? 'selected' : ''}>${k}</option>`).join('')}</select>`
    : `<input class="in grow" data-rule-value value="${esc(value || '')}" placeholder="Wert">`;
  A.inputs['rule-field'] = (el) => { const row = el.closest('[data-rule]'); const old = row.querySelector('[data-rule-value]'); const tmp = document.createElement('div'); tmp.innerHTML = ruleValue(el.value, ''); old.replaceWith(tmp.firstChild); };
  A.actions['rule-del'] = (el) => el.closest('[data-rule]').remove();
  A.actions['rule-add'] = () => { const t = document.createElement('div'); t.innerHTML = ruleRow({ field: 'stage', op: 'is', value: 'lead' }); document.getElementById('rules').appendChild(t.firstChild); };
  function segmentModal(sg) {
    const rules = sg ? sg.rules : [{ field: 'stage', op: 'is', value: 'lead' }];
    A.formModal({ title: sg ? 'Segment bearbeiten' : 'Segment erstellen', testid: 'form-segment', wide: true, fields: [{ name: 'name', label: 'Segmentname', required: true }, { name: 'type', label: 'Segmenttyp', type: 'select', options: [['aktiv', 'Aktiv (aktualisiert sich automatisch)'], ['statisch', 'Statisch (Momentaufnahme)']], def: 'aktiv' }], values: sg || {},
      extra: `<h3>Filter</h3><div id="rules">${rules.map(ruleRow).join('')}</div><button type="button" class="btn sm" data-action="rule-add" data-testid="rule-add">${A.ic('plus')} Filter hinzufügen</button>`,
      onSubmit: (v, form) => {
        const rs = [...form.querySelectorAll('[data-rule]')].map((row) => ({ field: row.querySelector('[data-rule-field]').value, op: row.querySelector('[data-rule-op]').value, value: row.querySelector('[data-rule-value]').value.trim() }));
        if (!rs.length) return 'Bitte fügen Sie mindestens einen Filter hinzu.';
        const tmp = { type: 'aktiv', rules: rs }; const ids = v.type === 'statisch' ? A.segMembers(tmp).map((c) => c.id) : undefined;
        if (sg) Object.assign(sg, { name: v.name, type: v.type, rules: rs, contactIds: ids }); else S().segments.unshift({ id: A.uid('sg'), name: v.name, type: v.type, rules: rs, contactIds: ids, created: A.nowIso() });
        A.save(); A.toast('Segment gespeichert'); A.rerender();
      } });
  }
  A.actions['new-segment'] = () => segmentModal();
  A.actions['edit-segment'] = (el) => segmentModal(S().segments.find((s) => s.id === el.dataset.id));
  A.actions['del-segment'] = (el) => A.confirm('Segment wirklich löschen?', () => { S().segments = S().segments.filter((s) => s.id !== el.dataset.id); A.save(); A.toast('Segment gelöscht'); A.go('segmente'); }, 'Löschen');
  const ruleText = (r) => `${(FIELD_DEFS.find((f) => f[0] === r.field) || [0, r.field])[1]} ${(OPS.find((o) => o[0] === r.op) || [0, r.op])[1]} „${r.field === 'stage' ? A.stageLabel(r.value) : r.value}"`;

  // ------------------------------------------------------------------ routes
  A.page('startseite', () => {
    const st = S(); const hidden = st.ui.guideHidden; const steps = A.guideSteps();
    const open = steps.filter((x) => !hidden[x.key]); const shown = open.filter((x) => !x.done).slice(0, 2);
    const monthAgo = Date.now() - 30 * 86400000;
    const openDeals = st.deals.filter((d) => d.stage !== 'won' && d.stage !== 'lost'); const won = st.deals.filter((d) => d.stage === 'won');
    const tasks = A.openTasks().sort((a, b) => a.due.localeCompare(b.due)).slice(0, 5);
    const recent = st.deals.slice().sort((a, b) => b.created.localeCompare(a.created)).slice(0, 5);
    const feed = st.notes.slice().sort((a, b) => b.at.localeCompare(a.at)).slice(0, 4);
    return { title: 'Startseite', html: `<div class="page">
      <div class="hello"><span data-testid="greeting">Guten Tag, ${esc(st.user.first)}!</span><span class="grow"></span><button class="btn sm ghost" data-action="open-guide" data-testid="btn-startguide">${A.ic('compass')} Startanleitung</button><button class="icon-btn" data-action="goto" data-to="einstellungen" title="Ansicht anpassen">${A.ic('segments')}</button></div>
      <div class="hero">${shown.length ? 'Ihr Start-Guide macht Ihre Lead-Anlage bereit.' : 'Ihr Konto ist startklar.'}</div>
      ${shown.map((x) => `<div class="guide-card" data-testid="guide-${x.key}"><span class="tick">${x.done ? '✓' : ''}</span><div class="txt"><b>${esc(x.title)}</b><small>${esc(x.text)}</small></div><button class="btn ${x.key === 'contacts' ? 'primary' : ''}" data-action="${x.act}" data-testid="guide-cta-${x.key}">${esc(x.cta)}</button><button class="icon-btn" data-action="guide-hide" data-key="${x.key}" title="Ausblenden" aria-label="Ausblenden">⋮</button></div>`).join('')}
      <div class="grid g4" style="margin:22px 0 16px">
        <div class="card kpi" data-testid="kpi-new-contacts"><div class="l">Neue Kontakte (30 Tage)</div><div class="v">${st.contacts.filter((c) => new Date(c.created).getTime() > monthAgo).length}</div></div>
        <div class="card kpi" data-testid="kpi-open-deals"><div class="l">Offene Deals</div><div class="v">${openDeals.length}</div></div>
        <div class="card kpi" data-testid="kpi-pipeline"><div class="l">Pipeline-Wert</div><div class="v">${A.eur(openDeals.reduce((s, d) => s + d.amount, 0))}</div></div>
        <div class="card kpi" data-testid="kpi-won"><div class="l">Gewonnener Umsatz</div><div class="v">${A.eur(won.reduce((s, d) => s + d.amount, 0))}</div></div></div>
      <div class="grid g3">
        <div class="card"><div class="card-h">Meine Aufgaben<span class="grow"></span><a href="#/aufgaben" style="font-weight:400">Alle</a></div><div class="card-b">${tasks.map((t) => `<div class="list-row"><div class="grow"><div class="t">${esc(t.title)}</div><div class="s">Fällig ${A.date(t.due)}${t.due < A.todayStr() ? ' · <span style="color:var(--bad)">überfällig</span>' : ''}</div></div></div>`).join('') || '<div class="empty">Keine offenen Aufgaben</div>'}</div></div>
        <div class="card"><div class="card-h">Zuletzt angelegte Deals</div><div class="card-b">${recent.map((d) => miniRow('#/deals/' + d.id, d.name, A.dealStageLabel(d.stage), `<b>${A.eur(d.amount)}</b>`)).join('') || '<div class="empty">Noch keine Deals</div>'}</div></div>
        <div class="card"><div class="card-h">Aktivitäten</div><div class="card-b">${feed.map((n) => { const o = n.objType === 'contacts' ? A.contact(n.objId) : S().deals.find((d) => d.id === n.objId); return `<div class="list-row"><div class="grow"><div class="t">${esc(n.text)}</div><div class="s">${o ? esc(o.name || A.fullName(o)) : ''} · ${A.date(n.at)}</div></div></div>`; }).join('') || '<div class="empty">Keine Aktivitäten</div>'}</div></div></div></div>` };
  });
  A.actions['guide-hide'] = (el) => { S().ui.guideHidden[el.dataset.key] = true; A.save(); A.rerender(); };
  A.actions['guide-contacts'] = () => A.actions['import-contacts']();
  A.actions['guide-form'] = () => A.actions['new-form'] && A.actions['new-form']();
  A.actions['guide-deal'] = () => A.actions['new-deal']();
  A.actions['guide-email'] = () => A.actions['new-email'] && A.actions['new-email']();
  A.actions['open-guide'] = () => {
    const steps = A.guideSteps(); const doneN = steps.filter((x) => x.done).length;
    A.modal({ title: 'Startanleitung', testid: 'guide-modal', body: `<p><b>${doneN} von ${steps.length}</b> Schritten erledigt</p>${steps.map((x) => `<div class="guide-card ${x.done ? 'done' : ''}"><span class="tick">${x.done ? '✓' : ''}</span><div class="txt"><b>${esc(x.title)}</b><small>${esc(x.text)}</small></div>${x.done ? '' : `<button class="btn sm" data-action="${x.act}">${esc(x.cta)}</button>`}</div>`).join('')}`, footer: '<button class="btn" data-action="close-modal">Schließen</button>' });
  };
  A.actions['ask-help'] = () => { S().ui.breezeOpen = true; A.save(); document.getElementById('breeze').classList.add('open'); A.chatAsk && A.chatAsk('Anleitung'); };

  A.page('kontakte', () => listPage('contacts', `<button class="btn" data-action="import-contacts" data-testid="btn-import">${A.ic('up')} Importieren</button>`));
  A.actions['import-contacts'] = () => {
    A.formModal({ title: 'Kontakte importieren', testid: 'form-import', wide: true, submit: 'Importieren',
      fields: [{ name: 'csv', label: 'Kontakte einfügen (eine Zeile pro Kontakt: Name; E-Mail; Unternehmen; Phase)', type: 'textarea', rows: 8, required: true, placeholder: 'Max Muster; max@muster.example; Muster GmbH; Lead' }],
      onSubmit: (v) => {
        let added = 0, skipped = 0;
        v.csv.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).forEach((line, i) => {
          const p = line.split(/[;\t,]/).map((x) => x.trim()); if (i === 0 && /^name$/i.test(p[0])) return;
          const [name = '', email = '', comp = '', stg = ''] = p; if (!name && !email) return;
          if (email && S().contacts.some((c) => c.email.toLowerCase() === email.toLowerCase())) { skipped++; return; }
          let co = comp && S().companies.find((c) => c.name.toLowerCase() === comp.toLowerCase());
          if (comp && !co) { co = { id: A.uid('co'), name: comp, domain: '', industry: '', city: '', country: 'Deutschland', employees: 0, phone: '', owner: S().user.name, created: A.nowIso() }; S().companies.unshift(co); }
          const stage = (CONTACT_STAGES.find((s) => s[0] === stg.toLowerCase() || s[1].toLowerCase() === stg.toLowerCase()) || ['lead'])[0];
          const parts = name.split(/\s+/); const last = parts.length > 1 ? parts.pop() : ''; const n = { id: A.uid('c'), first: parts.join(' '), last, email, phone: '', companyId: co ? co.id : '', title: '', stage, owner: S().user.name, source: 'Manuell', created: A.nowIso() };
          S().contacts.unshift(n); added++; A.fire && A.fire('contact_created', n);
        });
        A.save(); A.toast(`${added} Kontakte importiert${skipped ? `, ${skipped} Dubletten übersprungen` : ''}`); A.rerender(); A.updateBell();
      } });
  };
  A.page('kontakte/:id', ({ id }) => {
    const c = A.contact(id); if (!c) return notFound('kontakte', 'Kontakte'); const co = A.company(c.companyId);
    const deals = S().deals.filter((d) => d.contactId === id); const segs = S().segments.filter((sg) => A.segMembers(sg).some((x) => x.id === id));
    return { title: A.fullName(c), html: `<div class="page">${back('kontakte', 'Kontakte')}
      <div class="detail"><div class="card"><div class="card-b">
        <div style="display:flex;gap:12px;align-items:center">${A.avatar(A.fullName(c), 'lg')}<div><h1 data-testid="detail-name">${esc(A.fullName(c))}</h1><div class="sub">${esc([c.title, co && co.name].filter(Boolean).join(' bei '))}</div></div></div>
        <p style="margin:10px 0 0">${c.email ? esc(c.email) : '<span class="sub">Keine E-Mail-Adresse</span>'}</p>${qaBar('contacts', id)}
        <hr style="border:0;border-top:1px solid var(--line);margin:14px 0"><h3>Über diesen Kontakt</h3>
        ${prop('E-Mail', esc(c.email))}${prop('Telefonnummer', esc(c.phone))}${prop('Lebenszyklusphase', `<select class="in" data-change="inline-stage" data-id="${id}" data-testid="inline-stage">${stageOptsHtml(c.stage)}</select>`)}${prop('Kontakt-Inhaber', esc(c.owner))}${prop('Quelle', esc(c.source))}${prop('Erstellungsdatum', A.date(c.created))}
        <div style="display:flex;gap:8px;margin-top:14px"><button class="btn sm" data-action="edit" data-coll="contacts" data-id="${id}" data-testid="btn-edit">${A.ic('edit')} Bearbeiten</button><button class="btn sm danger" data-action="del" data-coll="contacts" data-id="${id}" data-testid="btn-delete">${A.ic('trash')} Löschen</button></div></div></div>
        <div class="card"><div class="card-b"><div class="tabs"><button class="tab active">Aktivitäten</button></div>${timeline('contacts', id)}</div></div>
        <div class="right"><div class="card" style="margin-bottom:14px"><div class="card-h">Unternehmen</div><div class="card-b">${co ? miniRow('#/unternehmen/' + co.id, co.name, [co.industry, co.city].filter(Boolean).join(' · ')) : '<span class="sub">Kein Unternehmen zugeordnet</span>'}</div></div>
        <div class="card" style="margin-bottom:14px"><div class="card-h">Deals<span class="grow"></span><button class="btn sm" data-action="new-deal" data-contact="${id}" data-company="${c.companyId}">${A.ic('plus')}</button></div><div class="card-b">${deals.map((d) => miniRow('#/deals/' + d.id, d.name, A.dealStageLabel(d.stage), `<b>${A.eur(d.amount)}</b>`)).join('') || '<span class="sub">Keine Deals</span>'}</div></div>
        <div class="card"><div class="card-h">Segmente</div><div class="card-b">${segs.map((sg) => `<div class="list-row"><a href="#/segmente/${sg.id}">${esc(sg.name)}</a></div>`).join('') || '<span class="sub">In keinem Segment</span>'}</div></div></div></div></div>` };
  });
  const stageOptsHtml = (cur) => CONTACT_STAGES.map((s) => `<option value="${s[0]}" ${s[0] === cur ? 'selected' : ''}>${s[1]}</option>`).join('');
  A.inputs['inline-stage'] = (el) => { const c = A.contact(el.dataset.id); c.stage = el.value; A.save(); A.toast('Lebenszyklusphase aktualisiert'); A.fire && A.fire('stage_changed', c); A.rerender(); };

  A.page('unternehmen', () => listPage('companies'));
  A.page('unternehmen/:id', ({ id }) => {
    const co = A.company(id); if (!co) return notFound('unternehmen', 'Unternehmen');
    const contacts = S().contacts.filter((c) => c.companyId === id), deals = S().deals.filter((d) => d.companyId === id);
    return { title: co.name, html: `<div class="page">${back('unternehmen', 'Unternehmen')}
      <div class="detail"><div class="card"><div class="card-b"><div style="display:flex;gap:12px;align-items:center">${A.avatar(co.name, 'lg sq')}<div><h1 data-testid="detail-name">${esc(co.name)}</h1><div class="sub">${esc(co.domain)}</div></div></div>${qaBar('companies', id)}
        <hr style="border:0;border-top:1px solid var(--line);margin:14px 0"><h3>Über dieses Unternehmen</h3>${prop('Branche', esc(co.industry))}${prop('Ort', esc([co.city, co.country].filter(Boolean).join(', ')))}${prop('Telefonnummer', esc(co.phone))}${prop('Mitarbeiter', A.num(co.employees))}${prop('Inhaber', esc(co.owner))}${prop('Erstellungsdatum', A.date(co.created))}
        <div style="display:flex;gap:8px;margin-top:14px"><button class="btn sm" data-action="edit" data-coll="companies" data-id="${id}" data-testid="btn-edit">${A.ic('edit')} Bearbeiten</button><button class="btn sm danger" data-action="del" data-coll="companies" data-id="${id}" data-testid="btn-delete">${A.ic('trash')} Löschen</button></div></div></div>
        <div class="card"><div class="card-b"><div class="tabs"><button class="tab active">Aktivitäten</button></div>${timeline('companies', id)}</div></div>
        <div class="right"><div class="card" style="margin-bottom:14px"><div class="card-h">Kontakte (${contacts.length})<span class="grow"></span><button class="btn sm" data-action="new-contact" data-company="${id}" data-testid="btn-add-contact">${A.ic('plus')}</button></div><div class="card-b">${contacts.map((c) => miniRow('#/kontakte/' + c.id, A.fullName(c), c.email)).join('') || '<span class="sub">Keine Kontakte</span>'}</div></div>
        <div class="card"><div class="card-h">Deals (${deals.length})<span class="grow"></span><button class="btn sm" data-action="new-deal" data-company="${id}">${A.ic('plus')}</button></div><div class="card-b">${deals.map((d) => miniRow('#/deals/' + d.id, d.name, A.dealStageLabel(d.stage), `<b>${A.eur(d.amount)}</b>`)).join('') || '<span class="sub">Keine Deals</span>'}</div></div></div></div></div>` };
  });

  // deals: board + table
  const dealsView = () => S().ui.dealsView || 'board';
  A.actions['deals-view'] = (el) => { S().ui.dealsView = el.dataset.v; A.save(); A.rerender(); };
  A.page('deals', () => {
    const toggle = `<div style="display:flex"><button class="btn sm ${dealsView() === 'board' ? 'primary' : ''}" data-action="deals-view" data-v="board" data-testid="view-board">Board</button><button class="btn sm ${dealsView() === 'table' ? 'primary' : ''}" data-action="deals-view" data-v="table" data-testid="view-table">Tabelle</button></div>`;
    if (dealsView() === 'table') return listPage('deals', toggle);
    const open = S().deals.filter((d) => d.stage !== 'won' && d.stage !== 'lost');
    return { title: 'Deals', html: `<div class="page"><div class="page-head"><h1>Deals</h1><span class="count">${open.length} offen · ${A.eur(open.reduce((s, d) => s + d.amount, 0))}</span><span class="grow"></span>${toggle}<button class="btn" data-action="export" data-coll="deals">${A.ic('down')} Exportieren</button><button class="btn primary" data-action="new" data-coll="deals" data-testid="btn-new-deal">Deal erstellen</button></div>
      <div class="board" data-testid="deal-board">${DEAL_STAGES.map(([k, l, p]) => { const ds = S().deals.filter((d) => d.stage === k); return `<div class="col" data-stage="${k}" data-testid="col-${k}"><div class="col-h">${esc(l)} (${ds.length})<small>${A.eur(ds.reduce((s, d) => s + d.amount, 0))} · ${Math.round(p * 100)} %</small></div>
        ${ds.map((d) => `<div class="dcard" draggable="true" data-id="${d.id}" data-testid="deal-card-${d.id}"><a class="t" href="#/deals/${d.id}">${esc(d.name)}</a><div class="m">${A.eur(d.amount)}${d.companyId ? ' · ' + esc(A.companyName(d.companyId)) : ''}</div><div class="m">Abschluss: ${A.date(d.close)}</div></div>`).join('')}</div>`; }).join('')}</div></div>`,
      after: () => {
        let dragId = null;
        document.querySelectorAll('.dcard').forEach((c) => { c.addEventListener('dragstart', (e) => { dragId = c.dataset.id; c.classList.add('dragging'); e.dataTransfer.setData('text/plain', dragId); }); c.addEventListener('dragend', () => c.classList.remove('dragging')); });
        document.querySelectorAll('.col').forEach((col) => { col.addEventListener('dragover', (e) => { e.preventDefault(); col.classList.add('over'); }); col.addEventListener('dragleave', () => col.classList.remove('over'));
          col.addEventListener('drop', (e) => { e.preventDefault(); const id = dragId || e.dataTransfer.getData('text/plain'); moveDeal(id, col.dataset.stage); }); });
      } };
  });
  function moveDeal(id, stage) { const d = S().deals.find((x) => x.id === id); if (!d || d.stage === stage) return A.rerender(); const was = d.stage; d.stage = stage; A.dealStageChanged(d, was); A.save(); A.toast(`„${d.name}" → ${A.dealStageLabel(stage)}`); A.rerender(); }
  A.moveDeal = moveDeal;
  A.page('deals/:id', ({ id }) => {
    const d = S().deals.find((x) => x.id === id); if (!d) return notFound('deals', 'Deals'); const co = A.company(d.companyId), ct = A.contact(d.contactId);
    return { title: d.name, html: `<div class="page">${back('deals', 'Deals')}
      <div class="detail"><div class="card"><div class="card-b"><h1 data-testid="detail-name">${esc(d.name)}</h1><div style="font-size:22px;margin:6px 0">${A.eur(d.amount)}</div>${A.chip(A.dealStageLabel(d.stage), d.stage === 'won' ? 'green' : d.stage === 'lost' ? 'red' : 'blue')}${qaBar('deals', id)}
        <hr style="border:0;border-top:1px solid var(--line);margin:14px 0"><h3>Über diesen Deal</h3>${prop('Deal-Phase', `<select class="in" data-change="inline-dealstage" data-id="${id}" data-testid="inline-dealstage">${DEAL_STAGES.map((s) => `<option value="${s[0]}" ${s[0] === d.stage ? 'selected' : ''}>${s[1]}</option>`).join('')}</select>`)}${prop('Abschlussdatum', A.date(d.close))}${prop('Deal-Inhaber', esc(d.owner))}${prop('Gewichteter Betrag', A.eur(d.amount * (DEAL_STAGES.find((s) => s[0] === d.stage) || [0, 0, 0])[2]))}
        <div style="display:flex;gap:8px;margin-top:14px;flex-wrap:wrap"><button class="btn sm" data-action="deal-set" data-id="${id}" data-stage="won" data-testid="btn-won">Gewonnen</button><button class="btn sm" data-action="deal-set" data-id="${id}" data-stage="lost">Verloren</button><button class="btn sm" data-action="edit" data-coll="deals" data-id="${id}" data-testid="btn-edit">${A.ic('edit')}</button><button class="btn sm danger" data-action="del" data-coll="deals" data-id="${id}" data-testid="btn-delete">${A.ic('trash')}</button></div></div></div>
        <div class="card"><div class="card-b"><div class="tabs"><button class="tab active">Aktivitäten</button></div>${timeline('deals', id)}</div></div>
        <div class="right"><div class="card" style="margin-bottom:14px"><div class="card-h">Unternehmen</div><div class="card-b">${co ? miniRow('#/unternehmen/' + co.id, co.name, co.city) : '<span class="sub">Keines</span>'}</div></div><div class="card"><div class="card-h">Kontakt</div><div class="card-b">${ct ? miniRow('#/kontakte/' + ct.id, A.fullName(ct), ct.email) : '<span class="sub">Keiner</span>'}</div></div></div></div></div>` };
  });
  A.inputs['inline-dealstage'] = (el) => moveDeal(el.dataset.id, el.value);
  A.actions['deal-set'] = (el) => moveDeal(el.dataset.id, el.dataset.stage);

  // segments pages
  A.page('segmente', () => ({ title: 'Segmente', html: `<div class="page"><div class="page-head"><h1>Segmente</h1><span class="count">${S().segments.length} Segmente</span><span class="grow"></span><button class="btn primary" data-action="new-segment" data-testid="btn-new-segment">Segment erstellen</button></div>
    <div class="tbl-wrap"><table class="tbl" data-testid="table-segments"><thead><tr><th>Name</th><th>Typ</th><th>Filter</th><th>Mitglieder</th><th>Erstellt</th><th></th></tr></thead><tbody>${S().segments.map((sg) => `<tr data-testid="row-segment-${sg.id}"><td><a class="lnk" href="#/segmente/${sg.id}">${esc(sg.name)}</a></td><td>${A.chip(sg.type === 'aktiv' ? 'Aktiv' : 'Statisch', sg.type === 'aktiv' ? 'green' : 'grey')}</td><td class="sub">${sg.rules.map(ruleText).map(esc).join(' <b>und</b> ')}</td><td>${A.segMembers(sg).length}</td><td>${A.date(sg.created)}</td><td class="act"><button class="icon-btn" data-action="edit-segment" data-id="${sg.id}">${A.ic('edit')}</button><button class="icon-btn" data-action="del-segment" data-id="${sg.id}">${A.ic('trash')}</button></td></tr>`).join('') || '<tr><td colspan="6"><div class="empty">Noch keine Segmente.</div></td></tr>'}</tbody></table></div></div>` }));
  A.page('segmente/:id', ({ id }) => {
    const sg = S().segments.find((s) => s.id === id); if (!sg) return notFound('segmente', 'Segmente'); const ms = A.segMembers(sg);
    return { title: sg.name, html: `<div class="page">${back('segmente', 'Segmente')}<div class="page-head"><h1>${esc(sg.name)}</h1>${A.chip(sg.type === 'aktiv' ? 'Aktiv' : 'Statisch', 'green')}<span class="count">${ms.length} Mitglieder</span><span class="grow"></span><button class="btn" data-action="edit-segment" data-id="${id}">${A.ic('edit')} Bearbeiten</button><button class="btn danger" data-action="del-segment" data-id="${id}">${A.ic('trash')} Löschen</button></div>
      <p class="sub">${sg.rules.map(ruleText).map(esc).join(' <b>und</b> ')}</p>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Name</th><th>E-Mail</th><th>Unternehmen</th><th>Phase</th></tr></thead><tbody>${ms.map((c) => `<tr><td><a class="lnk" href="#/kontakte/${c.id}">${A.avatar(A.fullName(c))} ${esc(A.fullName(c))}</a></td><td>${esc(c.email)}</td><td>${esc(A.companyName(c.companyId))}</td><td>${A.chip(A.stageLabel(c.stage), A.stageColor(c.stage))}</td></tr>`).join('') || '<tr><td colspan="4"><div class="empty">Keine Kontakte entsprechen den Filtern.</div></td></tr>'}</tbody></table></div></div>` };
  });
})();
