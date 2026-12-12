// T0020: while the cat hides behind the notch, half of it peeks out of the island's right edge
// (one ear, one eye, the tail). Pull it out, or click it, and Learning Mode starts.
// Asleep while learning is paused for a private app: then it cannot be pulled (T0014 stays intact).
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import type { PetKind } from '../../shared/protocol';
import { PET_BOX, Pet } from '../pets/Pet';
import { host } from '../lib/host';
import '../notch.css';

const PULL = 36; // px of drag that counts as pulling it out

/** Per pet, as fractions of its box: `hide` = width kept behind the island, `show` = width of the
 * slice that peeks out, `top` = how much of its height rises above the menu-bar line. Only a hint
 * shows: Felix one ear, Pip the top of its head, Clippy the top of its loop. Hover lifts it a bit. */
const PEEK: Record<PetKind, { hide: number; show: number; top: number; scale: number }> = {
  felix: { hide: 0.58, show: 0.24, top: 0.26, scale: 1.6 },
  pip: { hide: 0.5, show: 0.32, top: 0.4, scale: 1.3 },
  clippy: { hide: 0.22, show: 0.56, top: 0.6, scale: 1.4 },
};

export function Peek({ pet, side, edge, menuBar, asleep, onPull, onRect, onPulling }: {
  pet: PetKind;
  /** Which side of the notch it peeks from: the side its docked seat is on. */
  side: 'left' | 'right';
  /** x of the island's edge on that side, window px: the pet hides behind it. */
  edge: number; menuBar: number; asleep: boolean;
  /** Pulled out: `at` is where it was let go (window px), none for a plain click. */
  onPull: (at?: { x: number; y: number }) => void;
  /** Its visible box, so the click-through overlay lets the pointer in. */
  onRect: (r: number[]) => void;
  /** While it is held, the overlay must catch the whole screen, or the drag dies outside the peek. */
  onPulling: (held: boolean) => void;
}) {
  // Stays inside the menu bar: the head rises from behind the island, cut at its bottom edge.
  const fit = PEEK[pet];
  const h = Math.round(menuBar * fit.scale);
  const w = h * PET_BOX[pet].ratio;
  const showW = Math.round(w * fit.show);
  const hideW = w * fit.hide; // this much stays behind the island
  const [drag, setDrag] = useState<{ dx: number; dy: number } | null>(null);
  const [pulled, setPulled] = useState(false);
  const grab = useRef<{ x: number; y: number } | null>(null);

  // Gone while held (e.g. learning switched on from the tray): never leave the screen blocked.
  useEffect(() => () => onPulling(false), []);
  const boxW = showW + 4;
  const boxX = side === 'right' ? edge : edge - boxW;
  // The hit area reaches 8 px further out than the small slice, so it is easy to grab.
  useEffect(() => { onRect([side === 'right' ? boxX : boxX - 8, 0, boxW + 8, menuBar]); }, [side, boxX, boxW, menuBar]);

  const down = (e: ReactPointerEvent) => {
    if (asleep || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    grab.current = { x: e.clientX, y: e.clientY };
    onPulling(true);
  };
  const move = (e: ReactPointerEvent) => {
    if (!grab.current) return;
    // Any direction: the whole pet follows the pointer out from behind the island.
    setDrag({ dx: e.clientX - grab.current.x, dy: e.clientY - grab.current.y });
  };
  const up = (e: ReactPointerEvent) => {
    if (!grab.current) return;
    grab.current = null;
    onPulling(false);
    const far = drag ? Math.hypot(drag.dx, drag.dy) : 0;
    setDrag(null);
    // A click counts too: nobody should have to discover the gesture first.
    if (far < 4) { setPulled(true); onPull(); }
    else if (far >= PULL) { setPulled(true); onPull({ x: e.clientX, y: e.clientY }); }
  };
  // Pulled: it springs out and fades while the full cat takes its seat.
  useEffect(() => { if (pulled) { const t = setTimeout(() => setPulled(false), 900); return () => clearTimeout(t); } }, [pulled]);

  const stretch = drag ? Math.min(1, Math.hypot(drag.dx, drag.dy) / PULL) : 0;
  return (
    <div className={`peek peek-${side} ${asleep ? 'peek-asleep' : ''} ${pulled ? 'peek-pulled' : ''} ${drag ? 'is-pulling' : ''}`}
      style={{ left: boxX, width: boxW, height: menuBar }}
      role={asleep ? 'img' : 'button'}
      aria-label={asleep ? 'Learning paused: a private app is in front' : 'Pull the cat out to start Learning Mode'}
      title={asleep ? 'Paused: a private app is in front' : 'Pull me out to start learning'}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onPointerEnter={() => host.setHit(true)} onPointerLeave={() => { if (!grab.current) host.setHit(false); }}>
      <div className="peek-cat" style={{
        top: Math.round(menuBar - h * fit.top),
        // Left side: the mirror slice, so the face (not the tail) peeks out.
        left: side === 'right' ? -hideW : boxW - (w - hideW), width: w, height: h,
        transform: drag ? `translate(${drag.dx}px, ${drag.dy}px) rotate(${(drag.dx >= 0 ? 1 : -1) * stretch * 6}deg)` : undefined,
      }}>
        <Pet kind={pet} mood={asleep ? 'sulk' : stretch > 0.6 ? 'attentive' : 'idle'} height={h} />
      </div>
      {asleep && <span className="peek-z" aria-hidden="true">z<span>z</span></span>}
    </div>
  );
}
