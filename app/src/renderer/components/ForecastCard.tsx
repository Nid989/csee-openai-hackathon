// T0030: the forecast in the notch: what the recruiter does next, several steps ahead.
// The list moves on as they work. Marble asks whether to take over; only after "Yes, take over" does
// its marble cursor do the steps. Each step others can see
// shows its exact text first and waits for an OK.
import { useState } from 'react';
import type { Forecast, PetKind, PetMsg, Quiet } from '../../shared/protocol';
import { Marble } from '../pets/Marble';
import { TextButton } from './Glass';

const ROW = 40, HEAD = 62, FOOT = 60, LINE = 18, CHECK = 24;
const MARK = { met: '✓', missing: '✕', unclear: '?' };
const askLines = (text: string) => Math.min(8, text.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 58)), 0));

export function forecastH(f: Forecast): number {
  if (f.ask) return HEAD + 30 + askLines(f.ask.text) * LINE + 22 + FOOT;
  return HEAD + (f.checks?.length ? f.checks.length * CHECK + 18 : 0) + f.steps.length * ROW + (f.more ? 26 : 0) + (f.note ? 26 : 0) + (f.status === 'finished' ? 8 : FOOT);
}

export function ForecastCard({ f, pet, top, send, onHide }: { f: Forecast; pet: PetKind; top: number; send: (m: PetMsg) => void; onHide: () => void }) {
  const n = f.steps.length;
  const title = f.status === 'thinking' ? `Reading ${f.name}…`
    : f.status === 'finished' ? f.note ? `${f.name}: over to you` : `${f.name}: nothing left to do`
    : f.ask ? `Send this for ${f.name}?`
    : f.status === 'acting' ? `Finishing ${f.name}`
    : `Shall I do the next ${n === 1 ? 'step' : `${n} steps`} for you?`;
  const sub = f.ask ? f.steps[0]?.label : f.status === 'finished' ? f.did.join(' · ') : f.status === 'ready' ? [f.name, f.situation].filter(Boolean).join(' · ') : f.situation;
  return (
    <div className="panel fc" style={{ top }} role="status" aria-live="polite">
      <div className="fc-head">
        <span className="line"><span className="ask">{title}</span>{sub && <span className="sub fc-cut">{sub}</span>}</span>
        {(f.status === 'thinking' || f.status === 'acting') && <Marble size={20} theme={pet} spinning />}
        {f.status === 'finished' && <TextButton label="Hide" onClick={onHide} />}
      </div>
      {!f.ask && !!f.checks?.length && (
        <ul className="fc-checks" aria-label="What the CV shows">
          {f.checks.map((c) => (
            <li key={c.need} className={`is-${c.status}`}>
              <span className="fc-mark" aria-hidden="true">{MARK[c.status]}</span>
              <b>{c.need}</b><span className="fc-status">{c.status}</span>
              <span className="fc-cut" title={c.evidence}>{c.evidence ? `“${c.evidence}”` : 'nothing in the CV'}</span>
            </li>
          ))}
        </ul>
      )}
      {f.ask ? <p className="fc-ask">{f.ask.text}</p> : (
        <ol className={`fc-steps ${f.status === 'thinking' ? 'is-old' : ''}`}>
          {f.steps.map((s, i) => (
            <li key={s.action} className={i === 0 ? 'is-next' : ''}>
              <span className="fc-n">{f.did.length + i + 1}</span>
              <span className="fc-text"><b>{s.label}</b><span className="fc-cut">{s.detail}</span></span>
              {s.needsOk ? <span className="fc-ok">your OK</span> : <span className="fc-seen" title="Similar past cases that went on like this">{s.seen}/{s.of}</span>}
            </li>
          ))}
        </ol>
      )}
      {!f.ask && f.more && <div className="fc-more">… {f.more}</div>}
      {f.note && <div className="fc-more"><span className="warn">!</span> {f.note}</div>}
      {f.status !== 'finished' && (
        <div className="actions fc-foot">
          {f.ask ? (
            <>
              <TextButton label="I’ll do it myself" onClick={() => send({ type: 'forecast:stop' })} />
              <TextButton primary label="OK, send" onClick={() => send({ type: 'forecast:ok', askId: f.ask!.id })} />
            </>
          ) : f.status === 'acting' ? (
            <TextButton label="Stop" onClick={() => send({ type: 'forecast:stop' })} />
          ) : (
            <>
              <TextButton label={f.status === 'ready' ? 'Not now' : 'Hide'} onClick={onHide} />
              {f.status === 'ready' && <TextButton primary label="Yes, take over" onClick={() => send({ type: 'forecast:finish' })} />}
            </>
          )}
        </div>
      )}
    </div>
  );
}

const SHOWN = 4;
export const quietKey = (people: Quiet[]) => people.map((p) => p.caseId).join();
export const quietH = (people: Quiet[]) => HEAD + Math.min(people.length, SHOWN) * 32 + FOOT;

/** Who has not answered for days. One nudge at a time, and each one asks for an OK. */
export function QuietCard({ people, top, send, onHide }: { people: Quiet[]; top: number; send: (m: PetMsg) => void; onHide: () => void }) {
  const [busy, setBusy] = useState(false);
  const first = people[0];
  return (
    <div className="panel fc" style={{ top }} role="status" aria-live="polite">
      <div className="fc-head">
        <span className="line"><span className="ask">{people.length === 1 ? '1 applicant has' : `${people.length} applicants have`} gone quiet</span><span className="sub fc-cut">No reply for 5 days or more</span></span>
      </div>
      <ul className="fc-quiet">
        {people.slice(0, SHOWN).map((p) => <li key={p.caseId}><b>{p.name}</b><span>{p.days} days</span></li>)}
      </ul>
      <div className="actions fc-foot">
        <TextButton label="Hide" onClick={onHide} />
        <TextButton primary label={busy ? 'Writing…' : `Draft a nudge for ${first.name.split(' ')[0]}`} onClick={() => { if (!busy) { setBusy(true); send({ type: 'forecast:followup', caseId: first.caseId }); } }} />
      </div>
    </div>
  );
}
