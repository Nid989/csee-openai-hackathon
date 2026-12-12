// Typed access to the preload bridge. Falls back to no-ops so the renderer also runs in a plain browser.
import type { PetKind } from '../../shared/protocol';
type Off = () => void;
export interface PetHost {
  setHit(hit: boolean): void;
  /** Clickable areas as [x, y, w, h] in window pixels; main polls the cursor against them. */
  setRects(rects: number[][]): void;
  setRunActive(active: boolean): void;
  /** The overlay is not focusable; true while a text box in it needs the keyboard, false after. */
  setFocus(on: boolean): void;
  setPet(pet: string): void;
  watchChanged(watching: boolean): void;
  onPet(fn: (pet: string) => void): Off;
  onWatch(fn: (watching: boolean) => void): Off;
  onEscape(fn: () => void): Off;
  onRestart(fn: () => void): Off;
  onReview(fn: () => void): Off;
  onDetailed(fn: (on: boolean) => void): Off;
  /** Index into the last setRects list the cursor is over (-1: none), from main's cursor poll. */
  onHover(fn: (index: number) => void): Off;
  // T0020: the notch settings panel
  detailedChanged(on: boolean): void;
  quit(): void;
}

const noop = () => () => {};
export const host: PetHost = (window as unknown as { petHost?: PetHost }).petHost ?? {
  setHit() {}, setRects() {}, setRunActive() {}, setFocus() {}, setPet() {}, watchChanged() {},
  onPet: noop, onWatch: noop, onEscape: noop, onRestart: noop, onReview: noop, onDetailed: noop, onHover: noop,
  detailedChanged() {}, quit() {},
};

const params = new URLSearchParams(location.search);
export const launch = {
  mode: params.get('mode') === 'stage' ? 'stage' as const : 'overlay' as const,
  pet: (['pip', 'clippy'].includes(params.get('pet') ?? '') ? params.get('pet') : 'felix') as PetKind,
  menuBar: Number(params.get('menuBar')) || 34,
  /** Hardware notch width in px; Electron cannot read it, so --notch= overrides the 200px default. */
  notch: Number(params.get('notch')) || 200,
  useBrain: params.get('brain') !== 'off',
  preview: params.get('preview'),
  /** The design's full cards (chips, time saved, "What I did"); tray: Detailed cards. */
  detailed: params.get('cards') === 'detailed',
};
