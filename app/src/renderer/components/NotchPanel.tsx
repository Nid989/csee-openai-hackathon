// T0020: the notch is the app. Hovering it grows the island into this panel, built from the same
// SETTINGS list as the tray menu, so every setting lives in both places.
import type { PetKind } from '../../shared/protocol';
import { SETTINGS, type ActionId, type Setting, type SettingsState, type ToggleId } from '../../shared/settings';
import { Pet } from '../pets/Pet';
import { host } from '../lib/host';
import { TextButton } from './Glass';
import '../notch.css';

export interface Settings {
  state: SettingsState;
  toggle: (id: ToggleId, next: boolean) => void;
  choose: (id: 'pet', value: PetKind) => void;
  action: (id: ActionId) => void;
}

type ActionSetting = Extract<Setting, { kind: 'action' }>;

/** Height of the panel below the menu bar, so the island can grow to fit it. */
export const NOTCH_PANEL_H = 206;

export function NotchPanel({ settings, status, top }: {
  settings: Settings; top: number;
  /** What Learning Mode is doing right now: Learning, Paused, Off. */
  status: string;
}) {
  const { state } = settings;
  const actions = SETTINGS.filter((s): s is ActionSetting => s.kind === 'action' && (!s.needsWatching || state.watching));
  return (
    <div className="panel notch-panel" style={{ top }} onPointerEnter={() => host.setHit(true)}>
      {SETTINGS.map((s) => s.kind === 'toggle' ? (
        <label key={s.id} className={`setting-row ${s.id === 'watching' ? 'setting-main' : ''}`}>
          <span className="setting-text">
            <span className="setting-label">
              {s.label}
              {s.id === 'watching' && <span className={`setting-status status-${status.toLowerCase()}`}>{status}</span>}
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

      <div className="setting-actions">
        {actions.filter((a) => !a.quiet).map((a) => (
          <TextButton key={a.id} label={a.label} onClick={() => settings.action(a.id)} />
        ))}
        {actions.filter((a) => a.quiet).map((a) => (
          <button key={a.id} type="button" className="setting-quiet" onClick={() => settings.action(a.id)}>{a.label}</button>
        ))}
      </div>
    </div>
  );
}
