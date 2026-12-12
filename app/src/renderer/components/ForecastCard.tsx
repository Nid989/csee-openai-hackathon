// T0030: the forecast in the notch: what the recruiter does next, several steps ahead.
// Marble says what is new and offers to help. The steps move on as they work. The card shows every text word for word, so
// "Do for me" is the one approval; each text is shown again for a moment while it goes out.
// Every HR card wears the ERP offer's shell (OfferCard.tsx): the marble with the apps top left, the head under the
// notch, the steps as numbered screenshot cards, then X and the one bright button.
import { useState, type ReactNode } from 'react';
import type { Forecast, ForecastStep, Pattern, PetKind, PetMsg, Quiet, Send } from '../../shared/protocol';
import type { End } from '../lib/workflows';
import { GlassButton, TextButton } from './Glass';
import { FOOT, OfferCard, OfferHero, OfferStrip, STRIP_H, stripTop } from './OfferCard';

const LINE = 18, CHECK = 24, WHAT = 22, MORE = 26;
const MARK = { met: '✓', missing: '✕', unclear: '?' };
const HR_APPS: End[] = ['sheet', 'browser']; // the Excel list, and the mail, LinkedIn, calendar and applicant pages
const askLines = (text: string) => Math.min(8, text.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 76)), 0));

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

const textH = (text: string) => askLines(text) * LINE + 20; // the box; 8 more below it
const asked = (f: Forecast): Send[] => f.ask?.items ?? (f.ask ? [{ action: f.steps[0]?.action ?? '', label: f.steps[0]?.label ?? '', text: f.ask.text }] : []);
const sendOf = (f: Forecast, action: string) => f.status === 'ready' ? f.sends?.find((s) => s.action === action) : undefined;
const answers = (f: Forecast) => !!f.sends?.some((s) => s.action.startsWith('reply_'));
const appOf = (s: ForecastStep): End => s.action === 'open_cv' ? 'pdf' : s.app === 'sheet' ? 'sheet' : 'browser';
/** The texts on the card, each under what it is: the question's, the one going out, or (ready) what each step would send. */
const texts = (f: Forecast): Array<{ key: string; what?: string; text: string }> =>
  f.ask ? asked(f).map((s, _i, all) => ({ key: s.action + s.label, what: all.length > 1 ? s.label : undefined, text: s.text }))
  : f.preview ? [{ key: 'preview', text: f.preview.text }]
  : f.steps.flatMap((s, i) => { const t = sendOf(f, s.action); return t ? [{ key: s.action, what: `${f.did.length + i + 1} · ${s.label} · sends exactly this`, text: t.text }] : []; });
const listed = (f: Forecast) => !f.ask && !f.preview; // the steps, what the CV shows and what would go out

// earStop: the island's ear shows the one Stop while it acts, so the card has no footer then
const footless = (f: Forecast, earStop: boolean) => f.status === 'acting' && earStop && !f.ask;
export function forecastH(f: Forecast, menuBar: number, earStop = false): number {
  const strip = listed(f) && f.steps.length > 0;
  const body = (strip ? STRIP_H : 6)
    + (listed(f) && f.checks?.length ? WHAT + f.checks.length * CHECK + 6 : 0)
    + texts(f).reduce((h, t) => h + (t.what ? WHAT : 0) + textH(t.text) + 8, 0)
    + (listed(f) && f.more ? MORE : 0) + (!f.preview && f.note ? MORE : 0);
  return stripTop(menuBar) - menuBar + body + (footless(f, earStop) ? 10 : FOOT);
}

/** The offer's shell for the HR cards: hero, head, whatever the card shows where the strip is, footer. */
function Shell({ pet, menuBar, busy, flow, title, sub, body = '', foot, children }: {
  pet: PetKind; menuBar: number; busy?: boolean; /** whom it is about, above the title */ flow?: string; title: string; sub?: string;
  /** is-text: no strip on top, the body starts a little lower; is-old: being thought over */ body?: string; foot?: ReactNode; children?: ReactNode;
}) {
  return (
    <div className="offer fc-shell" role="status" aria-live="polite">
      <OfferHero apps={HR_APPS} pet={pet} spinning={busy} />
      <div className="offer-head" style={{ top: menuBar + 4 }}>
        {flow && <span className="offer-flow"><b>{flow}</b></span>}
        <span className="offer-title">{title}</span>
        {sub && <span className="offer-sub">{sub}</span>}
      </div>
      <div className={`fc-body ${body}`} style={{ top: stripTop(menuBar) }}>{children}</div>
      {foot && <div className="offer-foot">{foot}</div>}
    </div>
  );
}

