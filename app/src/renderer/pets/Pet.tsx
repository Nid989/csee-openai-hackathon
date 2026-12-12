import type { Mood, PetKind } from '../../shared/protocol';
import { Sprite } from './Sprite';
import './pets.css';

/** How each pet sits beside the notch: height as a multiple of the menu bar, box width as a multiple
 * of its height, and how far it may tuck under the island's ears (fraction of its height). */
export const PET_BOX: Record<PetKind, { scale: number; ratio: number; overlap: number }> = {
  felix: { scale: 2.1, ratio: 1.4, overlap: 0.5 },
  pip: { scale: 1.8, ratio: 1.0, overlap: 0.3 },
  clippy: { scale: 2.2, ratio: 0.6, overlap: 0.15 },
};

export const PET_KINDS: { kind: PetKind; name: string }[] = [
  { kind: 'felix', name: 'Felix' },
  { kind: 'pip', name: 'Pip' },
  { kind: 'clippy', name: 'Clippy' },
];

/**
 * The notch pet from its sprite sheet. Transparent, no text, feet on the bottom edge.
 * `holdsMarble=false` once the marble has left to become the cursor (only Felix holds one).
 */
export function Pet({ kind, mood, height = 64, holdsMarble = true }: { kind: PetKind; mood: Mood; height?: number; holdsMarble?: boolean }) {
  return <Sprite kind={kind} mood={mood} height={height} width={height * PET_BOX[kind].ratio} holdsMarble={holdsMarble} />;
}

/** Launch argument / tray value -> a known pet (anything else: Felix). */
export function petKind(v: unknown): PetKind {
  return v === 'pip' || v === 'clippy' ? v : 'felix';
}
