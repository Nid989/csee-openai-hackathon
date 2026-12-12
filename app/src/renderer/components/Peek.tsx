// T0020: while the cat hides behind the notch, half of it peeks out of the island's right edge
// (one ear, one eye, the tail). Pull it out, or click it, and Learning Mode starts.
// Asleep while learning is paused for a private app: then it cannot be pulled (T0014 stays intact).
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import type { PetKind } from '../../shared/protocol';
import { PET_BOX, Pet } from '../pets/Pet';
import { host } from '../lib/host';
import '../notch.css';

const PULL = 36; // px of drag that counts as pulling it out

export function Peek({ pet, edge, menuBar, asleep, onPull, onRect }: {
  pet: PetKind;
  /** x of the island's right edge, window px: the cat hides left of it. */
  edge: number; menuBar: number; asleep: boolean;
  onPull: () => void;
  /** Its visible box, so the click-through overlay lets the pointer in. */
  onRect: (r: number[]) => void;
}) {
  const h = Math.round(menuBar * 1.6);
  const w = h * PET_BOX[pet].ratio;
  const showW = Math.round(w * 0.62);
  const [drag, setDrag] = useState<{ dx: number; dy: number } | null>(null);
  const [pulled, setPulled] = useState(false);
  const grab = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => { onRect([edge, 0, showW + 6, h + 4]); }, [edge, showW, h]);

  const down = (e: ReactPointerEvent) => {
    if (asleep || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    grab.current = { x: e.clientX, y: e.clientY };
  };
  const move = (e: ReactPointerEvent) => {
    if (!grab.current) return;
    setDrag({ dx: Math.max(0, e.clientX - grab.current.x), dy: Math.max(0, e.clientY - grab.current.y) });
  };
  const up = () => {
    if (!grab.current) return;
    grab.current = null;
    const far = drag ? Math.hypot(drag.dx, drag.dy) : 0;
    setDrag(null);
    // A click counts too: nobody should have to discover the gesture first.
    if (far >= PULL || far < 4) { setPulled(true); onPull(); }
  };
  // Pulled: it springs out and fades while the full cat takes its seat.
  useEffect(() => { if (pulled) { const t = setTimeout(() => setPulled(false), 900); return () => clearTimeout(t); } }, [pulled]);

  const stretch = drag ? Math.min(1, Math.hypot(drag.dx, drag.dy) / PULL) : 0;
  return (
    <div className={`peek ${asleep ? 'peek-asleep' : ''} ${pulled ? 'peek-pulled' : ''} ${drag ? 'is-pulling' : ''}`}
      style={{ left: edge, width: showW + 6, height: h + 4 }}
      role={asleep ? 'img' : 'button'}
      aria-label={asleep ? 'Learning paused: a private app is in front' : 'Pull the cat out to start Learning Mode'}
      title={asleep ? 'Paused: a private app is in front' : 'Pull me out to start learning'}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onPointerEnter={() => host.setHit(true)} onPointerLeave={() => { if (!grab.current) host.setHit(false); }}>
      <div className="peek-cat" style={{
        left: -w + showW, width: w, height: h,
        transform: drag ? `translate(${drag.dx * 0.5}px, ${drag.dy * 0.5}px) rotate(${6 + stretch * 8}deg)` : undefined,
      }}>
        <Pet kind={pet} mood={asleep ? 'sulk' : stretch > 0.6 ? 'attentive' : 'idle'} height={h} />
      </div>
      {asleep && <span className="peek-z" aria-hidden="true">z<span>z</span></span>}
    </div>
  );
}
