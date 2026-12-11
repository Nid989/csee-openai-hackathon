// Everything the pet draws: the island growing out of the notch, the cat beside it,
// the screen-edge glow while it acts, and the marble that works as its cursor.
// Text stays to one short line per card; every action is a liquid-glass ✕ / ✓.
import { useEffect, useState, type ReactNode } from 'react';
import type { PetKind, PetMsg } from '../../shared/protocol';
import { Pet } from '../pets/Pet';
import { Marble } from '../pets/Marble';
import { GlassButton } from './Glass';
import { host, launch } from '../lib/host';
import { moodOf, type View } from '../lib/state';

interface Props {
  view: View; pet: PetKind; width: number; height: number; menuBar: number;
  send: (m: PetMsg) => void; onWatch: (on: boolean) => void; onAnswered: (what: 'question' | 'rule' | 'save') => void;
}

const NOTCH = launch.notch; // the idle island hides inside the hardware notch
const EAR = 72;              // visible black beside the notch, for the one control
const PANEL = 400;

export function Overlay({ view, pet, width, height, menuBar, send, onWatch, onAnswered }: Props) {
  const { phase, run, question, rule, result, suggestion, preflight } = view;
  const [laterId, setLaterId] = useState<string | null>(null); // a parked question the user put aside
  const [remember, setRemember] = useState(true);
  const acting = phase === 'working' || phase === 'paused';

  // Which card the island shows, most urgent first. A parked question rides on top of the running work.
  const card =
    phase === 'offer' && suggestion ? 'offer'
    : phase === 'preflight' && preflight ? 'preflight'
    : question && laterId !== question.id ? 'question'
    : rule ? 'rule'
    : phase === 'done' && result?.canSave ? 'save'
    : null;
  const cardH = card === 'question' ? 52 + (question!.options.length + 1) * 40
    : card === 'preflight' || card === 'rule' ? 76 : card ? 60 : 0;

  const ears = phase === 'off' || acting || phase === 'done';
  const islandW = card ? PANEL : ears ? NOTCH + EAR * 2 : NOTCH;
  const islandH = menuBar + cardH;
  const left = (width - islandW) / 2;
  const petH = Math.round(menuBar * (pet === 'felix' ? 2.1 : 1.7));
  const overlap = card ? 0.12 : pet === 'felix' ? 0.5 : 0.3;
  const petRight = width - left - petH * overlap;
  const petW = petH * (pet === 'felix' ? 1.4 : 2.2);
  const parked = question && laterId === question.id;

  useEffect(() => { host.setRunActive(acting || phase === 'offer' || phase === 'preflight'); }, [acting, phase]);
  // Clickable: the island and the cat. The marble never blocks the desktop.
  useEffect(() => {
    host.setRects([[left, 0, islandW, islandH], [width - petRight - petW, 2, petW, petH]]);
  }, [left, islandW, islandH, petRight, petW, petH, width]);

  const onPetClick = () => {
    if (parked) return setLaterId(null);
    if (phase === 'watching' || phase === 'muted' || phase === 'off') onWatch(phase === 'off');
  };

  const small = Math.min(28, menuBar - 6);

  return (
    <div className="overlay" style={{ width, height }}>
      {acting && <div className="edge-glow" aria-hidden="true" />}

      <div className="island-wrap" style={{ left, width: islandW, height: islandH }}
        onPointerEnter={() => host.setHit(true)} onPointerLeave={() => host.setHit(false)}>
        <div className="island" style={{ borderRadius: card ? '0 0 30px 30px' : '0 0 10px 10px' }}>
          <div className="ear ear-right" style={{ height: menuBar }}>
            {phase === 'off' && <GlassButton size={small} icon="play" tone="go" label="Start watching" onClick={() => onWatch(true)} />}
            {phase === 'working' && run && (
              <>
                <span className="count">{run.done}/{run.total}</span>
                <GlassButton size={small} icon="x" tone="stop" label="Stop" onClick={() => send({ type: 'run:cancel', runId: run.id })} />
              </>
            )}
            {phase === 'paused' && run && (
              <>
                <GlassButton size={small} icon="play" tone="go" label="Resume" onClick={() => send({ type: 'run:resume', runId: run.id })} />
                <GlassButton size={small} icon="x" tone="stop" label="End run" onClick={() => send({ type: 'run:cancel', runId: run.id })} />
              </>
            )}
            {phase === 'done' && result && !card && (
              <span className="done-mark" aria-label={`${result.verified} sent`}><Check />{result.verified}</span>
            )}
          </div>

          {card === 'offer' && suggestion && (
            <Card>
              <Line title={suggestion.message} />
              <Actions
                no={{ label: 'Not now', onClick: () => send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'not_now' }) }}
                yes={{ label: 'Do it', onClick: () => send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'accept' }) }} />
            </Card>
          )}

          {card === 'preflight' && preflight && (
            <Card>
              <Line
                title={`${preflight.drafts.length - preflight.flagged.length} messages ready`}
                sub={preflight.flagged.length ? <><span className="warn">!</span>{preflight.flagged.map((f) => f.issue).join(', ')}, skipped</> : `“${preflight.drafts[0]?.text}”`} />
              <Actions
                no={{ label: 'Cancel', onClick: () => send({ type: 'run:cancel', runId: preflight.runId }) }}
                yes={{ label: 'Start', onClick: () => send({ type: 'run:approve', runId: preflight.runId, draftVersion: preflight.draftVersion, drafts: preflight.drafts, skippedIds: preflight.flagged.map((f) => f.rowId) }) }} />
            </Card>
          )}

          {card === 'question' && question && run && (
            <div className="panel panel-col" style={{ top: menuBar }}>
              <div className="panel-foot">
                <Line title={question.prompt} />
                <GlassButton icon="x" label="Ask me later" size={30} onClick={() => setLaterId(question.id)} />
              </div>
              {question.options.map((o) => (
                <button key={o.id} type="button" className="option glass-pill"
                  onClick={() => { send({ type: 'run:answer', runId: run.id, questionId: question.id, pick: o.id, scope: remember ? 'remember' : 'this_row' }); onAnswered('question'); }}>
                  <span>{o.label}</span>
                  {o.evidence.map((e) => <span key={e} className="evidence"><Check />{e}</span>)}
                </button>
              ))}
              <label className="remember">
                <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                <span className="switch" aria-hidden="true" />Remember for similar cases
              </label>
            </div>
          )}

          {card === 'rule' && rule && run && (
            <Card>
              <Line title="Save this rule?" sub={rule.text} />
              <Actions
                no={{ label: 'Just this once', onClick: () => { send({ type: 'skill:rule-decision', runId: run.id, ruleId: rule.id, decision: 'once' }); onAnswered('rule'); } }}
                yes={{ label: 'Save rule', onClick: () => { send({ type: 'skill:rule-decision', runId: run.id, ruleId: rule.id, decision: 'save' }); onAnswered('rule'); } }} />
            </Card>
          )}

          {card === 'save' && result && (
            <Card>
              <Line
                title="Save as skill?"
                sub={[`${result.verified} sent`, result.skipped && `${result.skipped} skipped`, result.handedBack && `${result.handedBack} handed back`, result.failed && `${result.failed} failed`].filter(Boolean).join(' · ')} />
              <Actions
                no={{ label: 'Just this once', onClick: () => { send({ type: 'skills:decision', runId: result.runId, decision: 'once' }); onAnswered('save'); } }}
                yes={{ label: 'Save skill', onClick: () => { send({ type: 'skills:decision', runId: result.runId, decision: 'save' }); onAnswered('save'); } }} />
            </Card>
          )}

          {acting && run && <div className="progress" style={{ width: `${(run.done / run.total) * 100}%` }} />}
        </div>
      </div>

      {phase === 'working' && run?.note && <div className="note" style={{ left: width / 2, top: islandH + 8 }}><Check />{run.note}</div>}

      <div className={`pet-seat ${phase === 'off' ? 'pet-off' : ''}`} style={{ right: petRight, top: 2, height: petH }}
        role="button" aria-label={parked ? 'Open the parked question' : phase === 'off' ? 'Start watching' : 'Stop watching'}
        onClick={onPetClick} onPointerEnter={() => host.setHit(true)} onPointerLeave={() => host.setHit(false)}>
        <Pet kind={pet} mood={moodOf(view)} height={petH} holdsMarble={!acting} />
        {parked && <span className="badge" aria-hidden="true">{run?.parked || 1}</span>}
      </div>

      {acting && <MarbleCursor pet={pet} start={{ x: left - petH * 0.4, y: petH * 0.8 }} target={run?.target && { x: run.target.fx * width, y: run.target.fy * height }} paused={phase === 'paused'} />}
    </div>
  );
}

