/* Zephyr: the AI-assistant side panel (Breeze-style). Rule-based, answers from the CRM data, no network. */
(function () {
  'use strict';
  const A = window.A; const esc = A.esc; const S = () => A.S;

  const chats = () => S().ui.chats;
  const cur = () => chats().find((c) => c.id === S().ui.chatId);
  const view = { name: 'chat' };           // chat | list | artifacts | projects | memories | prompts
  const PROMPTS = ['Fasse meine Pipeline zusammen', 'Welche Aufgaben sind überfällig?', 'Zeige meine nächsten Meetings', 'Erstelle Kontakt Max Muster max.muster@beispiel.example bei Muster GmbH'];

  // ------------------------------------------------------------------ responder
  function link(href, text) { return `<a href="#/${href}">${esc(text)}</a>`; }
  function respond(text) {
    const t = text.toLowerCase(); const st = S();
    const open = st.deals.filter((d) => !['won', 'lost'].includes(d.stage));
    const email = (text.match(/[\w.+-]+@[\w-]+\.[\w.-]+/) || [])[0];

    if (/(erstell|leg|füg|neu).*(kontakt)|kontakt.*(erstell|anleg|hinzufüg)/.test(t) && email) {
      const before = text.split(email)[0].replace(/.*kontakt/i, '').replace(/[,;:]/g, ' ').trim();
      const comp = (text.split(email)[1] || '').replace(/^[\s,;]*(bei|von|@)?\s*/i, '').replace(/[.!]$/, '').trim();
      if (st.contacts.some((c) => c.email && c.email.toLowerCase() === email.toLowerCase())) return { html: `<p>Ein Kontakt mit <b>${esc(email)}</b> existiert bereits.</p>` };
      let co = comp && st.companies.find((c) => c.name.toLowerCase() === comp.toLowerCase());
      if (comp && !co) { co = { id: A.uid('co'), name: comp, domain: '', industry: '', city: '', country: 'Deutschland', employees: 0, phone: '', owner: st.user.name, created: A.nowIso() }; st.companies.unshift(co); }
      const parts = before.split(/\s+/).filter(Boolean); const last = parts.length > 1 ? parts.pop() : '';
      const c = { id: A.uid('c'), first: parts.join(' '), last, email, phone: '', companyId: co ? co.id : '', title: '', stage: 'lead', owner: st.user.name, source: 'Manuell', created: A.nowIso() };
      st.contacts.unshift(c); A.fire && A.fire('contact_created', c); A.save();
      return { html: `<p>Erledigt. Ich habe den Kontakt ${link('kontakte/' + c.id, A.fullName(c))} angelegt${co ? ' (' + esc(co.name) + ')' : ''}, Phase: Lead.</p>`, refresh: true };
    }
    if (/kontakt/.test(t) && /(hinzufüg|erstell|anleg|import)/.test(t)) return { html: '<p>Gerne! Geben Sie mir Name und E-Mail, z. B. <i>„Erstelle Kontakt Max Muster max@muster.example bei Muster GmbH"</i>. Oder importieren Sie mehrere Kontakte auf einmal.</p>', btns: [['Kontakt erstellen', 'new-contact'], ['Kontakte importieren', 'import-contacts']] };
    if (/zusammen|überblick|übersicht|status/.test(t)) {
      const won = st.deals.filter((d) => d.stage === 'won');
      return { html: `<p>Das ist Ihr aktueller Stand:</p><ul><li><b>${st.contacts.length}</b> Kontakte in <b>${st.companies.length}</b> Unternehmen</li><li><b>${open.length}</b> offene Deals über <b>${A.eur(open.reduce((s, d) => s + d.amount, 0))}</b></li><li>Gewonnen: <b>${A.eur(won.reduce((s, d) => s + d.amount, 0))}</b> (${won.length} Deals)</li><li><b>${A.openTasks().length}</b> offene Aufgaben, <b>${st.meetings.length}</b> Meetings</li></ul>` };
    }
    if (/meeting|termin/.test(t)) return { html: st.meetings.length ? `<p>Ihre nächsten Meetings:</p><ul>${st.meetings.slice().sort((a, b) => a.at.localeCompare(b.at)).slice(0, 4).map((m) => `<li><b>${esc(m.title)}</b> · ${A.datetime(m.at)}</li>`).join('')}</ul>` : '<p>Sie haben keine anstehenden Meetings.</p>', btns: [['Meeting planen', 'new-meeting']] };
    if (/aufgabe|to-?do|überfällig/.test(t)) { const od = A.openTasks().filter((x) => x.due < A.todayStr()); return { html: `<p>Sie haben <b>${A.openTasks().length}</b> offene Aufgaben, davon <b>${od.length}</b> überfällig.</p><ul>${A.openTasks().sort((a, b) => a.due.localeCompare(b.due)).slice(0, 5).map((x) => `<li>${esc(x.title)} · ${A.date(x.due)}</li>`).join('')}</ul>`, btns: [['Aufgabe erstellen', 'new-task']] }; }
    if (/deal|pipeline|umsatz/.test(t)) return { html: `<p>Ihre Pipeline nach Phase:</p><ul>${DEAL_STAGES.map((s) => { const ds = st.deals.filter((d) => d.stage === s[0]); return ds.length ? `<li>${s[1]}: <b>${ds.length}</b> · ${A.eur(ds.reduce((a, d) => a + d.amount, 0))}</li>` : ''; }).join('')}</ul><p>${link('deals', 'Zum Deal-Board')}</p>` };
    if (/lead|organisier|segment/.test(t)) {
      const by = CONTACT_STAGES.map((s) => [s[1], st.contacts.filter((c) => c.stage === s[0]).length]).filter((x) => x[1]);
      const noMail = st.contacts.filter((c) => !c.email).length;
      return { html: `<p>So verteilen sich Ihre Kontakte:</p><ul>${by.map((x) => `<li>${esc(x[0])}: <b>${x[1]}</b></li>`).join('')}</ul>${noMail ? `<p>⚠ ${noMail} Kontakt(e) ohne E-Mail-Adresse.</p>` : ''}<p>Tipp: Legen Sie ein ${link('segmente', 'Segment')} an, um Leads gezielt anzusprechen.</p>`, btns: [['Segment erstellen', 'new-segment']] };
    }
    if (/anleitung|hilfe|starten|start|wie/.test(t)) return { html: '<p>So starten Sie in Sprocket:</p><ol><li>Kontakte importieren oder anlegen</li><li>Ein Formular erstellen und Leads sammeln</li><li>Deals in der Pipeline verfolgen</li><li>Segmente bilden und Marketing-E-Mails senden</li><li>Workflows automatisieren Routineaufgaben</li></ol>', btns: [['Startanleitung öffnen', 'open-guide']] };
    const q = t.replace(/[?!.]/g, '').trim(); const words = q.split(/\s+/).filter((w) => w.length > 2);
    const hits = st.contacts.filter((c) => words.some((w) => (A.fullName(c) + c.email + A.companyName(c.companyId)).toLowerCase().includes(w))).slice(0, 4);
    const cos = st.companies.filter((c) => words.some((w) => c.name.toLowerCase().includes(w))).slice(0, 3);
    if (hits.length || cos.length) return { html: `<p>Das habe ich gefunden:</p><ul>${hits.map((c) => `<li>${link('kontakte/' + c.id, A.fullName(c))} · ${esc(c.email)}</li>`).join('')}${cos.map((c) => `<li>${link('unternehmen/' + c.id, c.name)}</li>`).join('')}</ul>` };
    return { html: '<p>Dazu habe ich in Ihren CRM-Daten nichts gefunden. Ich kann Ihre Pipeline zusammenfassen, Kontakte anlegen, Aufgaben und Meetings anzeigen.</p>' };
  }

  // ------------------------------------------------------------------ rendering
  const menuItems = [['new', 'Neuer Chat', 'plus'], ['list', 'Chats', 'note'], ['artifacts', 'Artefakte', 'page'], ['projects', 'Projekte', 'building'], ['memories', 'Memories', 'spark'], ['prompts', 'Prompts', 'pen']];
  A.drawBreeze = function () {
    const el = document.getElementById('breeze'); if (!el) return;
    const head = `<div class="bz-h"><button class="title" data-pop data-action="bz-menu" data-testid="bz-menu"><span class="spark">${A.ic('spark')}</span> Zephyr ${A.ic('chev')}</button><span class="spacer" style="flex:1"></span><button class="icon-btn" data-action="bz-new" title="Neuer Chat" data-testid="bz-new">${A.ic('panel')}</button><button class="icon-btn" data-action="toggle-breeze" title="Schließen" data-testid="bz-close">${A.ic('x')}</button></div>`;
    let body;
    const c = cur();
    if (view.name === 'list') body = `<h3 style="margin-top:14px">Letzte Chats</h3>${chats().map((x) => `<button class="it" style="display:block;width:100%;text-align:left;padding:8px;border:0;background:0;border-radius:6px;cursor:pointer" data-action="bz-open" data-id="${x.id}">${esc(x.title)}</button>`).join('') || '<div class="mini">Keine Chats</div>'}`;
    else if (view.name === 'prompts') body = `<h3 style="margin-top:14px">Prompts</h3>${PROMPTS.map((p) => `<button class="it" style="display:block;width:100%;text-align:left;padding:8px;border:1px solid var(--line);margin-bottom:6px;background:#fff;border-radius:8px;cursor:pointer" data-action="bz-prompt" data-p="${esc(p)}">${esc(p)}</button>`).join('')}`;
    else if (['artifacts', 'projects', 'memories'].includes(view.name)) { const lbl = { artifacts: 'Artefakte', projects: 'Projekte', memories: 'Memories' }[view.name]; body = `<h3 style="margin-top:14px">${lbl}</h3><div class="empty">${view.name === 'memories' ? 'Zephyr merkt sich hier Präferenzen, z. B. „Berichte immer in EUR".' : `Noch keine ${lbl}.`}</div>`; }
    else if (c && c.msgs.length) body = `<div class="bz-body" style="padding:0" id="bz-msgs" data-testid="bz-msgs">${c.msgs.map((m) => `<div class="msg ${m.r}" data-testid="msg-${m.r}">${m.r === 'u' ? esc(m.t) : m.t}${m.btns ? `<div class="btns">${m.btns.map(([l, a]) => `<button class="btn sm" data-action="${a}">${esc(l)}</button>`).join('')}</div>` : ''}</div>`).join('')}${c.typing ? '<div class="msg a">…</div>' : ''}</div>`;
    else body = `<div class="bz-hello"><span class="big-spark">${A.ic('spark', 'big-spark')}</span><h2>Was beschäftigt Sie, ${esc(S().user.first)}?</h2></div>
      <div class="bz-sug"><div class="hd">${A.ic('sun')} Vorgeschlagen</div>${['Meine Kontakte hinzufügen', 'Meine Leads organisieren', 'Mit Sprocket starten'].map((s) => `<button data-action="bz-prompt" data-p="${s}" data-testid="bz-sug">${A.ic('arrow')} ${s}</button>`).join('')}</div>
      <div class="bz-quick">${[['Zusammenfassen', 'note'], ['Erstellen', 'plus'], ['Anleitung', 'help'], ['Meetings', 'cal']].map(([l, i]) => `<button data-action="bz-prompt" data-p="${l}" data-testid="bz-quick-${l}">${A.ic(i)}${l}</button>`).join('')}</div>`;
    el.innerHTML = `${head}<div class="bz-body" style="flex:1;overflow:auto">${view.name === 'chat' && c && c.msgs.length ? '' : ''}${body}</div>
      <div class="bz-proj">${A.ic('building')} Projekt auswählen</div>
      <div class="bz-input"><textarea id="bz-text" placeholder="Den Zephyr-Assistenten fragen oder @-erwähnen" data-testid="bz-input"></textarea><div class="row"><button class="circle" data-action="bz-attach" aria-label="Hinzufügen">${A.ic('plus')}</button><span style="flex:1"></span><button class="icon-btn" aria-label="Spracheingabe" data-action="bz-mic">${A.ic('mic')}</button><button class="circle send" data-action="bz-send" aria-label="Senden" data-testid="bz-send">${A.ic('bars')}</button></div></div>
      <div class="bz-foot">KI-generierte Inhalte können ungenau sein.</div>`;
    const ta = document.getElementById('bz-text');
    if (ta) ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); A.actions['bz-send'](); } });
    const m = document.getElementById('bz-msgs'); if (m) m.scrollTop = m.scrollHeight;
  };

  function ask(text) {
    text = String(text || '').trim(); if (!text) return;
    view.name = 'chat';
    let c = cur(); if (!c) { c = { id: A.uid('ch'), title: text.slice(0, 40), msgs: [] }; chats().unshift(c); S().ui.chatId = c.id; }
    c.msgs.push({ r: 'u', t: text }); c.typing = true; A.save(); A.drawBreeze();
    setTimeout(() => {
      const r = respond(text); c.typing = false; c.msgs.push({ r: 'a', t: r.html, btns: r.btns }); A.save(); A.drawBreeze();
      if (r.refresh) { A.updateBell(); A.render(); }
    }, 350);
  }
  A.chatAsk = ask;

  A.actions['bz-send'] = () => { const ta = document.getElementById('bz-text'); if (ta && ta.value.trim()) ask(ta.value); };
  A.actions['bz-prompt'] = (el) => ask(el.dataset.p);
  A.actions['bz-new'] = () => { S().ui.chatId = null; view.name = 'chat'; A.save(); A.drawBreeze(); };
  A.actions['bz-open'] = (el) => { S().ui.chatId = el.dataset.id; view.name = 'chat'; A.drawBreeze(); };
  A.actions['bz-attach'] = () => A.toast('Anhänge sind in dieser Demo nicht verfügbar');
  A.actions['bz-mic'] = () => A.toast('Spracheingabe ist in dieser Demo nicht verfügbar');
  A.actions['bz-menu'] = (el) => A.pop(el, menuItems.map(([k, l, i]) => `<button class="it" data-action="bz-nav" data-v="${k}" data-testid="bz-nav-${k}">${A.ic(i)} ${l}</button>`).join(''));
  A.actions['bz-nav'] = (el) => { const v = el.dataset.v; if (v === 'new') { S().ui.chatId = null; view.name = 'chat'; } else view.name = v; A.save(); A.drawBreeze(); };
})();
