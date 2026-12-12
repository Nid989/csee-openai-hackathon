// The island's buttons: flat, quiet capsules. A labelled pair for every decision
// (secondary on the left, the one bright primary on the right) and small round icon buttons for the ears.
import type { ReactNode } from 'react';
import { host } from '../lib/host';

export type Icon = 'x' | 'check' | 'play' | 'gear';

const paths: Record<Icon, ReactNode> = {
  x: <path d="M5.5 5.5 14.5 14.5M14.5 5.5 5.5 14.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />,
  check: <path d="M4.5 10.5 8.5 14.5 15.5 6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />,
  play: <path d="M7 4.5 15.5 10 7 15.5z" fill="currentColor" />,
  // a cog: a ring with eight teeth (dashes of a thick ring)
  gear: <g fill="none" stroke="currentColor"><circle cx="10" cy="10" r="5" strokeWidth="2" /><circle cx="10" cy="10" r="7.4" strokeWidth="2.8" strokeDasharray="2.6 3.3" /></g>,
};

/** Round icon button (ears: stop, resume, end). */
export function GlassButton(props: { icon: Icon; label: string; onClick: () => void; size?: number; tone?: 'plain' | 'go' | 'stop'; pressed?: boolean }) {
  const size = props.size ?? 32;
  return (
    <button
      type="button"
      className={`icon-btn tone-${props.tone ?? 'plain'}`}
      style={{ width: size, height: size }}
      aria-label={props.label}
      aria-pressed={props.pressed}
      title={props.label}
      onClick={props.onClick}
      onPointerEnter={() => host.setHit(true)}
    >
      <svg width={size * 0.5} height={size * 0.5} viewBox="0 0 20 20" aria-hidden="true">{paths[props.icon]}</svg>
    </button>
  );
}

/** Labelled capsule: `primary` is the one bright action on a card. */
export function TextButton(props: { label: string; onClick: () => void; primary?: boolean; icon?: Icon }) {
  return (
    <button type="button" className={`text-btn ${props.primary ? 'text-btn-primary' : ''}`} onClick={props.onClick}
      onPointerEnter={() => host.setHit(true)}>
      {props.icon && <svg width="14" height="14" viewBox="0 0 20 20" aria-hidden="true">{paths[props.icon]}</svg>}
      <span>{props.label}</span>
    </button>
  );
}
