/* Sprocket CRM core: store, helpers, router, shell, modals, popovers. */
(function () {
  'use strict';
  const A = (window.A = {});
  const KEY = 'sprocket-crm-v1';

  // ------------------------------------------------------------------ helpers
  A.esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  A.eur = (n) => new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(n || 0);
  A.num = (n) => new Intl.NumberFormat('de-DE').format(n || 0);
  A.date = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '–');
  A.datetime = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–');
  A.uid = (p) => p + '-' + Math.random().toString(36).slice(2, 9);
  A.nowIso = () => new Date().toISOString();
  A.todayStr = () => new Date().toISOString().slice(0, 10);
  const esc = A.esc;

  A.ICONS = {
    home: '<path d="M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    users: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    building: '<rect x="5" y="3" width="14" height="18" rx="1"/><path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2"/>',
    deals: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M9 6V4h6v2M3 12h18"/>',
    segments: '<path d="M4 6h16M4 12h16M4 18h10"/>',
    megaphone: '<path d="M3 11v2a1 1 0 0 0 1 1h3l8 4V6L7 10H4a1 1 0 0 0-1 1z"/><path d="M19 9a4 4 0 0 1 0 6"/>',
    mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
    form: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    flag: '<path d="M5 21V4M5 4h12l-2 4 2 4H5"/>',
    page: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    pen: '<path d="M4 20l4-1L19 8l-3-3L5 16z"/>',
    dash: '<rect x="3" y="3" width="8" height="10"/><rect x="13" y="3" width="8" height="6"/><rect x="13" y="11" width="8" height="10"/><rect x="3" y="15" width="8" height="6"/>',
    flow: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="12" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8.5 6H12a3 3 0 0 1 3 3v.5M8.5 18H12a3 3 0 0 0 3-3v-.5"/>',
    more: '<circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    store: '<path d="M4 9l1-5h14l1 5M4 9v11h16V9M4 9a3 3 0 0 0 5.3 1.8A3 3 0 0 0 15 10.8 3 3 0 0 0 20 9"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17v.1"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
    bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4"/>',
    chev: '<path d="M6 9l6 6 6-6"/>',
    chevr: '<path d="M9 6l6 6-6 6"/>',
    spark: '<path d="M12 2l2.2 6.3L20 10l-5.8 1.7L12 18l-2.2-6.3L4 10l5.8-1.7z"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
    trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    edit: '<path d="M4 20l4-1L19 8l-3-3L5 16z"/>',
    down: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    up: '<path d="M12 16V5M7 9l5-5 5 5M5 20h14"/>',
    check: '<path d="M5 12l5 5 9-10"/>',
    note: '<path d="M6 3h9l4 4v14H6zM9 12h7M9 16h5"/>',
    cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    task: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 12l3 3 5-6"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M6 11a6 6 0 0 0 12 0M12 17v4"/>',
    bars: '<path d="M7 20v-9M12 20V4M17 20v-6"/>',
    compass: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19"/>',
    arrow: '<path d="M4 14l5-5v3c6 0 9 2 11 7-3-3-6-4-11-4v3z"/>',
    sprocket: '<circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4M5 5l2.8 2.8M16.2 16.2L19 19M19 5l-2.8 2.8M7.8 16.2L5 19"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.1"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  };
  A.ic = (n, cls) => `<svg class="ic ${cls || ''}" viewBox="0 0 24 24" aria-hidden="true">${A.ICONS[n] || ''}</svg>`;

  A.chip = (t, color) => `<span class="chip ${color || ''}">${esc(t)}</span>`;
  A.initials = (s) => String(s || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
  A.avatar = (s, cls) => `<span class="av ${cls || ''}">${esc(A.initials(s))}</span>`;
  A.stageLabel = (k) => (CONTACT_STAGES.find((s) => s[0] === k) || [0, k || '–'])[1];
  A.dealStageLabel = (k) => (DEAL_STAGES.find((s) => s[0] === k) || [0, k || '–'])[1];
  A.stageColor = (k) => ({ subscriber: 'grey', lead: 'blue', mql: 'purple', sql: 'purple', opportunity: 'orange', customer: 'green', evangelist: 'green', other: 'grey' }[k] || 'grey');
  A.statusColor = (k) => ({ aktiv: 'green', 'veröffentlicht': 'green', gesendet: 'green', geplant: 'blue', entwurf: 'grey', beendet: 'grey', pausiert: 'orange' }[k] || 'grey');
  A.fullName = (c) => [c.first, c.last].filter(Boolean).join(' ') || c.email || '(ohne Namen)';
  A.company = (id) => A.S.companies.find((c) => c.id === id);
  A.contact = (id) => A.S.contacts.find((c) => c.id === id);
  A.companyName = (id) => (A.company(id) || {}).name || '';
  A.sw = (checked, attrs) => `<label class="sw"><input type="checkbox" ${checked ? 'checked' : ''} ${attrs || ''}><span></span></label>`;

  // ------------------------------------------------------------------ store
  function load() {
    const q = new URLSearchParams(location.search);
    try {
      if (q.get('reset') === '1' || q.get('empty') === '1') localStorage.removeItem(KEY);
      const raw = localStorage.getItem(KEY);
      if (raw) return JSON.parse(raw);
    } catch (e) { /* storage blocked: fall back to memory */ }
    return makeSeed({ empty: q.get('empty') === '1' });
  }
  A.save = () => { try { localStorage.setItem(KEY, JSON.stringify(A.S)); } catch (e) { /* ignore */ } };
  A.reset = (empty) => {
    try { localStorage.removeItem(KEY); } catch (e) { /* ignore */ }
    A.S = makeSeed({ empty: !!empty });
    A.save(); A.shell(); A.render();
    A.toast(empty ? 'Leeres Konto erstellt' : 'Testdaten zurückgesetzt');
  };

  // ------------------------------------------------------------------ routing
  const routes = [];
  A.page = (pattern, fn) => {
    const keys = [];
    const re = new RegExp('^' + pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '$');
    routes.push({ re, keys, fn });
  };
  // Artifact-safe hashes: only plain "#name" (no slashes), so "kontakte/c1" is stored as "#kontakte--c1".
  A.toHash = (p) => '#' + String(p).replace(/^\/+/, '').replace(/\//g, '--');
  A.go = (path) => { const h = A.toHash(path); if (location.hash === h) A.render(); else location.hash = h; };
  A.path = () => (location.hash.replace(/^#\/?/, '').replace(/--/g, '/') || 'startseite').split('?')[0];
  A.render = function () {
    const path = A.path();
    let out = null;
    for (const r of routes) {
      const m = r.re.exec(path);
      if (m) { const p = {}; r.keys.forEach((k, i) => (p[k] = decodeURIComponent(m[i + 1]))); out = r.fn(p); break; }
    }
    if (!out) out = { title: 'Nicht gefunden', html: '<div class="page"><div class="empty"><h2>Seite nicht gefunden</h2><a href="#/startseite">Zur Startseite</a></div></div>' };
    if (typeof out === 'string') out = { html: out };
    const main = document.getElementById('main');
    main.innerHTML = out.html;
    main.scrollTop = 0;
    document.querySelectorAll('.nav-item').forEach((el) => {
      const r = el.getAttribute('data-route');
      el.classList.toggle('active', path === r || path.startsWith(r + '/'));
    });
    if (out.after) out.after();
    A.closePop();
  };
  A.rerender = () => { const sc = document.getElementById('main').scrollTop; A.render(); document.getElementById('main').scrollTop = sc; };

  // ------------------------------------------------------------------ actions
  A.actions = {};   // data-action="name"  -> (el, ev)
  A.inputs = {};    // data-input="name"   -> (el, ev)  (input/change)
  document.addEventListener('click', (ev) => {
    const lnk = ev.target.closest('a[href^="#/"]');
    if (lnk) { ev.preventDefault(); A.go(lnk.getAttribute('href').slice(2)); }
    const el = ev.target.closest('[data-action]');
    if (el) {
      const fn = A.actions[el.dataset.action];
      if (fn) { if (el.tagName === 'A' && !el.getAttribute('href')) ev.preventDefault(); fn(el, ev); }
    }
    if (!ev.target.closest('.pop') && !ev.target.closest('[data-pop]')) A.closePop();
    if (!ev.target.closest('.search')) { const r = document.getElementById('search-results'); if (r) r.hidden = true; }
  });
  document.addEventListener('input', (ev) => { const el = ev.target.closest('[data-input]'); if (el && A.inputs[el.dataset.input]) A.inputs[el.dataset.input](el, ev); });
  document.addEventListener('change', (ev) => { const el = ev.target.closest('[data-change]'); if (el && A.inputs[el.dataset.change]) A.inputs[el.dataset.change](el, ev); });
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') { A.closeModal(); A.closePop(); } });
  window.addEventListener('hashchange', () => A.render());

  // ------------------------------------------------------------------ toast, popover, modal
  A.toast = (msg) => {
    const root = document.getElementById('toast-root'); if (!root) return;
    const t = document.createElement('div'); t.className = 'toast'; t.setAttribute('data-testid', 'toast'); t.textContent = msg; root.appendChild(t);
    setTimeout(() => t.remove(), 3200);
  };
  A.closePop = () => { document.querySelectorAll('.pop').forEach((p) => p.remove()); };
  A.pop = (anchor, html, opts) => {
    A.closePop();
    const p = document.createElement('div'); p.className = 'pop'; p.innerHTML = html;
    document.body.appendChild(p);
    const r = anchor.getBoundingClientRect(); const w = p.offsetWidth;
    const right = opts && opts.align === 'right';
    p.style.top = r.bottom + 6 + 'px';
    p.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, right ? r.right - w : r.left)) + 'px';
    return p;
  };
  A.modal = ({ title, body, footer, wide, onMount, testid }) => {
    A.closeModal();
    const o = document.createElement('div'); o.className = 'overlay'; o.id = 'overlay';
    o.innerHTML = `<div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-label="${esc(title)}" data-testid="${esc(testid || 'modal')}">
      <div class="modal-h"><span>${esc(title)}</span><button class="icon-btn" data-action="close-modal" aria-label="Schließen">${A.ic('x')}</button></div>
      <div class="modal-b">${body}</div>${footer ? `<div class="modal-f">${footer}</div>` : ''}</div>`;
    o.addEventListener('mousedown', (e) => { if (e.target === o) A.closeModal(); });
    document.getElementById('modal-root').appendChild(o);
    const f = o.querySelector('input:not([type=checkbox]),select,textarea'); if (f) f.focus();
    if (onMount) onMount(o);
    return o;
  };
  // downloads are blocked in sandboxed pages, so exports are shown as text with a copy button
  A.textModal = (title, text) => {
    A.modal({ title, wide: true, testid: 'text-modal', body: `<textarea class="in" id="copy-text" rows="14" readonly style="font-family:ui-monospace,Menlo,monospace;font-size:12px">${esc(text)}</textarea>`,
      footer: '<button class="btn primary" data-action="copy-text" data-testid="btn-copy">Kopieren</button><button class="btn" data-action="close-modal">Schließen</button>' });
  };
  A.actions['copy-text'] = () => {
    const t = document.getElementById('copy-text'); if (!t) return; t.focus(); t.select();
    const fail = () => A.toast('Text ist markiert, bitte mit Strg/Cmd+C kopieren');
    try { navigator.clipboard.writeText(t.value).then(() => A.toast('In die Zwischenablage kopiert'), fail); } catch (e) { fail(); }
  };
  A.closeModal = () => { const o = document.getElementById('overlay'); if (o) o.remove(); };
  A.actions['close-modal'] = () => A.closeModal();
  A.confirm = (msg, fn, label) => {
    A.modal({ title: 'Bitte bestätigen', testid: 'confirm', body: `<p>${esc(msg)}</p>`,
      footer: `<button class="btn primary" data-action="confirm-yes" data-testid="confirm-yes">${esc(label || 'Bestätigen')}</button><button class="btn" data-action="close-modal">Abbrechen</button>` });
    A.actions['confirm-yes'] = () => { A.closeModal(); fn(); };
  };

  // generic form field renderer
  A.fieldHtml = (f, val) => {
    const v = val == null ? (f.def == null ? '' : f.def) : val;
    const id = 'f-' + f.name; const req = f.required ? 'required' : '';
    let inp;
    if (f.type === 'select') inp = `<select class="in" id="${id}" name="${f.name}" data-testid="field-${f.name}" ${req}>${(f.options || []).map((o) => { const [k, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(k)}" ${String(k) === String(v) ? 'selected' : ''}>${esc(l)}</option>`; }).join('')}</select>`;
    else if (f.type === 'textarea') inp = `<textarea class="in" id="${id}" name="${f.name}" rows="${f.rows || 4}" data-testid="field-${f.name}" ${req}>${esc(v)}</textarea>`;
    else if (f.type === 'checkbox') return `<div class="fld chkline"><label><input type="checkbox" name="${f.name}" data-testid="field-${f.name}" ${v ? 'checked' : ''}> ${esc(f.label)}</label></div>`;
    else inp = `<input class="in" id="${id}" type="${f.type || 'text'}" name="${f.name}" value="${esc(v)}" data-testid="field-${f.name}" ${f.step ? 'step="' + f.step + '"' : ''} ${req} ${f.placeholder ? 'placeholder="' + esc(f.placeholder) + '"' : ''}>`;
    return `<div class="fld"><label for="${id}">${esc(f.label)}${f.required ? ' *' : ''}</label>${inp}</div>`;
  };
  A.formModal = ({ title, fields, values, submit, onSubmit, wide, extra, testid }) => {
    values = values || {};
    const o = A.modal({
      title, wide, testid: testid || 'form-modal',
      body: `<form id="modal-form" novalidate><div id="form-err"></div>${fields.map((f) => A.fieldHtml(f, values[f.name])).join('')}${extra || ''}</form>`,
      footer: `<button class="btn primary" type="submit" form="modal-form" data-testid="btn-save">${esc(submit || 'Speichern')}</button><button class="btn" data-action="close-modal" data-testid="btn-cancel">Abbrechen</button>`,
    });
    const form = o.querySelector('#modal-form');
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const out = {};
      for (const f of fields) {
        const el = form.elements[f.name]; if (!el) continue;
        out[f.name] = f.type === 'checkbox' ? el.checked : f.type === 'number' ? (el.value === '' ? 0 : Number(el.value)) : String(el.value).trim();
        if (f.required && (out[f.name] === '' || out[f.name] == null)) return A.formError(f.label + ' ist ein Pflichtfeld.');
        if (f.type === 'email' && out[f.name] && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(out[f.name])) return A.formError('Bitte geben Sie eine gültige E-Mail-Adresse ein.');
      }
      const res = onSubmit(out, form);
      if (typeof res === 'string') return A.formError(res);
      if (res !== false) A.closeModal();
    });
    return o;
  };
  A.formError = (msg) => { const e = document.getElementById('form-err'); if (e) e.innerHTML = `<div class="err" data-testid="form-error" role="alert">${esc(msg)}</div>`; };

  // ------------------------------------------------------------------ shell
  const NAV = [
    { r: 'startseite', label: 'Startseite', icon: 'home' },
    { gap: true },
    { r: 'kontakte', label: 'Kontakte', icon: 'users' },
    { r: 'unternehmen', label: 'Unternehmen', icon: 'building' },
    { r: 'deals', label: 'Deals', icon: 'deals' },
    { r: 'segmente', label: 'Segmente', icon: 'segments' },
    { sec: 'Marketing', items: [
      { r: 'aeo', label: 'AEO', icon: 'megaphone' },
      { r: 'marketing-emails', label: 'Marketing-E-Mails', icon: 'mail' },
      { r: 'formulare', label: 'Formulare', icon: 'form' },
      { r: 'kampagnen', label: 'Kampagnen', icon: 'flag', badge: true } ] },
    { sec: 'Content', items: [
      { r: 'website-seiten', label: 'Website-Seiten', icon: 'page' },
      { r: 'blog', label: 'Blog', icon: 'pen' } ] },
    { sec: 'Plattform', items: [
      { r: 'dashboards', label: 'Dashboards', icon: 'dash' },
      { r: 'workflows', label: 'Workflows', icon: 'flow', badge: true } ] },
  ];
  const navItem = (i) => `<a class="nav-item" href="#/${i.r}" data-route="${i.r}" data-testid="nav-${i.r}" title="${esc(i.label)}">${A.ic(i.icon)}<span>${esc(i.label)}</span>${i.badge ? `<span class="badge" title="In Ihrem Tarif eingeschränkt">${A.ic('info')}</span>` : ''}</a>`;

  A.guideSteps = () => [
    { key: 'contacts', title: 'Ihre vorhandenen Kontakte hinzufügen', text: 'Organisieren, tracken und verwalten Sie Ihre wertvollen Leads in Ihrer Sprocket-Kontaktdatenbank.', cta: 'Kontakte hinzufügen', act: 'guide-contacts', done: A.S.contacts.length > 0 },
    { key: 'form', title: 'Ein Formular erstellen', text: 'Erfassen Sie Leads auf Ihrer Website und senden Sie sie direkt an Sprocket.', cta: 'Formular erstellen', act: 'guide-form', done: A.S.forms.length > 0 },
    { key: 'deal', title: 'Ihren ersten Deal anlegen', text: 'Verfolgen Sie Ihre Verkaufschancen in einer übersichtlichen Pipeline.', cta: 'Deal erstellen', act: 'guide-deal', done: A.S.deals.length > 0 },
    { key: 'email', title: 'Eine Marketing-E-Mail verfassen', text: 'Sprechen Sie Ihre Segmente gezielt an.', cta: 'E-Mail erstellen', act: 'guide-email', done: A.S.emails.length > 0 },
  ];

  A.shell = function () {
    const S = A.S;
    const nav = NAV.map((n) => {
      if (n.gap) return '<div class="nav-gap"></div>';
      if (n.sec) { const closed = S.ui.collapsed[n.sec]; return `<button class="nav-sec ${closed ? 'closed' : ''}" data-action="toggle-sec" data-sec="${n.sec}" data-testid="sec-${n.sec}">${A.ic('chev')}${esc(n.sec)}</button><div class="nav-sec-items ${closed ? 'closed' : ''}">${n.items.map(navItem).join('')}</div>`; }
      return navItem(n);
    }).join('');
    document.getElementById('app').innerHTML = `
      <header class="topbar">
        <a class="logo" href="#/startseite" aria-label="Sprocket">${A.ic('sprocket')}</a>
        <div class="search"><input id="gsearch" data-input="gsearch" data-testid="global-search" placeholder="In Sprocket suchen" autocomplete="off">${A.ic('search')}<div class="search-results" id="search-results" hidden></div></div>
        <button class="tb-btn spark ${S.ui.breezeOpen ? 'on' : ''}" data-action="toggle-breeze" data-testid="toggle-assistant" title="Assistent">${A.ic('spark')}</button>
        <div class="spacer"></div>
        <button class="tb-btn" data-pop data-action="menu-demo" data-testid="tb-demo" title="Testdaten laden oder alles löschen">${A.ic('arrow')} Demo-Daten</button>
        <button class="tb-btn" data-action="upgrade" data-testid="tb-upgrade">${A.ic('arrow')} Upgraden</button>
        <div class="tb-sep"></div>
        <button class="tb-btn" data-pop data-action="menu-create" title="Erstellen" data-testid="tb-create">${A.ic('plus')}</button>
        <button class="tb-btn" data-action="log-call" title="Anrufe" data-testid="tb-calls">${A.ic('phone')}</button>
        <button class="tb-btn" data-action="goto" data-to="marketplace" title="Marketplace" data-testid="tb-marketplace">${A.ic('store')}</button>
        <button class="tb-btn" data-pop data-action="menu-help" title="Hilfe" data-testid="tb-help">${A.ic('help')}</button>
        <button class="tb-btn" data-action="goto" data-to="einstellungen" title="Einstellungen" data-testid="tb-settings">${A.ic('gear')}</button>
        <button class="tb-btn" data-pop data-action="menu-bell" title="Benachrichtigungen" data-testid="tb-bell">${A.ic('bell')}<span class="dot" id="bell-dot" hidden></span></button>
        <button class="tb-btn" data-pop data-action="menu-credits" data-testid="tb-credits">${A.ic('copy')} Kein Guthaben</button>
        <button class="tb-btn" data-pop data-action="menu-user" data-testid="tb-user"><span class="avatar-dot"></span> ${esc(S.user.name)} ${A.ic('chev')}</button>
      </header>
      <div class="body">
        <nav class="sidebar" aria-label="Hauptnavigation">
          ${nav}
          <a class="nav-item nav-more" href="#/mehr" data-route="mehr" data-testid="nav-mehr" title="Mehr">${A.ic('more')}<span>Mehr</span><span class="chev">${A.ic('chevr')}</span></a>
          <button class="btn-upgrade" data-action="upgrade" data-testid="nav-upgrade">Upgrade auf Starter</button>
          <div class="nav-fill"></div>
          <div class="guide-mini"><b>Complete your setup and reach your goals faster.</b><button data-action="open-guide" data-testid="start-guide">${A.ic('compass')} Continue</button></div>
        </nav>
        <aside class="breeze ${S.ui.breezeOpen ? 'open' : ''}" id="breeze" data-testid="assistant"></aside>
        <main class="main" id="main"></main>
      </div>
      <div id="modal-root"></div><div id="toast-root"></div>`;
    if (A.drawBreeze) A.drawBreeze();
    A.updateBell();
  };

  A.openTasks = () => A.S.tasks.filter((t) => !t.done);
  A.updateBell = () => {
    const dot = document.getElementById('bell-dot'); if (!dot) return;
    const n = A.openTasks().filter((t) => t.due && t.due <= A.todayStr()).length;
    dot.hidden = !n; dot.textContent = n;
  };

  A.actions['toggle-sec'] = (el) => { A.S.ui.collapsed[el.dataset.sec] = !A.S.ui.collapsed[el.dataset.sec]; A.save(); A.shell(); A.render(); };
  A.actions['toggle-breeze'] = () => { A.S.ui.breezeOpen = !A.S.ui.breezeOpen; A.save(); document.getElementById('breeze').classList.toggle('open', A.S.ui.breezeOpen); document.querySelector('.tb-btn.spark').classList.toggle('on', A.S.ui.breezeOpen); };
  A.actions.goto = (el) => A.go(el.dataset.to);
  A.actions.upgrade = () => A.modal({ title: 'Upgrade auf Starter', testid: 'upgrade-modal', body: `<div class="grid g2"><div class="card"><div class="card-b"><h3>Kostenlos</h3><p class="sub">Aktueller Tarif</p><ul><li>Kontakte, Unternehmen, Deals</li><li>1 Dashboard</li><li>Formulare</li></ul></div></div><div class="card" style="border-color:var(--accent)"><div class="card-b"><h3>Starter</h3><p><b>ab 18 € / Monat</b></p><ul><li>Workflows & Kampagnen</li><li>Unbegrenzte Marketing-E-Mails</li><li>Entfernt Sprocket-Branding</li></ul></div></div></div><p class="mini">Dies ist eine Demo: es werden keine Zahlungen verarbeitet.</p>`, footer: `<button class="btn primary" data-action="close-modal">Demo-Upgrade testen</button><button class="btn" data-action="close-modal">Später</button>` });

  // popover menus
  A.actions['menu-create'] = (el) => A.pop(el, `<div class="hd">Erstellen</div>
    ${[['new-contact', 'users', 'Kontakt'], ['new-company', 'building', 'Unternehmen'], ['new-deal', 'deals', 'Deal'], ['new-task', 'task', 'Aufgabe'], ['new-meeting', 'cal', 'Meeting'], ['log-call', 'phone', 'Anruf protokollieren']].map((x) => `<button class="it" data-action="${x[0]}" data-testid="create-${x[0]}">${A.ic(x[1])} ${x[2]}</button>`).join('')}`, { align: 'right' });
  A.actions['menu-demo'] = (el) => A.pop(el, `<div class="hd">Demo-Daten</div><button class="it" data-action="reset-demo" data-testid="demo-sample">${A.ic('arrow')} Testdaten laden</button><button class="it" data-action="reset-empty" data-testid="demo-empty">${A.ic('trash')} Alle Daten löschen (leeres Konto)</button><hr><div class="note">Ihre Änderungen bleiben in diesem Browser gespeichert, bis Sie zurücksetzen.</div>`, { align: 'right' });
  A.actions['menu-help'] = (el) => A.pop(el, `<div class="hd">Hilfe</div><button class="it" data-action="open-guide">${A.ic('compass')} Startanleitung</button><button class="it" data-action="ask-help">${A.ic('spark')} Assistenten fragen</button><button class="it" data-action="goto" data-to="einstellungen">${A.ic('gear')} Einstellungen</button><hr><div class="note">Sprocket CRM · Demo-Version 1.0<br>Alle Daten sind fiktiv.</div>`, { align: 'right' });
  A.actions['menu-credits'] = (el) => A.pop(el, `<div class="hd">Guthaben</div><div class="note">Sie haben aktuell kein Guthaben für KI-Funktionen. Der Assistent beantwortet Fragen zu Ihren CRM-Daten trotzdem lokal.</div>`, { align: 'right' });
  A.actions['menu-user'] = (el) => A.pop(el, `<div class="hd">${esc(A.S.user.name)}</div><button class="it" data-action="goto" data-to="einstellungen">${A.ic('gear')} Einstellungen</button><button class="it" data-action="reset-demo" data-testid="user-reset">${A.ic('arrow')} Testdaten zurücksetzen</button><button class="it" data-action="reset-empty" data-testid="user-empty">${A.ic('trash')} Leeres Konto starten</button>`, { align: 'right' });
  A.actions['menu-bell'] = (el) => {
    const due = A.openTasks().filter((t) => t.due && t.due <= A.todayStr());
    const subs = A.S.forms.flatMap((f) => f.submissions.map((s) => ({ f, s }))).sort((a, b) => b.s.at.localeCompare(a.s.at)).slice(0, 3);
    A.pop(el, `<div class="hd">Benachrichtigungen</div>${due.map((t) => `<a class="it" href="#/aufgaben">${A.ic('task')} Fällig: ${esc(t.title)}</a>`).join('')}${subs.map((x) => `<a class="it" href="#/formulare/${x.f.id}">${A.ic('form')} ${esc(x.s.data.email || 'Einsendung')} · ${esc(x.f.name)}</a>`).join('')}${!due.length && !subs.length ? '<div class="note">Keine neuen Benachrichtigungen.</div>' : ''}`, { align: 'right' });
  };
  A.actions['reset-demo'] = () => A.confirm('Alle Änderungen verwerfen und die Testdaten neu laden?', () => A.reset(false), 'Zurücksetzen');
  A.actions['reset-empty'] = () => A.confirm('Alle Daten löschen und mit einem leeren Konto starten?', () => A.reset(true), 'Leeren');

  // global search
  A.inputs.gsearch = (el) => {
    const q = el.value.trim().toLowerCase(); const box = document.getElementById('search-results');
    if (!q) { box.hidden = true; return; }
    const S = A.S; const out = [];
    const grp = (title, items) => { if (items.length) out.push(`<div class="grp">${title}</div>` + items.slice(0, 5).join('')); };
    grp('Kontakte', S.contacts.filter((c) => (A.fullName(c) + c.email + A.companyName(c.companyId)).toLowerCase().includes(q)).map((c) => `<a href="#/kontakte/${c.id}">${esc(A.fullName(c))} <span class="mini">${esc(c.email)}</span></a>`));
    grp('Unternehmen', S.companies.filter((c) => (c.name + c.domain).toLowerCase().includes(q)).map((c) => `<a href="#/unternehmen/${c.id}">${esc(c.name)}</a>`));
    grp('Deals', S.deals.filter((d) => d.name.toLowerCase().includes(q)).map((d) => `<a href="#/deals/${d.id}">${esc(d.name)} <span class="mini">${A.eur(d.amount)}</span></a>`));
    grp('Marketing-E-Mails', S.emails.filter((d) => (d.name + d.subject).toLowerCase().includes(q)).map((d) => `<a href="#/marketing-emails/${d.id}">${esc(d.name)}</a>`));
    grp('Blog', S.posts.filter((d) => d.title.toLowerCase().includes(q)).map((d) => `<a href="#/blog/${d.id}">${esc(d.title)}</a>`));
    box.innerHTML = out.join('') || '<div class="none">Keine Ergebnisse</div>'; box.hidden = false;
  };
  A.actions['search-results'] = () => {};

  A.start = function () {
    A.S = load();
    A.shell(); A.render(); A.save();
    window.__crm = { state: () => A.S, reset: A.reset, go: A.go };   // handy for automation / tests
  };
})();
