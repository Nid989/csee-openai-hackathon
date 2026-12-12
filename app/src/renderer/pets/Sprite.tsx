import { useEffect, useState, type ReactNode } from 'react';
import type { Mood, PetKind } from '../../shared/protocol';
import './pets.css';

// Every pet is a sprite sheet in the same layout: 8 columns, one row per state, cells feet-down.
// Rows: 0 idle, 1 running-right, 2 running-left, 3 waving, 4 jumping, 5 failed, 6 waiting,
// 7 running, 8 review, 9-10 look around. `counts` = frames per row.
interface Sheet {
  /** Served from app/assets at the web root. Inline (not in the CSS) so Vite leaves the URL alone. */
  url: string;
  cellW: number;
  cellH: number;
  counts: number[];
  label: string;
  /** Draw the cell this much bigger, feet still on the box's bottom edge, when the art leaves a lot
   * of empty cell above it (Clippy's rest pose fills ~70% of the cell; Felix and Pip ~95%). */
  zoom?: number;
}

const STANDARD = [6, 8, 8, 4, 5, 8, 6, 6, 6, 8, 8];

export const SHEETS: Record<PetKind, Sheet> = {
  felix: { url: './felix/felix-spritesheet.webp', cellW: 192, cellH: 208, counts: STANDARD, label: 'Felix the cat' },
  pip: { url: './pip/pip-spritesheet.webp', cellW: 192, cellH: 208, counts: STANDARD, label: 'Pip' },
  clippy: { url: './clippy/clippy-spritesheet.webp', cellW: 100, cellH: 208, counts: [6, 8, 8, 4, 5, 8, 6, 6, 6, 4, 4], label: 'Clippy', zoom: 1.3 },
};

type Cell = readonly [row: number, col: number];
interface Anim { frames: Cell[]; fps: number; loop: boolean }

const range = (row: number, n: number): Cell[] => Array.from({ length: n }, (_, col) => [row, col] as Cell);
const REST: Cell = [0, 0];
const LOOK_UP: Cell = [9, 0];

function anims(c: number[]): Record<Mood, Anim> {
  return {
    // slow blinks, ping-pong so it never snaps back
    idle: { frames: [...range(0, c[0]), ...range(0, c[0] - 1).slice(1).reverse()], fps: 2.5, loop: true },
    // one small hop, then hold looking up at the screen
    attentive: { frames: [...range(4, c[4]), LOOK_UP], fps: 8, loop: false },
    working: { frames: range(7, c[7]), fps: 8, loop: true },
    asking: { frames: range(8, c[8]), fps: 6, loop: true },
    // wave twice, then rest
    done: { frames: [...range(3, c[3]), ...range(3, c[3]), REST], fps: 5, loop: false },
    // droop once and hold the last frame (goes quiet)
    sulk: { frames: range(5, c[5]), fps: 5, loop: false },
  };
}

/** Idle in the notch: asleep, and now and then a nudge (wakes, looks at the notch, points at it, dozes off). */
export type Pose = 'sleep' | 'nudge';
const ASLEEP: Cell = [0, 3];
// Looking to the viewer's right: the pet sleeps in the left ear, so that is where the notch is.
const LOOK: Record<PetKind, Cell[]> = { felix: [[9, 2], [9, 3], [9, 4]], pip: [[9, 2], [9, 3], [9, 4]], clippy: [[1, 0]] };
const POINT: Cell[] = [[3, 1], [3, 2], [3, 1], [3, 2], [3, 1], [3, 2]]; // the raised paw is on that side too
export const NUDGE_FPS = 5;

function poses(kind: PetKind): Record<Pose, Anim> {
  const look = LOOK[kind], far = look[look.length - 1];
  return {
    sleep: { frames: [ASLEEP], fps: 1, loop: true },
    nudge: { frames: [[0, 2], REST, REST, ...look, far, far, ...POINT, far, far, REST, [0, 4], ASLEEP], fps: NUDGE_FPS, loop: false },
  };
}
const POSES = Object.fromEntries(Object.keys(SHEETS).map((k) => [k, poses(k as PetKind)])) as Record<PetKind, Record<Pose, Anim>>;
/** How long a nudge plays before the pet is asleep again. */
export const nudgeMs = (kind: PetKind) => (POSES[kind].nudge.frames.length / NUDGE_FPS) * 1000;

const ANIMS = Object.fromEntries(Object.entries(SHEETS).map(([k, s]) => [k, anims(s.counts)])) as Record<PetKind, Record<Mood, Anim>>;

/** Current sprite cell for a mood (or a pose, which wins). Static (rest frame) under prefers-reduced-motion. */
function useCell(kind: PetKind, mood: Mood, pose?: Pose): Cell {
  const anim = pose ? POSES[kind][pose] : ANIMS[kind][mood];
  const [state, setState] = useState({ anim, i: 0 });

  useEffect(() => {
    const last = anim.frames.length - 1;
    if (anim.frames.length === 1 || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setState({ anim, i: anim.loop ? 0 : last });
      return;
    }
    let i = 0;
    setState({ anim, i });
    const id = setInterval(() => {
      i = anim.loop ? (i + 1) % anim.frames.length : Math.min(i + 1, last);
      setState({ anim, i });
      if (!anim.loop && i >= last) clearInterval(id);
    }, 1000 / anim.fps);
    return () => clearInterval(id);
  }, [anim]);

  return anim.frames[state.anim === anim ? state.i : 0];
}

/** A pet from its sprite sheet, standing on the bottom edge of a `width` x `height` box.
 * `children` are drawn over the sprite cell (the glasses and the book while it studies). */
export function Sprite({ kind, mood, pose, height = 64, width, children }: { kind: PetKind; mood: Mood; pose?: Pose; height?: number; width: number; children?: ReactNode }) {
  const sheet = SHEETS[kind];
  const [row, col] = useCell(kind, mood, pose);
  const h = height * (sheet.zoom ?? 1);
  const w = (h * sheet.cellW) / sheet.cellH;
  return (
    <div className="pets-sprite" role="img" aria-label={sheet.label} style={{ width, height }}>
      <div
        className="pets-sprite__frame"
        style={{
          backgroundImage: `url('${sheet.url}')`,
          width: w,
          height: h,
          backgroundSize: `${8 * w}px ${sheet.counts.length * h}px`,
          backgroundPosition: `${-col * w}px ${-row * h}px`,
        }}
      >{children}</div>
    </div>
  );
}
