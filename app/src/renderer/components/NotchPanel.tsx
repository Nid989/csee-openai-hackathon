// T0020: the notch is the app. Hovering it grows the island into this panel.
// T0021: four tabs. Start (KPIs, Learning Mode, debug recording), Apps (the allowlist),
// Routines (saved skills), Settings (the rest of SETTINGS, the same list the tray menu shows).
import { useEffect, useState, type KeyboardEvent } from 'react';
import type { Allowlist, Home, PetKind, SavedRoutine } from '../../shared/protocol';
import { SETTINGS, TABS, type ActionId, type Setting, type SettingsState, type Tab, type ToggleId } from '../../shared/settings';
import { ago, kpis } from '../../shared/kpis';
import { Pet } from '../pets/Pet';
import { host } from '../lib/host';
import { TextButton } from './Glass';
import { groupRoutines } from '../lib/workflows'; // T0027
import '../notch.css';

export interface Settings {
  state: SettingsState;
  toggle: (id: ToggleId, next: boolean) => void;
  choose: (id: 'pet', value: PetKind) => void;
  action: (id: ActionId) => void;
  // T0021: the notch home
  refresh: () => void;
  setAllowlist: (next: Allowlist) => void;
  record: (on: boolean) => void;
}

type ActionSetting = Extract<Setting, { kind: 'action' }>;

/** Height of the panel below the menu bar, so the island can grow to fit it. Same for every tab, so the island does not jump. */
export const NOTCH_PANEL_H = 320; // padding 14 + tabs 32 + gap 16 + body 236 (.notch-body) + padding 18 (+4 slack)

export function NotchPanel({ settings, status, top, home, tab: initialTab }: {
  settings: Settings; top: number;
  /** What Learning Mode is doing right now: Learning, Paused, Off. */
  status: string;
  home?: Home;
  /** Previews: open on this tab. The panel unmounts when it closes, so it reopens on Start. */
  tab?: Tab;
}) {
  const [tab, setTab] = useState<Tab>(initialTab ?? 'start');
  useEffect(() => { settings.refresh(); }, []); // fresh numbers each time the panel opens
  return (
    <div className="panel notch-panel" style={{ top }} onPointerEnter={() => host.setHit(true)}>
      <div className="notch-tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} className={`notch-tab ${tab === t.id ? 'is-on' : ''}`}
            onClick={() => setTab(t.id)}>
            {t.label}
            {t.id === 'routines' && !!home?.routines.length && <span className="tab-count">{home.routines.length}</span>}
          </button>
        ))}
      </div>
      <div className="notch-body" role="tabpanel">
        {tab === 'start' && <StartTab settings={settings} status={status} home={home} />}
        {tab === 'apps' && <AppsTab home={home} onChange={settings.setAllowlist} />}
        {tab === 'routines' && <RoutinesTab routines={home?.routines} />}
        {tab === 'settings' && <SettingsTab settings={settings} />}
      </div>
    </div>
  );
}

// ---- Start ----

function StartTab({ settings, status, home }: { settings: Settings; status: string; home?: Home }) {
  const tiles = kpis(home?.stats, home?.routines);
  return (
    <>
      {tiles.length ? (
        <div className="kpi-grid">
          {tiles.map((k) => (
            <div key={k.icon} className="kpi">
              <span className="kpi-value"><span className="kpi-icon" aria-hidden="true">{k.icon}</span>{k.value}</span>
              <span className="kpi-label">{k.label}</span>
            </div>
          ))}
        </div>
      ) : (
        <div className="kpi-empty">Nothing saved yet. Let me take a routine off your hands ☕</div>
      )}
      <SettingRows settings={settings} tab="start" status={status} />
      <RecordButton recording={home?.recording} onToggle={settings.record} />
    </>
  );
}

