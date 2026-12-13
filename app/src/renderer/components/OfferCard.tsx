// T0031: the offer, once the brain has spotted a workflow it can take over.
// Top left: the mascot with the apps the workflow touches around it. Under the notch: what it
// found and how long it takes by hand. Below: every step as a card with a screenshot from the
// recording, scrollable. Then X (back to the list of likely workflows), a field to adjust the steps in words
// (the brain answers with a new offer), or "Do for me".
import { useEffect, useRef, useState, type ReactNode, type WheelEvent } from 'react';
import type { Chip, PetKind } from '../../shared/protocol';
import type { View } from '../lib/state';
import { workflowEnds, type End } from '../lib/workflows';
import { useBoop } from '../pets/boop';
import { Marble } from '../pets/Marble';
import { GlassButton, TextButton } from './Glass';
import { host } from '../lib/host';

export const OFFER_W = 600;
const HERO_H = 116;   // mascot + app orbit, from the top edge
const CARD_H = 122;   // screenshot 88 + label
const FOOT_H = 40;

// T0030: the HR cards (ForecastCard.tsx) wear the same shell, so its measures and pieces are exported
export const STRIP_H = CARD_H + 22; // + scrollbar and gap
export const FOOT = FOOT_H + 16;
/** Where the strip starts, from the top edge: under the hero and the head. */
export const stripTop = (menuBar: number) => Math.max(HERO_H + 8, menuBar + 80);

/** Island height below the menu bar for the offer. */
export function offerH(menuBar: number, hasSteps: boolean): number {
  return stripTop(menuBar) + (hasSteps ? STRIP_H : 0) + FOOT - menuBar;
}

type Suggestion = NonNullable<View['suggestion']>;

export function OfferCard({ s, pet, menuBar, preparing, onAccept, onDiscard, onSteer, onLearn, onStop, sub, busyText }: {
  s: Suggestion; pet: PetKind; menuBar: number; preparing?: boolean;
  /** T0030: the HR offer says who is next instead of the count and estimate */ sub?: ReactNode; busyText?: string;
  onAccept: () => void; onDiscard: () => void; /** the steer field: how to change this offer, in the person's words */ onSteer?: (text: string) => void;
  /** no agent for this workflow: "Show me once" (the person does it by hand while the pet watches) */ onLearn?: () => void;
  /** an agent takeover that is starting: stop it before it acts */ onStop?: () => void;
}) {
  const [text, setText] = useState('');
  const [steering, setSteering] = useState(false); // sent; waiting for the adjusted offer
  useEffect(() => { setText(''); setSteering(false); }, [s.id]); // the adjusted offer arrived
  const field = useRef<HTMLInputElement>(null);
  // The overlay window takes no keyboard by default. Ask for it on a click into the field (a focus event does not
  // fire in a window that is not key), put the caret in once the window has it, and give it back when done.
  const takeKeys = () => { host.setFocus(true); [60, 200].forEach((ms) => setTimeout(() => field.current?.focus(), ms)); };
  useEffect(() => () => host.setFocus(false), []);
  const sendSteer = () => { const t = text.trim(); if (!t || !onSteer) return; setSteering(true); host.setFocus(false); onSteer(t); };
  const steps = s.steps ?? [];
  // T0034: the steps say where the work starts and ends (sheet, PDF or website); the name is only the fallback
  const ends = steps.length ? { from: steps[0].app, to: steps[steps.length - 1].app } : workflowEnds(s.workflowName ?? '');
  const headTop = menuBar + 4;
  const fills = /crm|erp|form/i.test(s.workflowName ?? ''); // fills records rather than sending messages
  const agent = s.id.startsWith('rc-'); // the recogniser's offer: a CUA agent runs it, from stored steps, with no preview
  const estimate = s.estimate ? <>about {s.estimate.byHandMin} min by hand, <b>{s.estimate.petMin} min for me</b></> : null;

  return (
    <div className="offer" style={{ animationDelay: '0.05s' }}>
      <OfferHero apps={appsOf(steps, s.workflowName)} pet={pet} spinning={preparing} />

      <div className="offer-head" style={{ top: headTop }}>
        {s.workflowName && (
          <span className="offer-flow">
            <AppGlyph app={ends.from} /><Arrow /><AppGlyph app={ends.to} />
            <b>{s.workflowName}</b>
          </span>
        )}
        <span className="offer-title">{s.message}</span>
        <span className="offer-sub">
          {s.learnOnly ? 'Show me once: do it by hand while I watch, and I’ll learn the steps.' : sub ?? (s.eligible > 1 ? <>{s.eligible} left{estimate && <> · {estimate}</>}</> : estimate)}
        </span>
      </div>

      {steps.length > 0 && (
        <OfferStrip steps={steps} frames={s.frames} top={stripTop(menuBar)} title={s.learnOnly ? 'The steps, as stored' : 'Steps I’ll take'}
          note={`${steps.length} steps${s.learnOnly || agent ? '' : ' · from your recording'}`} />
      )}

      <div className="offer-foot">
        {preparing ? (
          <>
            <span className="offer-busy" role="status"><Marble size={22} theme={pet} spinning />{busyText ?? (agent ? 'Starting… Stop cancels before anything is done' : fills ? `Writing ${s.eligible} entries… nothing is saved yet` : `Drafting ${s.eligible} messages… nothing is sent yet`)}</span>
            {onStop && <GlassButton icon="x" label="Stop" tone="stop" onClick={onStop} />}
          </>
        ) : steering ? (
          <span className="offer-busy" role="status"><Marble size={22} theme={pet} spinning />Adjusting the steps… nothing runs yet</span>
        ) : (
          <>
            <GlassButton icon="x" label="Not this one: show the others" onClick={onDiscard} />
            {onSteer && s.canSteer && (
              <form className="ask-reply offer-steer" onSubmit={(e) => { e.preventDefault(); sendSteer(); }}>
                <input ref={field} value={text} placeholder="Change something… e.g. “only the first two”" spellCheck={false}
                  onChange={(e) => setText(e.target.value)} onPointerDown={takeKeys} onBlur={() => host.setFocus(false)}
                  onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); setText(''); field.current?.blur(); } }} />
              </form>
            )}
            {s.learnOnly && onLearn
              ? <TextButton primary label="Show me once" onClick={onLearn} />
              : <TextButton primary label={text.trim() ? 'Adjust' : 'Do for me'} onClick={text.trim() ? sendSteer : onAccept} />}
          </>
        )}
      </div>
    </div>
  );
}

