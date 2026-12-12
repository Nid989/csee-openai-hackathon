// T0020: the notch is the app. Hovering it (off) or clicking the mascot (watching) grows the island into this panel.
// T0031: one simple home, no tabs: just the pet. Starting and stopping sits in the island's right ear
// (Assist me while off, X while watching), see Overlay.
import { useEffect } from 'react';
import type { Allowlist, Home, PetKind } from '../../shared/protocol';
import { SETTINGS, type ActionId, type Tab, type ToggleId, type SettingsState } from '../../shared/settings';
import { Pet } from '../pets/Pet';
import { useBoop } from '../pets/boop';
import { host } from '../lib/host';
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

/** Height of the panel below the menu bar, so the island can grow to fit it. */
export const NOTCH_PANEL_H = 108; // padding 14 + pets 46 + gap 8 + Quit 20 + padding 20

export function NotchPanel({ settings, status, top }: {
  settings: Settings; top: number;
  /** What Assist me is doing right now: Watching, Paused, Off. */
  status: string;
  home?: Home;
  /** Previews only; the panel always opens the same way. */
  tab?: Tab;
}) {
  useEffect(() => { settings.refresh(); }, []);
  return (
    <div className="panel notch-panel" style={{ top }} onPointerEnter={() => host.setHit(true)}>
      <SettingRows settings={settings} status={status} />
      <button type="button" className="setting-quiet notch-quit" onClick={() => settings.action('quit')}>Quit</button>
    </div>
  );
}

function SettingRows({ settings }: { settings: Settings; status?: string }) {
  const { state } = settings;
  return (
    <>
      {SETTINGS.map((s) => s.kind === 'choice' ? (
        <div key={s.id} className="setting-choice" role="radiogroup" aria-label={s.label}>
          {s.options.map((o) => (
            <PetTile key={o.id} kind={o.id as PetKind} label={o.label} on={state[s.id] === o.id} onPick={() => settings.choose(s.id, o.id)} />
          ))}
        </div>
      ) : null)}
    </>
  );
}

/** One pet in the picker: picks it, and boops it on every click (also when it is already picked). */
function PetTile({ kind, label, on, onPick }: { kind: PetKind; label: string; on: boolean; onPick: () => void }) {
  const [ref, boop] = useBoop();
  return (
    <button type="button" role="radio" aria-checked={on} className={`pet-tile ${on ? 'is-on' : ''}`} onClick={() => { boop(); onPick(); }}>
      <span className="pet-tile-art" ref={ref}><Pet kind={kind} mood={on ? 'attentive' : 'idle'} height={34} /></span>
      <span>{label}</span>
    </button>
  );
}