function Card({ children }: { children: ReactNode }) {
  return <div className="panel"><div className="panel-foot">{children}</div></div>;
}

function Line({ title, sub }: { title: string; sub?: ReactNode }) {
  return <div className="line"><span className="ask">{title}</span>{sub && <span className="sub">{sub}</span>}</div>;
}

function Actions({ no, yes }: { no: { label: string; onClick: () => void }; yes: { label: string; onClick: () => void } }) {
  return (
    <div className="actions">
      <GlassButton icon="x" label={no.label} onClick={no.onClick} />
      <GlassButton icon="check" tone="go" label={yes.label} onClick={yes.onClick} />
    </div>
  );
}

function Check() {
  return <svg width="11" height="11" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5 8.5 15 16.5 5.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

function MarbleCursor(props: { pet: PetKind; start: { x: number; y: number }; target?: { x: number; y: number }; paused: boolean }) {
  const [pos, setPos] = useState(props.start);
  useEffect(() => {
    if (!props.target) return;
    const id = requestAnimationFrame(() => setPos(props.target!));
    return () => cancelAnimationFrame(id);
  }, [props.target?.x, props.target?.y]);
  return (
    <div className={`marble-cursor ${props.paused ? 'is-paused' : ''}`} style={{ transform: `translate(${pos.x + 4}px, ${pos.y + 4}px)` }} aria-hidden="true">
      <Marble size={26} theme={props.pet} spinning={!props.paused} />
    </div>
  );
}