function RecordButton({ recording, onToggle }: { recording?: Home['recording']; onToggle: (on: boolean) => void }) {
  const on = !!recording?.on;
  const [, tick] = useState(0);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [on]);
  const secs = on && recording?.since ? Math.max(0, Math.floor((Date.now() - recording.since) / 1000)) : 0;
  const clock = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`;
  return (
    <div className="rec-row">
      <span className="rec-tag">Debug</span>
      <button type="button" className={`rec-btn ${on ? 'is-on' : ''}`} onClick={() => onToggle(!on)}>
        <span className="rec-dot" aria-hidden="true" />
        {on ? 'Stop recording' : 'Start recording'}
      </button>
      <span className="rec-info">
        {on ? `${clock} · ${recording?.count ?? 0} events` : recording?.path ? `Saved ${recording.path.split('/').pop()}` : 'Saves a replayable session'}
      </span>
    </div>
  );
}

// ---- Apps ----

const NOTES = 'notes:';

/** "example.com" → "https://example.com"; local hosts get http. */
export function toOrigin(input: string): string {
  const raw = input.trim().replace(/\/+$/, '');
  if (!raw) return '';
  if (/^https?:\/\//i.test(raw)) return raw;
  return /^(localhost|127\.|\[::1\])/i.test(raw) ? `http://${raw}` : `https://${raw}`;
}

