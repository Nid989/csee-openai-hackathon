// Everything the pet draws: the island growing out of the notch, the cat beside it,
// the screen-edge glow while it acts, and the marble that works as its cursor.
import { useEffect, useState } from 'react';
import type { PetKind, PetMsg } from '../../shared/protocol';
import { Pet } from '../pets/Pet';
import { Marble } from '../pets/Marble';
import { GlassButton } from './Glass';
import { host } from '../lib/host';
import { moodOf, type View } from '../lib/state';

interface Props { view: View; pet: PetKind; width: number; height: number; menuBar: number; send: (m: PetMsg) => void; onWatch: (on: boolean) => void }

const NOTCH = 200;   // close to the hardware notch, so the idle island disappears into it
const EARS = 330;    // room for the status on the right
const PANEL = 400;

export function Overlay({ view, pet, width, height, menuBar, send, onWatch }: Props) {
  const { phase } = view;
  const acting = phase === 'working' || phase === 'ask';
  const panel = phase === 'offer' || phase === 'ask';
  const islandW = panel ? PANEL : phase === 'off' ? NOTCH : EARS;
  const islandH = panel ? menuBar + (phase === 'offer' ? 100 : 60) : menuBar;
  const left = (width - islandW) / 2;
  const petH = Math.round(menuBar * 2.1);

  useEffect(() => { host.setRunActive(acting); }, [acting]);
  // Only the island is clickable; the cat and the marble never block the desktop.
  useEffect(() => { host.setRects([[left, 0, islandW, islandH]]); }, [left, islandW, islandH]);

  const suggestion = view.suggestion;
  const run = view.run;
  const question = view.question;

  return (
    <div className="overlay" style={{ width, height }}>
      {acting && <div className="edge-glow" aria-hidden="true" />}

      <div
        className={`island ${acting ? 'island-live' : ''}`}
        style={{ left, width: islandW, height: islandH, borderRadius: panel ? '0 0 30px 30px' : `0 0 ${menuBar * 0.42}px ${menuBar * 0.42}px` }}
        onPointerEnter={() => host.setHit(true)}
        onPointerLeave={() => host.setHit(false)}
      >
        <div className="ear ear-right" style={{ height: menuBar }}>
          {(phase === 'watching' || phase === 'muted' || phase === 'off') && (
            <>
              <span className={`dot ${phase === 'watching' ? 'dot-rec' : ''}`} aria-hidden="true" />
              <GlassButton
                size={Math.min(26, menuBar - 6)}
                icon={phase === 'off' ? 'play' : 'x'}
                tone={phase === 'off' ? 'go' : 'plain'}
                label={phase === 'off' ? 'Start watching' : 'Stop watching'}
                onClick={() => onWatch(phase === 'off')}
              />
            </>
          )}
          {phase === 'working' && run && (
            <>
              <span className="count">{run.done}/{run.total}</span>
              <GlassButton size={Math.min(26, menuBar - 6)} icon="x" tone="stop" label="Stop" onClick={() => send({ type: 'run:cancel', runId: run.id })} />
            </>
          )}
          {phase === 'done' && view.result && (
            <span className="done-mark" aria-label={`${view.result.verified} done`}>
              <svg width="12" height="12" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5 8.5 15 16.5 5.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /></svg>
              {view.result.verified}
            </span>
          )}
        </div>

        {phase === 'offer' && suggestion && (
          <div className="panel" style={{ top: menuBar }}>
            <div className="chips">
              {suggestion.steps.map((s, i) => (
                <span key={s} className="chip-row">{i > 0 && <span className="arrow" aria-hidden="true">›</span>}<span className="chip">{s}</span></span>
              ))}
            </div>
            <div className="panel-foot">
              <span className="ask">Finish the other {suggestion.remaining}?</span>
              <div className="actions">
                <GlassButton icon="x" label="Not now" onClick={() => send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'not_now' })} />
                <GlassButton icon="check" tone="go" label="Take over" onClick={() => send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'take_over' })} />
              </div>
            </div>
          </div>
        )}

        {phase === 'ask' && question && run && (
          <div className="panel" style={{ top: menuBar }}>
            <div className="panel-foot">
              <span className="ask">Send to the other {question.remaining}?</span>
              <div className="actions">
                <GlassButton icon="x" label="Don't send" onClick={() => send({ type: 'run:answer', runId: run.id, questionId: question.id, approve: false })} />
                <GlassButton icon="check" tone="go" label="Send to all" onClick={() => send({ type: 'run:answer', runId: run.id, questionId: question.id, approve: true })} />
              </div>
            </div>
          </div>
        )}

        {phase === 'working' && run && <div className="progress" style={{ width: `${(run.done / run.total) * 100}%` }} />}
      </div>

      <div className={`pet-seat ${phase === 'off' ? 'pet-off' : ''}`} style={{ right: width - left - petH * (pet === 'felix' ? 0.5 : 0.3), top: 2, height: petH }}>
        <Pet kind={pet} mood={moodOf(phase)} height={petH} holdsMarble={!acting} />
      </div>

      {acting && <MarbleCursor pet={pet} start={{ x: left - petH * 0.4, y: petH * 0.8 }} target={run?.target && { x: run.target.fx * width, y: run.target.fy * height }} paused={phase === 'ask'} />}
    </div>
  );
}

function MarbleCursor(props: { pet: PetKind; start: { x: number; y: number }; target?: { x: number; y: number }; paused: boolean }) {
  const [pos, setPos] = useState(props.start);
  useEffect(() => {
    if (!props.target) return;
    const id = requestAnimationFrame(() => setPos(props.target!));
    return () => cancelAnimationFrame(id);
  }, [props.target?.x, props.target?.y]);
  return (
    <div className={`marble-cursor ${props.paused ? 'is-paused' : ''}`} style={{ transform: `translate(${pos.x - 17}px, ${pos.y - 17}px)` }} aria-hidden="true">
      <Marble size={34} theme={props.pet} spinning={!props.paused} />
    </div>
  );
}
