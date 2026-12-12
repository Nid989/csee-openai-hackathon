// T0030: the forecast in the notch: what the recruiter does next, several steps ahead.
// Marble says what is new and offers to help. The list moves on as they work. The card shows every text word for word, so
// "Yes, go ahead" is the one approval; each text is shown again for a moment while it goes out.
import { useState } from 'react';
import type { Forecast, Pattern, PetKind, PetMsg, Quiet, Send } from '../../shared/protocol';
import { Marble } from '../pets/Marble';
import { TextButton } from './Glass';
import { OfferCard } from './OfferCard';

const ROW = 40, HEAD = 62, FOOT = 60, LINE = 18, CHECK = 24;
const MARK = { met: '✓', missing: '✕', unclear: '?' };
const askLines = (text: string) => Math.min(8, text.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 58)), 0));

const first = (name: string) => name.split(' ')[0];
const ready = (f: Forecast) => f.opening || f.situation;
const DOING: Record<string, string> = {
  open_cv: 'Reading the CV', open_role: 'Looking up the role', check_calendar: 'Looking at the calendar',
  search_profile: 'Looking for the profile', view_profile: 'Reading the profile', send_connection: 'Sending the request',
  reply_linkedin: 'Writing to', reply_email: 'Writing to', create_invite: 'Sending the invite',
  add_to_tracker: 'Noting it in the sheet', update_tracker: 'Noting it in the sheet',
  set_reminder: 'Setting a reminder',
};
const doing = (f: Forecast) => {
  const now = DOING[f.steps[0]?.action ?? ''] ?? 'Finishing up';
  return now === 'Writing to' ? `Writing to ${first(f.name)}…` : `${now}…`;
};
const ASK: Record<string, (name: string) => string> = {
  create_invite: (n) => `I’d send ${n} this invite. OK?`,
  send_connection: (n) => `I’d send ${n} a connection request. OK?`,
};
const asking = (f: Forecast) => (ASK[f.steps[0]?.action ?? ''] ?? ((n: string) => `I’d write this to ${n}. OK?`))(first(f.name));

const textH = (text: string) => askLines(text) * LINE + 20 + 8;
const asked = (f: Forecast): Send[] => f.ask?.items ?? (f.ask ? [{ action: f.steps[0]?.action ?? '', label: f.steps[0]?.label ?? '', text: f.ask.text }] : []);
const sendOf = (f: Forecast, action: string) => f.status === 'ready' ? f.sends?.find((s) => s.action === action) : undefined;
const answers = (f: Forecast) => !!f.sends?.some((s) => s.action.startsWith('reply_'));

// earStop: the island's ear already shows a Stop, so the card does not repeat it while it acts
export function forecastH(f: Forecast, earStop = false): number {
  const foot = f.status === 'acting' && earStop ? 8 : FOOT;
  if (f.ask) return HEAD + 10 + asked(f).reduce((h, s, _i, all) => h + textH(s.text) + (all.length > 1 ? 22 : 0), 0) + (f.note ? 26 : 0) + FOOT;
  if (f.preview) return HEAD + 14 + textH(f.preview.text) + foot;
  return HEAD + (f.status === 'ready' && ready(f).length > 46 ? LINE : 0) + (f.checks?.length ? f.checks.length * CHECK + 18 : 0) + f.steps.reduce((h, s) => h + ROW + (sendOf(f, s.action) ? textH(sendOf(f, s.action)!.text) : 0), 0) + (f.more ? 26 : 0) + (f.note ? 26 : 0) + (f.status === 'finished' ? 8 : foot);
}

