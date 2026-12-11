// Liquid-glass round button used for every call to action on the island.
import type { ReactNode } from 'react';
import { host } from '../lib/host';

export type Icon = 'x' | 'check' | 'play';

const paths: Record<Icon, ReactNode> = {
  x: <path d="M5 5 15 15M15 5 5 15" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />,
  check: <path d="M4 10.5 8.5 15 16.5 5.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />,
  play: <path d="M7 4.5 15.5 10 7 15.5z" fill="currentColor" />,
};

export function GlassButton(props: { icon: Icon; label: string; onClick: () => void; size?: number; tone?: 'plain' | 'go' | 'stop' }) {
  const size = props.size ?? 36;
  return (
    <button
      type="button"
      className={`glass-btn tone-${props.tone ?? 'plain'}`}
      style={{ width: size, height: size }}
      aria-label={props.label}
      title={props.label}
      onClick={props.onClick}
      onPointerEnter={() => host.setHit(true)}
    >
      <svg width={size * 0.45} height={size * 0.45} viewBox="0 0 20 20" aria-hidden="true">{paths[props.icon]}</svg>
    </button>
  );
}
