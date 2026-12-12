import { useEffect, useState } from 'react';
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

export type PetAction = 'walk-left' | 'walk-right' | 'look';

function actionAnims(c: number[]): Record<PetAction, Anim> {
  return {
    'walk-right': { frames: range(1, c[1]), fps: 8, loop: true },
    'walk-left': { frames: range(2, c[2]), fps: 8, loop: true },
    look: { frames: range(9, c[9]), fps: 4, loop: true },
  };
}

const ANIMS = Object.fromEntries(Object.entries(SHEETS).map(([k, s]) => [k, anims(s.counts)])) as Record<PetKind, Record<Mood, Anim>>;
const ACTION_ANIMS = Object.fromEntries(Object.entries(SHEETS).map(([k, s]) => [k, actionAnims(s.counts)])) as Record<PetKind, Record<PetAction, Anim>>;

/** Current sprite cell for a mood (or an explicit walk/look action). Static under prefers-reduced-motion. */
function useCell(kind: PetKind, mood: Mood, action?: PetAction): Cell {
  const anim = action ? ACTION_ANIMS[kind][action] : ANIMS[kind][mood];
  const [state, setState] = useState({ anim, i: 0 });

  useEffect(() => {
    const last = anim.frames.length - 1;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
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

/** A pet from its sprite sheet, standing on the bottom edge of a `width` x `height` box. */
export function Sprite({ kind, mood, action, height = 64, width }: { kind: PetKind; mood: Mood; action?: PetAction; height?: number; width: number }) {
  const sheet = SHEETS[kind];
  const [row, col] = useCell(kind, mood, action);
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
      />
    </div>
  );
}