export function ForecastCard({ f, pet, top, send, onHide, earStop = false }: { f: Forecast; pet: PetKind; top: number; send: (m: PetMsg) => void; onHide: () => void; earStop?: boolean }) {
  const title = f.batch ? f.opening : f.status === 'thinking' ? `Reading up on ${first(f.name)}…`
    : f.status === 'finished' ? f.note ? `Over to you for ${first(f.name)}` : `That’s all for ${first(f.name)} for now`
    : f.ask ? asked(f).length > 1 ? `Here’s what I’d send for ${first(f.name)}. OK?` : asking(f)
    : f.status === 'acting' ? doing(f)
    : ready(f);
  // the full name stays on the card whenever something is about to be sent
  const sub = f.batch ? f.offer : f.ask ? `${f.steps[0]?.label} · ${f.name}` : f.status === 'finished' ? f.scope === 'conversation' ? `I’ll answer when ${first(f.name)} writes back` : f.did.join(' · ')
    : f.status === 'ready' ? f.offer || f.name : f.preview ? `${f.preview.label} · ${f.name}` : f.name;
  const go = (scope: 'plan' | 'conversation') => send({ type: 'forecast:finish', planId: f.planId, scope });
  return (
    <div className="panel fc" style={{ top }} role="status" aria-live="polite">
      <div className="fc-head">
        <span className="line"><span className="ask">{title}</span>{sub && <span className="sub fc-cut">{sub}</span>}</span>
        {(f.status === 'thinking' || f.status === 'acting') && <Marble size={20} theme={pet} spinning />}
        {f.status === 'finished' && (f.scope === 'conversation'
          ? <TextButton label="Stop handling" onClick={() => send({ type: 'forecast:stop' })} />
          : <TextButton label="Hide" onClick={onHide} />)}
      </div>
      {!f.ask && !f.preview && !!f.checks?.length && (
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
      {f.ask ? asked(f).map((s) => <div key={s.action + s.label}>{asked(f).length > 1 && <b className="fc-what">{s.label}</b>}<p className="fc-ask">{s.text}</p></div>)
        : f.preview ? <p className="fc-ask is-going">{f.preview.text}</p> : (
        <ol className={`fc-steps ${f.status === 'thinking' ? 'is-old' : ''}`}>
          {f.steps.map((s, i) => (
            <li key={s.action} className={i === 0 ? 'is-next' : ''}>
              <div className="fc-row">
              <span className="fc-n">{f.did.length + i + 1}</span>
              <span className="fc-text"><b>{s.label}</b><span className="fc-cut">{s.detail}</span></span>
              {s.needsOk ? <span className="fc-ok">{sendOf(f, s.action) ? 'sends this' : 'your OK'}</span> : <span className="fc-seen" title="Similar past cases that went on like this">{s.seen}/{s.of}</span>}
              </div>
              {sendOf(f, s.action) && <p className="fc-ask">{sendOf(f, s.action)!.text}</p>}
            </li>
          ))}
        </ol>
      )}
      {!f.ask && !f.preview && f.more && <div className="fc-more">… {f.more}</div>}
      {!f.preview && f.note && <div className="fc-more"><span className="warn">!</span> {f.note}</div>}
      {f.status !== 'finished' && !(f.status === 'acting' && earStop) && (
        <div className="actions fc-foot">
          {f.ask ? (
            <>
              <TextButton label={f.ask.no ?? 'I’ll do it myself'} onClick={() => send({ type: 'forecast:stop' })} />
              <TextButton primary label={f.ask.yes ?? (asked(f).length > 1 ? 'OK, send these' : 'OK, send')} onClick={() => send({ type: 'forecast:ok', askId: f.ask!.id })} />
            </>
          ) : f.status === 'acting' ? (
            <TextButton label="Stop" onClick={() => send({ type: 'forecast:stop' })} />
          ) : (
            <>
              <TextButton label={f.status === 'ready' ? 'Not now' : 'Hide'} onClick={onHide} />
              {f.status === 'ready' && answers(f) && f.scope !== 'conversation' && <TextButton label="Handle the whole chat" onClick={() => go('conversation')} />}
              {f.status === 'ready' && <TextButton primary label="Yes, go ahead" onClick={() => go('plan')} />}
            </>
          )}
        </div>
      )}
    </div>
  );
}

const SHOWN = 4;
export const quietKey = (people: Quiet[]) => people.map((p) => p.caseId).join();
export const quietH = (people: Quiet[], pattern?: Pattern) =>
  HEAD + (pattern ? people.length * 24 + 44 : Math.min(people.length, SHOWN) * 32) + FOOT;

/** The recruiter did the same for several new people and we can do the rest (pattern.action): the ERP offer's
 *  card, with the apps around the marble, one screenshot per step from the last round by hand, X / Do for me. */
export function PatternOffer({ people, pattern, pet, menuBar, send, onHide }: { people: Quiet[]; pattern: Pattern; pet: PetKind; menuBar: number; send: (m: PetMsg) => void; onHide: () => void }) {
  const [busy, setBusy] = useState(false);
  const n = people.length;
  const labels = [...pattern.steps, 'Update Excel'];
  const now = pattern.now && pattern.like ? first(pattern.now) : '';
  const names = people.map((p) => first(p.name));
  const who = names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
  const s = {
    id: `pattern-${quietKey(people)}`,
    message: pattern.like ? `Same steps as for ${first(pattern.like)}?` : pattern.again ? `${n} more ${n === 1 ? 'person' : 'people'} in your Excel list` : `You did the same steps for ${pattern.count} people`,
    eligible: n,
    workflowName: 'Applicants → LinkedIn',
    steps: labels.map((label) => ({ label, app: /excel/i.test(label) ? 'sheet' as const : 'browser' as const })),
    frames: pattern.frames,
  };
  return (
    <OfferCard s={s} pet={pet} menuBar={menuBar} preparing={busy}
      sub={<>{now ? `Finish ${now}, then ` : 'Next: '}{who} · you see every message first</>}
      busyText={`Drafting ${n === 1 ? 'the message' : `${n} messages`}… nothing is sent yet`}
      onDiscard={onHide}
      onAccept={() => { if (!busy) { setBusy(true); send({ type: 'forecast:contact', caseIds: people.map((p) => p.caseId) }); } }} />
  );
}

/** The recruiter did the same for several new people from Excel: the steps we saw, and who is left. */
function PatternCard({ people, pattern, top, send, onHide }: { people: Quiet[]; pattern: Pattern; top: number; send: (m: PetMsg) => void; onHide: () => void }) {
  const [busy, setBusy] = useState(false);
  const n = people.length;
  const rest = n === 1 ? first(people[0].name) : `the other ${n}`;
  const way = [...pattern.steps, ...(pattern.action ? ['Update Excel'] : [])].join(' → ');
  const now = pattern.now && pattern.like ? first(pattern.now) : '';
  const also = n === 1 ? '' : n === 2 ? ` and do ${first(people[1].name)} too` : ` and do the other ${n - 1}`;
  return (
    <div className="panel fc" style={{ top }} role="status" aria-live="polite">
      <div className="fc-head">
        <span className="line">
          <span className="ask">{now ? pattern.action ? `Same steps as for ${first(pattern.like!)}?` : `You do the same as for ${first(pattern.like!)}` : pattern.again ? `${n} more ${n === 1 ? 'person' : 'people'} in your Excel list` : `You did the same steps for ${pattern.count} people`}</span>
          <span className="sub fc-cut">{!pattern.action ? `${n} ${n === 1 ? 'person' : 'people'} left. I know the steps, but can’t do them for you yet.` : now ? `Shall I finish ${now}${also}` : `Shall I do ${pattern.again ? 'the same for them' : rest}`}{!pattern.action ? '' : '? You see every message first.'}</span>
        </span>
      </div>
      <div className="fc-way" title={way}>{way}</div>
      <ul className="fc-quiet is-tight">
        {people.map((p) => <li key={p.caseId}><b>{p.name}</b><span>{p.role}</span></li>)}
      </ul>
      <div className="actions fc-foot">
        <TextButton label={pattern.action ? 'Not now' : 'Got it'} onClick={onHide} />
        {pattern.action && <TextButton primary label={busy ? 'One moment…' : n === 1 ? 'Yes, draft the message' : 'Yes, draft the messages'}
          onClick={() => { if (!busy) { setBusy(true); send({ type: 'forecast:contact', caseIds: people.map((p) => p.caseId) }); } }} />}
      </div>
    </div>
  );
}

/** Who has not answered for days. One nudge at a time, and each one asks for an OK. */
export function QuietCard({ people, pattern, top, send, onHide }: { people: Quiet[]; pattern?: Pattern; top: number; send: (m: PetMsg) => void; onHide: () => void }) {
  const [busy, setBusy] = useState(false);
  if (pattern) return <PatternCard key={quietKey(people)} people={people} pattern={pattern} top={top} send={send} onHide={onHide} />;
  const next = people[0];
  return (
    <div className="panel fc" style={{ top }} role="status" aria-live="polite">
      <div className="fc-head">
        <span className="line"><span className="ask">{first(next.name)} hasn’t answered in {next.days} days</span><span className="sub fc-cut">{people.length === 1 ? 'Shall I write a short nudge?' : `And ${people.length - 1} more ${people.length === 2 ? 'has' : 'have'} gone quiet. Shall I start with ${first(next.name)}?`}</span></span>
      </div>
      <ul className="fc-quiet">
        {people.slice(0, SHOWN).map((p) => <li key={p.caseId}><b>{p.name}</b><span>{p.days} days</span></li>)}
      </ul>
      <div className="actions fc-foot">
        <TextButton label="Hide" onClick={onHide} />
        <TextButton primary label={busy ? 'Writing…' : `Draft a nudge for ${first(next.name)}`} onClick={() => { if (!busy) { setBusy(true); send({ type: 'forecast:followup', caseId: next.caseId }); } }} />
      </div>
    </div>
  );
}
