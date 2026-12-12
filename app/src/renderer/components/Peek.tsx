// T0020: while the pet hides behind the notch, only its ear comes out of the island's side edge.
// Pull it out (the real pet takes over the drag) or click it, and Learning Mode starts.
// Asleep while learning is paused for a private app: then it cannot be pulled (T0014 stays intact).
import { useEffect, useRef, type PointerEvent as ReactPointerEvent } from 'react';
import type { PetKind } from '../../shared/protocol';
import { PET_BOX, Pet } from '../pets/Pet';
import { host } from '../lib/host';
import '../notch.css';

const OUT = 22;   // px beside the island where the peek can show

/** Per pet, its left ear (or top) as a point in its box (fractions): the pet hides behind the
 * island with that point on the island's side edge, half way down, and leans out by `rot` degrees,
 * so only the ear comes out of the black. `push` = px the point sits outside the edge. The right
 * side mirrors it. `scale` = height as a multiple of the menu bar. */
export const EAR: Record<PetKind, { x: number; y: number; rot: number; push: number; scale: number }> = {
  felix: { x: 0.27, y: 0.27, rot: 50, push: 1, scale: 1.8 },
  pip: { x: 0.25, y: 0.3, rot: 40, push: 2, scale: 1.4 },
  clippy: { x: 0.42, y: 0.5, rot: 40, push: 3, scale: 1.5 },
};

export function Peek({ pet, side, edge, menuBar, asleep, onPull, onGrab, onRect, onPulling }: {
  pet: PetKind;
  /** Which side of the notch it peeks from: the side its docked seat is on. */
  side: 'left' | 'right';
  /** x of the island's edge on that side, window px: the pet hides behind it. */
  edge: number; menuBar: number; asleep: boolean;
  /** A plain click: Learning Mode starts with the pet in its usual seat. */
  onPull: () => void;
  /** Dragged ≥4 px: the real pet takes over the drag from here (pointer in window px), so the cat
   * you grabbed is the one that comes out. The peek unmounts right after. */
  onGrab: (at: { x: number; y: number }) => void;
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
    const g = grab.current;
    if (!g || Math.hypot(e.clientX - g.x, e.clientY - g.y) < 4) return;
    grab.current = null;
    e.currentTarget.releasePointerCapture(e.pointerId);
    onGrab({ x: e.clientX, y: e.clientY });
    onPulling(false);
  };
  // A click counts too: nobody should have to discover the gesture first.
  const up = () => { if (grab.current) { grab.current = null; onPulling(false); onPull(); } };
  const cancel = () => { if (grab.current) { grab.current = null; onPulling(false); } };

  return (
    <div className={`peek peek-${side} ${asleep ? 'peek-asleep' : ''}`}
      style={{ left: boxX, width: boxW, height: menuBar }}
      role={asleep ? 'img' : 'button'}
      aria-label={asleep ? 'Learning paused: a private app is in front' : 'Pull the cat out to start Learning Mode'}
      title={asleep ? 'Paused: a private app is in front' : 'Pull me out to start learning'}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={cancel}
      onPointerEnter={() => host.setHit(true)} onPointerLeave={() => { if (!grab.current) host.setHit(false); }}>
      <div className="peek-cat" style={{
        left: ax - ex, top: menuBar / 2 - ey, width: w, height: h,
        transformOrigin: `${ex}px ${ey}px`, ['--rot' as string]: `${rot}deg`, ['--nudge' as string]: `${right ? 4 : -4}px`,
      }}>
        <Pet kind={pet} mood={asleep ? 'sulk' : 'idle'} height={h} />
      </div>
      {asleep && <span className="peek-z" aria-hidden="true">z<span>z</span></span>}
    </div>
  );
}
