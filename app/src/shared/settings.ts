// T0020: every setting the pet has, declared once. The tray menu (main) and the notch panel
// (renderer) are both built from SETTINGS, so a new setting added here shows up in both.
// Add one entry here, then handle its id in main's applySetting and App's onSetting.
import type { PetKind } from './protocol';

export interface SettingsState { watching: boolean; pet: PetKind; detailed: boolean }
export type ToggleId = 'watching' | 'detailed';
export type ActionId = 'review' | 'restart' | 'quit';

/** T0021: the notch panel's tabs. Start and Settings render entries from SETTINGS; Apps and Routines are their own. */
export type Tab = 'start' | 'apps' | 'routines' | 'settings';
export const TABS: { id: Tab; label: string }[] = [
  { id: 'start', label: 'Start' }, { id: 'apps', label: 'Apps' }, { id: 'routines', label: 'Routines' }, { id: 'settings', label: 'Settings' },
];

/** `tab`: where the entry sits in the notch panel (the tray menu shows every entry). */
export type Setting = { tab: 'start' | 'settings' } & (
  | { kind: 'toggle'; id: ToggleId; label: string; hint?: string; accelerator?: string }
  | { kind: 'choice'; id: 'pet'; label: string; options: { id: PetKind; label: string }[] }
  | { kind: 'action'; id: ActionId; label: string; needsWatching?: boolean; quiet?: boolean });

export const SETTINGS: Setting[] = [
  { tab: 'start', kind: 'toggle', id: 'watching', label: 'Learning Mode', hint: 'Watches allowed apps to learn your routines', accelerator: 'Cmd+Shift+.' },
  { tab: 'settings', kind: 'choice', id: 'pet', label: 'Pet', options: [{ id: 'felix', label: 'Felix' }, { id: 'pip', label: 'Pip' }, { id: 'clippy', label: 'Clippy' }] },
  { tab: 'settings', kind: 'toggle', id: 'detailed', label: 'Detailed cards', hint: 'Step chips, time saved, what I did' },
  { tab: 'settings', kind: 'action', id: 'review', label: 'Review routines', needsWatching: true },
  { tab: 'settings', kind: 'action', id: 'restart', label: 'Restart demo' },
  { tab: 'settings', kind: 'action', id: 'quit', label: 'Quit Pet', quiet: true },
];

/** Plain menu items (Electron's MenuItemConstructorOptions shape), so this stays testable without Electron. */
export interface TrayItem {
  label?: string; type?: 'normal' | 'checkbox' | 'radio' | 'separator';
  checked?: boolean; enabled?: boolean; accelerator?: string; click?: () => void;
}

/** The tray menu for `state`. Choices sit between separators, like the menu always had. */
export function trayItems(state: SettingsState, on: {
  toggle: (id: ToggleId, next: boolean) => void; choose: (id: 'pet', value: PetKind) => void; action: (id: ActionId) => void;
}): TrayItem[] {
  const items: TrayItem[] = [];
  for (const s of SETTINGS) {
    if (s.kind === 'toggle') {
      items.push({ label: s.label, type: 'checkbox', checked: state[s.id], accelerator: s.accelerator, click: () => on.toggle(s.id, !state[s.id]) });
    } else if (s.kind === 'choice') {
      items.push({ type: 'separator' });
      for (const o of s.options) items.push({ label: o.label, type: 'radio', checked: state[s.id] === o.id, click: () => on.choose(s.id, o.id) });
      items.push({ type: 'separator' });
    } else {
      items.push({ label: s.label, enabled: s.needsWatching ? state.watching : true, click: () => on.action(s.id) });
    }
  }
  return items;
}
