import { useCallback, useRef } from 'react';

// A click on the pet "boops" it: a quick springy reaction plus a little heart that floats up.
// Every click plays again from the start (no waiting for the last one), and the reactions take
// turns, so clicking again and again stays fun instead of repeating one move.
const BOOPS: Keyframe[][] = [
  // hop
  [{ transform: 'none' }, { transform: 'translateY(-22%) scale(0.96, 1.06)', offset: 0.35 }, { transform: 'translateY(0) scale(1.1, 0.9)', offset: 0.7 }, { transform: 'none' }],
  // squish
  [{ transform: 'none' }, { transform: 'scale(1.18, 0.82)', offset: 0.3 }, { transform: 'scale(0.92, 1.1)', offset: 0.6 }, { transform: 'none' }],
  // wiggle
  [{ transform: 'none' }, { transform: 'rotate(-12deg)', offset: 0.2 }, { transform: 'rotate(10deg)', offset: 0.45 }, { transform: 'rotate(-6deg)', offset: 0.7 }, { transform: 'none' }],
];
const HEARTS = ['♥', '♥', '✦'];

const reduced = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/** Attach `ref` to a wrapper around the pet (feet at its bottom) and call `boop()` on every click. */
export function useBoop<T extends HTMLElement = HTMLSpanElement>() {
  const ref = useRef<T>(null);
  const n = useRef(0);
  const boop = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const i = n.current++;
    const still = reduced();
    if (!still) {
      el.getAnimations().forEach((a) => a.cancel());
      el.animate(BOOPS[i % BOOPS.length], { duration: 520, easing: 'cubic-bezier(0.34, 1.4, 0.64, 1)' });
    }
    // The heart lives on the page itself, not in the pet: it keeps floating when the click hides the
    // pet or opens the home, and no island edge clips it.
    const heart = document.createElement('span');
    heart.className = 'boop-heart';
    heart.textContent = HEARTS[i % HEARTS.length];
    heart.setAttribute('aria-hidden', 'true');
    const box = el.getBoundingClientRect();
    // At the top of the screen (docked by the notch, in the ear) there is no room to rise: it starts
    // beside the head and drifts out sideways instead, so it never hides on the pet or leaves the screen.
    const side = Math.random() < 0.5 ? -1 : 1;
    const rise = Math.max(0, Math.min(40, box.top + box.height * 0.15 - 2));
    const low = rise < 20;
    const fx = low ? (side < 0 ? 0.08 : 0.92) : 0.3 + Math.random() * 0.4;
    heart.style.left = `${box.left + box.width * fx}px`;
    heart.style.top = `${box.top + box.height * (low ? 0.3 : 0.15)}px`;
    heart.style.fontSize = `${Math.round(Math.min(20, Math.max(12, box.height * 0.24)))}px`;
    document.body.appendChild(heart);
    const drift = side * (low ? 22 + Math.random() * 12 : Math.random() * 12);
    const fly = heart.animate(
      still
        ? [{ opacity: 0 }, { opacity: 1, offset: 0.2 }, { opacity: 0 }]
        : [
            { opacity: 0, transform: 'translate(-50%, 0) scale(0.4)' },
            { opacity: 1, transform: `translate(calc(-50% + ${drift * 0.3}px), ${-rise * 0.35}px) scale(1.15)`, offset: 0.25 },
            { opacity: 0, transform: `translate(calc(-50% + ${drift}px), ${-rise}px) scale(0.9)` },
          ],
      { duration: 900, easing: 'cubic-bezier(0.2, 0.7, 0.3, 1)' },
    );
    fly.onfinish = fly.oncancel = () => heart.remove();
  }, []);
  return [ref, boop] as const;
}