export function ForecastCard({ f, pet, menuBar, send, onHide, earStop = false }: { f: Forecast; pet: PetKind; menuBar: number; send: (m: PetMsg) => void; onHide: () => void; earStop?: boolean }) {
  const title = f.batch ? f.opening ?? '' : f.status === 'thinking' ? `Reading up on ${first(f.name)}…`
    : f.status === 'finished' ? f.note ? `Over to you for ${first(f.name)}` : `That’s all for ${first(f.name)} for now`
    : f.ask ? asked(f).length > 1 ? `Here’s what I’d send for ${first(f.name)}. OK?` : asking(f)
    : f.status === 'acting' ? doing(f)
    : ready(f);
  // the full name stays on the card (above the title), so it is there whenever something is about to be sent
  const sub = f.batch ? f.offer : f.ask ? f.steps[0]?.label : f.status === 'finished' ? f.scope === 'conversation' ? `I’ll answer when ${first(f.name)} writes back` : f.did.join(' · ')
    : f.status === 'ready' ? f.offer : f.preview ? f.preview.label : f.status === 'acting' ? f.steps[0]?.detail : '';
  const go = (scope: 'plan' | 'conversation') => send({ type: 'forecast:finish', planId: f.planId, scope });
  const strip = listed(f) && f.steps.length > 0;
  const shots = !!f.frames?.some(Boolean);
  const foot = f.status === 'finished' ? (f.scope === 'conversation'
      ? <TextButton label="Stop handling" onClick={() => send({ type: 'forecast:stop' })} />
      : <GlassButton icon="x" label="Hide" onClick={onHide} />)
    : f.ask ? (
      <>
        <TextButton label={f.ask.no ?? 'I’ll do it myself'} onClick={() => send({ type: 'forecast:stop' })} />
        <TextButton primary label={f.ask.yes ?? (asked(f).length > 1 ? 'OK, send these' : 'OK, send')} onClick={() => send({ type: 'forecast:ok', askId: f.ask!.id })} />
      </>
    ) : f.status === 'acting' ? !earStop && <TextButton label="Stop" onClick={() => send({ type: 'forecast:stop' })} />
    : (
      <>
        <GlassButton icon="x" label={f.status === 'ready' ? 'Not now' : 'Hide'} onClick={onHide} />
        {f.status === 'ready' && answers(f) && f.scope !== 'conversation' && <TextButton label="Handle the whole chat" onClick={() => go('conversation')} />}
        {f.status === 'ready' && <TextButton primary label="Do for me" onClick={() => go('plan')} />}
      </>
    );
  return (
    <Shell pet={pet} menuBar={menuBar} busy={f.status === 'thinking' || f.status === 'acting'} flow={f.name} title={title} sub={sub} foot={foot}
      body={`${strip ? '' : 'is-text'} ${f.status === 'thinking' ? 'is-old' : ''}`}>
      {strip && (
        <OfferStrip from={f.did.length} now={f.status === 'acting' ? 0 : undefined} frames={f.frames}
          title={f.status === 'acting' ? 'Steps I’m taking' : f.status === 'thinking' ? 'Checking the next steps…' : 'Steps I’ll take'}
          note={`${f.steps.length} ${f.steps.length === 1 ? 'step' : 'steps'}${shots ? ' · as you last did them' : ''}`}
          steps={f.steps.map((s) => ({
            label: s.label, app: appOf(s), hint: s.detail,
            badge: s.needsOk ? <span className="offer-badge is-ok">{sendOf(f, s.action) ? 'sends this' : 'your OK'}</span>
              : <span className="offer-badge" title="Similar past cases that went on like this">{s.seen}/{s.of}</span>,
          }))} />
      )}
      {listed(f) && !!f.checks?.length && (
        <>
          <b className="fc-what">What the CV shows</b>
          <ul className="fc-checks" aria-label="What the CV shows">
            {f.checks.map((c) => (
              <li key={c.need} className={`is-${c.status}`}>
                <span className="fc-mark" aria-hidden="true">{MARK[c.status]}</span>
                <b>{c.need}</b><span className="fc-status">{c.status}</span>
                <span className="fc-cut" title={c.evidence}>{c.evidence ? `“${c.evidence}”` : 'nothing in the CV'}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {/* as tall as forecastH counts it; a longer text scrolls inside */}
      {texts(f).map((t) => <div key={t.key}>{t.what && <b className="fc-what">{t.what}</b>}<p className={`fc-ask ${f.preview && !f.ask ? 'is-going' : ''}`} style={{ height: textH(t.text) }}>{t.text}</p></div>)}
      {listed(f) && f.more && <div className="fc-more">… {f.more}</div>}
      {!f.preview && f.note && <div className="fc-more"><span className="warn">!</span> {f.note}</div>}
    </Shell>
  );
}

const SHOWN = 4, PEOPLE_H = 82;
export const quietKey = (people: Quiet[]) => people.map((p) => p.caseId).join();
export const quietH = (people: Quiet[], menuBar: number, pattern?: Pattern) => stripTop(menuBar) - menuBar + (pattern ? STRIP_H : PEOPLE_H) + FOOT;
/** "Nina, Omar and 6 more": first names, never a tall list. */
const named = (people: Quiet[], max = 3) => {
  const names = people.map((p) => first(p.name));
  if (names.length === 1) return names[0];
  return names.length <= max ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : `${names.slice(0, max).join(', ')} and ${names.length - max} more`;
};
/** What the routine card says first. A count is only named from 2 on (the brain can send less when it knows the steps from one round). */
const patternTitle = (p: Pattern, n: number) => p.now && p.like ? p.action ? `Same steps as for ${first(p.like)}?` : `You do the same as for ${first(p.like)}`
  : p.again ? `${n} more ${n === 1 ? 'person' : 'people'} in your Excel list`
  : p.count >= 2 ? `You did the same steps for ${p.count} people` : p.action ? 'Same steps for the next one?' : 'You take the same steps each time';
const stepApp = (label: string): End => /excel/i.test(label) ? 'sheet' : 'browser';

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
    message: patternTitle(pattern, n),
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

/** The recruiter did the same for several new people, but it is nothing we can do for them (no pattern.action):
 *  the steps we saw as cards, who is left in the sub line, and only a way to close it. */
function PatternCard({ people, pattern, pet, menuBar, onHide }: { people: Quiet[]; pattern: Pattern; pet: PetKind; menuBar: number; onHide: () => void }) {
  const n = people.length, k = pattern.steps.length;
  return (
    <Shell pet={pet} menuBar={menuBar} title={patternTitle(pattern, n)}
      sub={`${n} ${n === 1 ? 'person' : 'people'} left: ${named(people)}. I know the steps, but can’t do them for you yet.`}
      foot={<GlassButton icon="x" label="Got it" onClick={onHide} />}>
      <OfferStrip steps={pattern.steps.map((label) => ({ label, app: stepApp(label) }))} frames={pattern.frames}
        title="Steps you take" note={`${k} ${k === 1 ? 'step' : 'steps'}${pattern.frames?.some(Boolean) ? ' · as you last did them' : ''}`} />
    </Shell>
  );
}

/** Who has not answered for days. One nudge at a time, and each one asks for an OK. */
export function QuietCard({ people, pattern, pet, menuBar, send, onHide }: { people: Quiet[]; pattern?: Pattern; pet: PetKind; menuBar: number; send: (m: PetMsg) => void; onHide: () => void }) {
  const [busy, setBusy] = useState(false);
  if (pattern) return <PatternCard people={people} pattern={pattern} pet={pet} menuBar={menuBar} onHide={onHide} />;
  const next = people[0];
  return (
    <Shell pet={pet} menuBar={menuBar} busy={busy} title={`${first(next.name)} hasn’t answered in ${next.days} days`}
      sub={people.length === 1 ? 'Shall I write a short nudge?' : `And ${people.length - 1} more ${people.length === 2 ? 'has' : 'have'} gone quiet. Shall I start with ${first(next.name)}?`}
      foot={<>
        <GlassButton icon="x" label="Hide" onClick={onHide} />
        <TextButton primary label={busy ? 'Writing…' : `Draft a nudge for ${first(next.name)}`} onClick={() => { if (!busy) { setBusy(true); send({ type: 'forecast:followup', caseId: next.caseId }); } }} />
      </>}>
      <div className="offer-strip-head"><span>No answer yet</span><span className="count">longest first</span></div>
      <ul className="fc-people">
        {people.slice(0, SHOWN).map((p, i) => <li key={p.caseId} className={i ? '' : 'is-next'}><b>{p.name}</b><span>{p.days} days</span></li>)}
      </ul>
    </Shell>
  );
}
