// T0020: while the pet hides behind the notch, only its ear comes out of the island's side edge.
// Pull it out, or click it, and Learning Mode starts.
// Asleep while learning is paused for a private app: then it cannot be pulled (T0014 stays intact).
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import type { PetKind } from '../../shared/protocol';
import { PET_BOX, Pet } from '../pets/Pet';
import { host } from '../lib/host';
import '../notch.css';

const PULL = 36; // px of drag that counts as pulling it out
const OUT = 22;   // px beside the island where the peek can show

/** Per pet, its left ear (or top) as a point in its box (fractions): the pet hides behind the
 * island with that point on the island's side edge, half way down, and leans out by `rot` degrees,
 * so only the ear comes out of the black. `push` = px the point sits outside the edge. The right
 * side mirrors it. `scale` = height as a multiple of the menu bar. */
const EAR: Record<PetKind, { x: number; y: number; rot: number; push: number; scale: number }> = {
  felix: { x: 0.27, y: 0.27, rot: 50, push: 1, scale: 1.8 },
  pip: { x: 0.25, y: 0.3, rot: 40, push: 2, scale: 1.4 },
  clippy: { x: 0.42, y: 0.5, rot: 40, push: 3, scale: 1.5 },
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
  const ear = EAR[pet];
  const h = Math.round(menuBar * ear.scale);
  const w = h * PET_BOX[pet].ratio;
  const right = side === 'right';
  const ex = w * (right ? 1 - ear.x : ear.x), ey = h * ear.y;  // the ear point in the pet's box
  const rot = right ? ear.rot : -ear.rot;
  const [drag, setDrag] = useState<{ dx: number; dy: number } | null>(null);
  const [pulled, setPulled] = useState(false);
  const grab = useRef<{ x: number; y: number } | null>(null);

  // Gone while held (e.g. learning switched on from the tray): never leave the screen blocked.
  useEffect(() => () => onPulling(false), []);
  // The box spans the strip beside the island plus the island itself (which covers that part),
  // clipped at the menu-bar line. `ax` = where the island's edge is inside the box.
  const boxW = OUT + w;
  const boxX = right ? edge - w : edge - OUT;
  const ax = right ? w + ear.push : OUT - ear.push;
  // Hit area: only the strip beside the island, a bit wider than the ear so it is easy to grab.
  useEffect(() => { onRect([right ? edge : edge - OUT - 6, 0, OUT + 6, menuBar]); }, [right, edge, menuBar]);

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
        left: ax - ex, top: menuBar / 2 - ey, width: w, height: h,
        transformOrigin: `${ex}px ${ey}px`, ['--rot' as string]: `${rot}deg`, ['--nudge' as string]: `${right ? 4 : -4}px`,
        // Pulling: it follows the pointer and straightens up on the way out.
        transform: drag ? `translate(${drag.dx}px, ${drag.dy}px) rotate(${rot * (1 - stretch)}deg)` : undefined,
      }}>
        <Pet kind={pet} mood={asleep ? 'sulk' : stretch > 0.6 ? 'attentive' : 'idle'} height={h} />
      </div>
      {asleep && <span className="peek-z" aria-hidden="true">z<span>z</span></span>}
    </div>
  );
}