function AppsTab({ home, onChange }: { home?: Home; onChange: (next: Allowlist) => void }) {
  if (!home) return <div className="kpi-empty">Waiting for the brain…</div>;
  const a = home.allowlist;
  const set = (patch: Partial<Allowlist>) => onChange({ ...a, ...patch });
  const setApp = (id: keyof Allowlist['apps'], on: boolean) => set({ apps: { ...a.apps, [id]: on } });
  const sheets = a.workbooks.filter((w) => !w.startsWith(NOTES));
  const folders = a.workbooks.filter((w) => w.startsWith(NOTES));
  return (
    <>
      <AppSection label="Chrome" hint="Websites I may watch" on={a.apps.chrome} onToggle={(on) => setApp('chrome', on)}
        items={a.origins} show={(o) => o.replace(/^https?:\/\//, '')} placeholder="example.com"
        onAdd={(v) => set({ origins: [...a.origins, toOrigin(v)] })} onRemove={(o) => set({ origins: a.origins.filter((x) => x !== o) })} />
      <AppSection label="Excel" hint="Workbooks" on={a.apps.excel} onToggle={(on) => setApp('excel', on)}
        items={sheets} show={(w) => w} placeholder="leads.xlsx"
        onAdd={(v) => set({ workbooks: [...a.workbooks, v.trim()] })} onRemove={(w) => set({ workbooks: a.workbooks.filter((x) => x !== w) })} />
      <AppSection label="Notes" hint="Folders" on={a.apps.notes} onToggle={(on) => setApp('notes', on)}
        items={folders} show={(w) => w.slice(NOTES.length)} placeholder="Folder name"
        onAdd={(v) => set({ workbooks: [...a.workbooks, NOTES + v.trim()] })} onRemove={(w) => set({ workbooks: a.workbooks.filter((x) => x !== w) })} />
    </>
  );
}

function AppSection(p: {
  label: string; hint: string; on: boolean; onToggle: (on: boolean) => void;
  items: string[]; show: (item: string) => string; placeholder: string;
  onAdd: (value: string) => void; onRemove: (item: string) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState('');
  const close = () => { setAdding(false); setText(''); host.setFocus(false); };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    e.stopPropagation(); // Esc closes the input, not the pet's Esc handler
    if (e.key === 'Enter' && text.trim()) { p.onAdd(text); close(); }
    if (e.key === 'Escape') close();
  };
  return (
    <div className={`app-section ${p.on ? '' : 'is-off'}`}>
      <label className="setting-row app-row">
        <span className="setting-text">
          <span className="setting-label">{p.label}</span>
          <span className="setting-hint">{p.hint}</span>
        </span>
        <input type="checkbox" checked={p.on} onChange={(e) => p.onToggle(e.target.checked)} />
        <span className="switch" aria-hidden="true" />
      </label>
      <div className="pills">
        {p.items.map((item) => (
          <span key={item} className="pill">
            {p.show(item)}
            <button type="button" className="pill-x" aria-label={`Remove ${p.show(item)}`} onClick={() => p.onRemove(item)}>×</button>
          </span>
        ))}
        {adding ? (
          <input className="pill-input" autoFocus value={text} placeholder={p.placeholder} size={Math.max(10, text.length + 1)}
            onChange={(e) => setText(e.target.value)} onKeyDown={onKey}
            onFocus={() => host.setFocus(true)} onBlur={close} />
        ) : (
          <button type="button" className="pill pill-add" onClick={() => setAdding(true)}>+ Add</button>
        )}
      </div>
    </div>
  );
}

// ---- Routines ----

const APP_NAMES: Record<string, string> = { browser: 'Chrome', spreadsheet: 'Sheet', mail: 'Mail', chat: 'Chat', docs: 'Docs' };

function RoutinesTab({ routines }: { routines?: SavedRoutine[] }) {
  if (!routines?.length) return <div className="kpi-empty">No routines yet. Do one twice and I'll offer to learn it.</div>;
  // T0027: routines of one workflow sit under its name; routines without a workflowKey stay a plain list.
  return (
    <div className="routine-list">
      {groupRoutines(routines).map((g) => g.key === null
        ? g.routines.map((r) => <RoutineRow key={r.id} r={r} />)
        : (
          <section key={g.key} className="routine-group" aria-label={g.name ?? 'Workflow'}>
            <span className="routine-group-name">{g.name ?? 'Workflow'}</span>
            {g.routines.map((r) => <RoutineRow key={r.id} r={r} />)}
          </section>
        ))}
    </div>
  );
}

function RoutineRow({ r }: { r: SavedRoutine }) {
  return (
    <div className="routine-row">
      <div className="routine-head">
        <span className="routine-name">{r.name}</span>
        <span className="routine-apps">{r.apps.map((a) => <span key={a} className="routine-app">{APP_NAMES[a] ?? a}</span>)}</span>
      </div>
      <span className="setting-hint">{r.whenToUse}</span>
      <span className="routine-meta">v{r.version} · {r.steps} steps · saved {ago(r.savedAt)}</span>
    </div>
  );
}

// ---- Settings (and the Learning Mode row on Start), from the SETTINGS registry ----

function SettingsTab({ settings }: { settings: Settings }) {
  const { state } = settings;
  const actions = SETTINGS.filter((s): s is ActionSetting => s.tab === 'settings' && s.kind === 'action' && (!s.needsWatching || state.watching));
  return (
    <>
      <SettingRows settings={settings} tab="settings" />
      <div className="setting-actions">
        {actions.filter((a) => !a.quiet).map((a) => (
          <TextButton key={a.id} label={a.label} onClick={() => settings.action(a.id)} />
        ))}
        {actions.filter((a) => a.quiet).map((a) => (
          <button key={a.id} type="button" className="setting-quiet" onClick={() => settings.action(a.id)}>{a.label}</button>
        ))}
      </div>
    </>
  );
}

function SettingRows({ settings, tab, status }: { settings: Settings; tab: 'start' | 'settings'; status?: string }) {
  const { state } = settings;
  return (
    <>
      {SETTINGS.filter((s) => s.tab === tab).map((s) => s.kind === 'toggle' ? (
        <label key={s.id} className={`setting-row ${s.id === 'watching' ? 'setting-main' : ''}`}>
          <span className="setting-text">
            <span className="setting-label">
              {s.label}
              {s.id === 'watching' && status && <span className={`setting-status status-${status.toLowerCase()}`}>{status}</span>}
            </span>
            {s.hint && <span className="setting-hint">{s.hint}</span>}
          </span>
          {s.accelerator && <kbd className="setting-kbd">{s.accelerator.replace('Cmd', '⌘').replace('Shift', '⇧').replaceAll('+', '')}</kbd>}
          <input type="checkbox" checked={state[s.id]} onChange={(e) => settings.toggle(s.id, e.target.checked)} />
          <span className="switch" aria-hidden="true" />
        </label>
      ) : s.kind === 'choice' ? (
        <div key={s.id} className="setting-choice" role="radiogroup" aria-label={s.label}>
          {s.options.map((o) => (
            <button key={o.id} type="button" role="radio" aria-checked={state[s.id] === o.id}
              className={`pet-tile ${state[s.id] === o.id ? 'is-on' : ''}`} onClick={() => settings.choose(s.id, o.id)}>
              <span className="pet-tile-art"><Pet kind={o.id} mood={state[s.id] === o.id ? 'attentive' : 'idle'} height={34} /></span>
              <span>{o.label}</span>
            </button>
          ))}
        </div>
      ) : null)}
    </>
  );
}
