import { useEffect, useState } from 'react';
import type { Mood } from '../../shared/protocol';
import './pets.css';

// Sprite sheet: 8 columns x 11 rows of 192x208 cells.
const COLS = 8;
const ROWS = 11;
const CELL_W = 192;
const CELL_H = 208;
// Served from app/assets at the web root. Inline (not in the CSS) so Vite leaves the URL alone.
const SHEET = "url('./felix/felix-spritesheet.webp')";

type Cell = readonly [row: number, col: number];
interface Anim { frames: Cell[]; fps: number; loop: boolean }

const range = (row: number, n: number): Cell[] => Array.from({ length: n }, (_, col) => [row, col] as Cell);
const REST: Cell = [0, 0];
const LOOK_UP: Cell = [9, 0];

const ANIMS: Record<Mood, Anim> = {
  // slow blinks, ping-pong so it never snaps back
  idle: { frames: [...range(0, 6), ...range(0, 5).slice(1).reverse()], fps: 2.5, loop: true },
  // one small hop, then hold looking up at the screen
  attentive: { frames: [...range(4, 5), LOOK_UP], fps: 8, loop: false },
  working: { frames: range(7, 6), fps: 8, loop: true },
  asking: { frames: range(8, 6), fps: 6, loop: true },
  // wave twice, then rest
  done: { frames: [...range(3, 4), ...range(3, 4), REST], fps: 5, loop: false },
  // droop once and hold the last frame (goes quiet)
  sulk: { frames: range(5, 8), fps: 5, loop: false },
};

/** Current sprite cell for a mood. Static (rest frame) under prefers-reduced-motion. */
function useCell(mood: Mood): Cell {
  const anim = ANIMS[mood];
  const [state, setState] = useState({ mood, i: 0 });

  useEffect(() => {
    const last = anim.frames.length - 1;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setState({ mood, i: anim.loop ? 0 : last });
      return;
    }
    let i = 0;
    setState({ mood, i });
    const id = setInterval(() => {
      i = anim.loop ? (i + 1) % anim.frames.length : Math.min(i + 1, last);
      setState({ mood, i });
      if (!anim.loop && i >= last) clearInterval(id);
    }, 1000 / anim.fps);
    return () => clearInterval(id);
  }, [mood, anim]);

  return anim.frames[state.mood === mood ? state.i : 0];
}

/** Felix the tabby, from the sprite sheet. Box is height*1.4 wide, the cat stands on its bottom edge. */
export function Felix({ mood, height = 64, holdsMarble = true }: { mood: Mood; height?: number; holdsMarble?: boolean }) {
  const [row, col] = useCell(mood);
  const w = (height * CELL_W) / CELL_H;
  return (
    <div className="pets-felix" role="img" aria-label="Felix the cat" style={{ width: height * 1.4, height }}>
      <div
        className={`pets-felix__sprite ${holdsMarble ? '' : 'pets-felix__sprite--no-marble'}`}
        style={{
          backgroundImage: SHEET,
          width: w,
          height,
          backgroundSize: `${COLS * w}px ${ROWS * height}px`,
          backgroundPosition: `${-col * w}px ${-row * height}px`,
        }}
      />
    </div>
  );
}