/** The marble with the apps the work touches around it, top left of the island. */
export function OfferHero({ apps, pet, spinning }: { apps: End[]; pet: PetKind; spinning?: boolean }) {
  const [petRef, boop] = useBoop();
  return (
    <div className="offer-hero" style={{ height: HERO_H }} aria-hidden="true">
      <svg className="offer-orbit" width="120" height="104" viewBox="0 0 120 104"><ellipse cx="60" cy="54" rx="50" ry="40" /></svg>
      {/* T0036: the pet itself waits outside the card; its marble sits in the middle of the apps */}
      <div className="offer-pet" onClick={boop}><span className="offer-pet-in"><span className="boop" ref={petRef}><Marble size={30} theme={pet} spinning={!!spinning} /></span></span></div>
      {apps.map((a, i) => (
        <span key={a} className={`app-tile app-${a}`} style={{ ...ORBIT[i % ORBIT.length], animationDelay: `${i * 0.35}s` }}><AppGlyph app={a} /></span>
      ))}
    </div>
  );
}

/** T0030: a forecast step also says what it is waiting for (`badge`, on the screenshot) and what exactly it does (`hint`). */
export type StepCard = { label: string; app: End; badge?: ReactNode; hint?: string };

/** The steps as numbered cards with a screenshot each, scrollable sideways. */
export function OfferStrip({ steps, frames, top, title, note, from = 0, now }: {
  steps: StepCard[]; frames?: string[]; top?: number; title: string; note?: string;
  /** T0030: the forecast counts on after the steps already done, and marks the one being done */ from?: number; now?: number;
}) {
  const strip = useRef<HTMLDivElement>(null);
  // A mouse wheel scrolls the strip sideways too (trackpads already do).
  const onWheel = (e: WheelEvent) => {
    if (strip.current && Math.abs(e.deltaY) > Math.abs(e.deltaX)) strip.current.scrollLeft += e.deltaY;
  };
  return (
    <div className="offer-strip" style={{ top }}>
      <div className="offer-strip-head">
        <span>{title}</span>
        <span className="count">{note}</span>
      </div>
      <div className="offer-cards" ref={strip} onWheel={onWheel} role="list">
        {steps.map((c, i) => (
          <div key={`${from + i}-${c.label}`} className={`offer-step ${i === now ? 'is-now' : ''}`} role="listitem" title={c.hint}>
            <div className="offer-shot">
              <Shot src={frames?.[i]} app={c.app} i={from + i} />
              <span className="offer-n">{from + i + 1}</span>
              {c.badge}
            </div>
            <span className="offer-step-label"><AppGlyph app={c.app} />{c.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Spots around the mascot for up to four app tiles (cluster box 120 × 116). */
const ORBIT = [
  { left: 4, top: 22 }, { left: 92, top: 14 }, { left: 10, top: 80 }, { left: 90, top: 76 },
];

function appsOf(steps: Chip[], workflowName?: string): End[] {
  const out: End[] = [];
  const add = (e: End) => { if (!out.includes(e)) out.push(e); };
  if (workflowName && !steps.length) { const w = workflowEnds(workflowName); add(w.from); add(w.to); }
  steps.forEach((c) => add(c.app));
  return out.slice(0, 4);
}

/** T0035: a frame, or the stand-in when there is none or it does not load (a step pack missing on this Mac). */
export function Shot({ src, app, i }: { src?: string; app: End; i: number }) {
  const [broken, setBroken] = useState<string | null>(null);
  return src && broken !== src ? <img src={src} alt="" onError={() => setBroken(src)} /> : <MockShot app={app} i={i} />;
}

/** A stand-in screenshot when the recording sent no frame: a sheet, a web form or a PDF page. */
export function MockShot({ app, i }: { app: End; i: number }) {
  const row = 1 + (i % 4);
  let body: ReactNode;
  if (app === 'sheet') {
    body = (
      <>
        <rect x="0" y="0" width="160" height="14" fill="#1f7a45" />
        {[0, 1, 2, 3, 4, 5].map((r) => [0, 1, 2, 3].map((c) => (
          <rect key={`${r}-${c}`} x={6 + c * 38} y={20 + r * 12} width="35" height="9" rx="1.5"
            fill={r === 0 ? '#3a3a3c' : r === row && c === i % 4 ? '#2f6bff' : '#2c2c2e'} />
        )))}
      </>
    );
  } else if (app === 'pdf') {
    body = (
      <>
        <rect x="40" y="6" width="80" height="88" rx="3" fill="#e9e9ee" />
        {[0, 1, 2, 3, 4, 5, 6].map((r) => <rect key={r} x="48" y={16 + r * 10} width={r === row ? 50 : 64} height="4" rx="2" fill={r === row ? '#ff6b61' : '#b8b8c0'} />)}
      </>
    );
  } else {
    body = (
      <>
        <rect x="0" y="0" width="160" height="14" fill="#3a3a3c" />
        <rect x="30" y="3.5" width="100" height="7" rx="3.5" fill="#1c1c1e" />
        {[0, 1, 2].map((r) => (
          <g key={r}>
            <rect x="14" y={22 + r * 18} width="34" height="5" rx="2" fill="#636366" />
            <rect x="54" y={20 + r * 18} width="90" height="10" rx="3" fill={r === i % 3 ? '#2f6bff' : '#2c2c2e'} stroke={r === i % 3 ? '#8fb4ff' : 'none'} strokeWidth="0.8" />
          </g>
        ))}
        <rect x="106" y="78" width="38" height="12" rx="6" fill={i % 2 ? '#30d158' : '#48484a'} />
      </>
    );
  }
  return (
    <svg viewBox="0 0 160 100" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <rect width="160" height="100" fill="#1c1c1e" />
      {body}
    </svg>
  );
}

function Arrow() {
  return <svg className="chip-arrow" width="12" height="10" viewBox="0 0 12 10" aria-hidden="true"><path d="M1 5h9M6.5 1.5 10 5 6.5 8.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

/** Neutral app marks (no brand logos): a grid for the sheet, a globe for the browser, a page for a PDF. */
export function AppGlyph({ app }: { app: End }) {
  if (app === 'pdf') return <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5h5.5L11 4v8.5H3z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" /><path d="M8.5 1.5V4H11M5 7.5h4M5 10h4" fill="none" stroke="currentColor" strokeWidth="1.1" /></svg>;
  return app === 'sheet'
    ? <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><rect x="1.5" y="1.5" width="11" height="11" rx="2" fill="none" stroke="currentColor" strokeWidth="1.4" /><path d="M1.5 5.5h11M1.5 9h11M5.5 5.5v7" stroke="currentColor" strokeWidth="1.2" /></svg>
    : <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.4" /><path d="M1.5 7h11M7 1.5c-2.4 3-2.4 8 0 11M7 1.5c2.4 3 2.4 8 0 11" fill="none" stroke="currentColor" strokeWidth="1.1" /></svg>;
}

