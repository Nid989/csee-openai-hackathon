import { useCallback, useRef } from 'react';

// A click on the pet "boops" it: a springy move, a soft shockwave ring and one heart that floats
// away. Every click plays again from the start (no waiting for the last one), the moves take turns,
// and quick clicks build a combo: every 5th in a row is a twirl with a small burst of hearts.
const MOVES: Keyframe[][] = [
  // hop
  [{ transform: 'none' }, { transform: 'translateY(-22%) scale(0.94, 1.08)', offset: 0.35 }, { transform: 'translateY(0) scale(1.12, 0.88)', offset: 0.7 }, { transform: 'none' }],
  // squish
  [{ transform: 'none' }, { transform: 'scale(1.2, 0.8)', offset: 0.3 }, { transform: 'scale(0.9, 1.12)', offset: 0.6 }, { transform: 'none' }],
  // wiggle
  [{ transform: 'none' }, { transform: 'rotate(-12deg)', offset: 0.2 }, { transform: 'rotate(10deg)', offset: 0.45 }, { transform: 'rotate(-6deg)', offset: 0.7 }, { transform: 'none' }],
];
const TWIRL: Keyframe[] = [
  { transform: 'none' },
  { transform: 'translateY(-26%) rotate(180deg) scale(1.1)', offset: 0.45 },
  { transform: 'translateY(0) rotate(360deg) scale(1.12, 0.88)', offset: 0.8 },
  { transform: 'rotate(360deg)' },
];
const SPRING = 'cubic-bezier(0.34, 1.4, 0.64, 1)';
const COLORS = ['#ff5fa2', '#ffd166', '#8fd3ff', '#ff9ecb'];
const COMBO_MS = 700; // clicks closer than this count as one combo

const reduced = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** One effect element on the page itself (not in the pet): it keeps playing when the click hides the
 * pet or opens the home, and no island edge clips it. Removed when its animation ends. */
function fx(cls: string, x: number, y: number, frames: Keyframe[], ms: number, text?: string, style?: Record<string, string>) {
  const el = document.createElement('span');
  el.className = cls;
  el.setAttribute('aria-hidden', 'true');
  if (text) el.textContent = text;
  Object.assign(el.style, { left: `${x}px`, top: `${y}px` }, style);
  document.body.appendChild(el);
  const a = el.animate(frames, { duration: ms, easing: 'cubic-bezier(0.2, 0.7, 0.3, 1)', fill: 'forwards' });
  a.onfinish = a.oncancel = () => el.remove();
}

/** Attach `ref` to a wrapper around the pet (feet at its bottom) and call `boop()` on every click. */
export function useBoop<T extends HTMLElement = HTMLSpanElement>() {
  const ref = useRef<T>(null);
  const n = useRef(0);
  const combo = useRef({ count: 0, at: 0 });
  const boop = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const i = n.current++;
    const now = performance.now();
    const c = combo.current;
    c.count = now - c.at < COMBO_MS ? c.count + 1 : 1;
    c.at = now;
    const twirl = c.count % 5 === 0;
    const box = el.getBoundingClientRect();
    const size = Math.min(box.height, 90);
    // The effects start at the middle of the pet. At the top of the screen (docked by the notch, in
    // the ear) there is no room to rise: the burst fans down and the heart drifts out sideways.
    const cx = box.left + box.width / 2, cy = box.top + box.height * 0.5;
    const rise = Math.max(0, Math.min(44, box.top + box.height * 0.15 - 2));
    const low = rise < 20;
    const side = Math.random() < 0.5 ? -1 : 1;

    if (reduced()) { // no motion: one heart fades in and out beside the pet
      fx('boop-fx boop-heart', cx + side * box.width * 0.42, cy - box.height * 0.2, [{ opacity: 0 }, { opacity: 1, offset: 0.2 }, { opacity: 0 }], 900, '♥');
      return;
    }

    el.getAnimations().forEach((a) => a.cancel());
    el.animate(twirl ? TWIRL : MOVES[i % MOVES.length], { duration: twirl ? 720 : 520, easing: SPRING });

    // Shockwave: a soft ring that pops out from the pet.
    const ring = size * (twirl ? 1.5 : 1.15);
    fx('boop-fx boop-ring', cx, cy, [
      { opacity: 0.9, transform: 'translate(-50%, -50%) scale(0.35)' },
      { opacity: 0, transform: 'translate(-50%, -50%) scale(1)' },
    ], twirl ? 620 : 480, undefined, { width: `${ring}px`, height: `${ring}px` });

    // Burst: hearts and sparkles fly out in a fan and sink back a little, like confetti.
    const bits = twirl ? 4 : 0; // an ordinary click: just the ring and one heart; the combo twirl earns a small burst
    const reach = size * (twirl ? 0.95 : 0.7);
    const spread = low ? Math.PI * 0.9 : Math.PI * 1.5;
    const base = low ? Math.PI / 2 : -Math.PI / 2;
    for (let k = 0; k < bits; k++) {
      const ang = base - spread / 2 + (spread * (k + 0.5)) / bits + (Math.random() - 0.5) * 0.4;
      const d = reach * (0.75 + Math.random() * 0.45);
      const dx = Math.cos(ang) * d, dy = Math.sin(ang) * d;
      const heart = k % 2 === 0;
      fx('boop-fx boop-bit', cx, cy, [
        { opacity: 0, transform: 'translate(-50%, -50%) scale(0.3) rotate(0deg)' },
        { opacity: 1, transform: `translate(calc(-50% + ${dx * 0.7}px), calc(-50% + ${dy * 0.7}px)) scale(1.15) rotate(${side * 40}deg)`, offset: 0.3 },
        { opacity: 1, transform: `translate(calc(-50% + ${dx * 0.92}px), calc(-50% + ${dy * 0.92 + size * 0.06}px)) scale(1) rotate(${side * 70}deg)`, offset: 0.7 },
        { opacity: 0, transform: `translate(calc(-50% + ${dx}px), calc(-50% + ${dy + size * 0.18}px)) scale(0.6) rotate(${side * 90}deg)` },
      ], 700 + Math.random() * 200, heart ? '♥' : '✦', {
        fontSize: `${Math.round(Math.max(9, size * (heart ? 0.18 : 0.14)))}px`, color: COLORS[(k + i) % COLORS.length],
      });
    }

    // The heart that floats away: up where there is room, out sideways under the menu bar.
    const hx = low ? cx + side * box.width * 0.42 : cx + (Math.random() - 0.5) * box.width * 0.4;
    const hy = box.top + box.height * (low ? 0.3 : 0.15);
    const drift = side * (low ? 22 + Math.random() * 12 : Math.random() * 12);
    fx('boop-fx boop-heart', hx, hy, [
      { opacity: 0, transform: 'translate(-50%, 0) scale(0.4)' },
      { opacity: 1, transform: `translate(calc(-50% + ${drift * 0.3}px), ${-rise * 0.35}px) scale(1.15)`, offset: 0.25 },
      { opacity: 0, transform: `translate(calc(-50% + ${drift}px), ${-rise}px) scale(0.9)` },
    ], 900, twirl ? '💖' : '♥', { fontSize: `${Math.round(Math.min(22, Math.max(12, size * 0.26)))}px` });
  }, []);
  return [ref, boop] as const;
}
