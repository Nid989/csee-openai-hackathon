// Stage mode: the pet on a mock desktop (wallpaper, sheet, messages), sized like the design (1440x900),
// with a control bar to replay the demo, preview each state and switch pets.
import type { PetKind, PetMsg } from '../../shared/protocol';
import { Overlay } from './Overlay';
import { Marble } from '../pets/Marble';
import { PET_KINDS } from '../pets/Pet';
import type { View } from '../lib/state';
import { PREVIEWS } from '../lib/previews';
import type { Source } from '../lib/brain';
import { launch } from '../lib/host';
import type { Settings } from './NotchPanel';

const W = 1440, H = 900, MENU = 34;

// 10 leads (PLAN_Reconciled_V2 §10): the first two were done by hand, the pet does the other 8.
const BY_HAND = ['Anna Keller', 'David Roth'];
const LEADS: [string, string, string][] = [
  ['Anna Keller', 'Vela', 'Head of Operations'],
  ['David Roth', 'Kranich GmbH', 'Founder'],
  ['Mia Schulz', 'Northwind', 'VP Sales'],
  ['Jan Weber', 'Kontor AG', 'COO'],
  ['Tom Becker', 'Brightlane', 'Growth Lead'],
  ['Lena Fischer', 'Halden', 'CTO'],
  ['Paul Wagner', 'Orbit Labs', 'Head of RevOps'],
  ['Sara Klein', 'Fjord', 'CEO'],
  ['Ben Hoffmann', '', 'Founder'],
  ['Nora Wolf', 'Lumen', 'COO'],
];

interface Props {
  view: View; pet: PetKind; source: Source;
  send: (m: PetMsg) => void; onWatch: (on: boolean) => void; onAnswered: (what: 'question' | 'rule' | 'save' | 'resume' | 'approve' | 'review' | 'accept') => void; onPet: (p: PetKind) => void;
  onRestart: () => void; onPreview: (v: View) => void;
  settings?: Settings; // T0020
}

export function Stage({ view, pet, source, send, onWatch, onAnswered, onPet, onRestart, onPreview, settings }: Props) {
  const done = new Set([...BY_HAND, ...(view.sent ?? [])]);
  const current = view.phase === 'working' ? view.run?.label.split(' · ')[1] : undefined;
  const parkedRow = view.question ? LEADS[Number(view.question.rowId.slice(1)) - 1]?.[0] : undefined;
  const skipped = new Set((view.preflight?.flagged ?? []).map((f) => LEADS[Number(f.rowId.slice(1)) - 1]?.[0]));
  if (view.phase === 'done' && view.result?.skipped) skipped.add('Ben Hoffmann');
  const composing = view.phase === 'working' && (view.run?.target?.fx ?? 0) > 0.5;
  const who = (current ?? 'Anna Keller').split(' ')[0];
  const sentList = LEADS.filter(([n]) => done.has(n));

  return (
    <div className="stage">
      <div className="screen" style={{ width: W, height: H }}>
        <div className="menubar" style={{ height: MENU }}>
          <div className="menubar-left"><b>Pet</b><span>File</span><span>Edit</span><span>View</span><span>Window</span></div>
          <div className="menubar-right"><span>100%</span><span>Sat 12 Dec 10:29</span></div>
        </div>

        <section className="win sheet" aria-label="leads.xlsx">
          <div className="titlebar"><Lights /><span className="title">leads.xlsx</span><span className="saved">Saved</span></div>
          <div className="grid head"><span /><span>Name</span><span>Company</span><span>Role</span><span>Status</span></div>
          {LEADS.map(([name, company, role], i) => {
            const status = done.has(name) ? 'Sent' : name === parkedRow ? 'Asking' : skipped.has(name) ? 'Skipped' : 'New';
            return (
              <div key={name} className="grid">
                <span className="rownum">{i + 2}</span>
                <span className={name === current && !composing ? 'cell-active' : ''}>{name}</span><span>{company}</span><span className="muted">{role}</span>
                <span className={`status-${status.toLowerCase()}`}>{status}</span>
              </div>
            );
          })}
        </section>

        <section className="win messages" aria-label="Messages">
          <div className="titlebar"><Lights /><span className="url">network.demo/messages</span></div>
          <div className="msg-body">
            <aside className="threads">
              {LEADS.slice(0, 7).map(([name], i) => (
                <div key={name} className={`thread ${name === (current ?? 'Anna Keller') ? 'thread-on' : ''}`}>
                  <span className="avatar" style={{ background: ['#7c5cff', '#e0794a', '#2f9e6e', '#3a7bd5', '#c2477a', '#8a6d3b', '#4a8f9e'][i] }}>{name.split(' ').map((w) => w[0]).join('')}</span>
                  <span className="thread-text"><b>{name}</b><span>{done.has(name) ? `You: Hi ${name.split(' ')[0]}…` : 'Connected recently'}</span></span>
                </div>
              ))}
            </aside>
            <div className="convo">
              <div className="convo-head"><b>{current ?? 'Anna Keller'}</b><span>{sentList.length} of {LEADS.length} messaged</span></div>
              <div className="convo-log">
                {!current && <p className="bubble">Hi Anna, great to connect — curious how Vela handles outreach.</p>}
              </div>
              <div className={`composer ${composing ? 'composer-on' : ''}`}>{composing ? `Hi ${who}, great to connect — curious how your team handles outreach.` : 'Write a message…'}</div>
              <div className="composer-foot"><span className={`send ${composing ? 'send-on' : ''}`}>Send</span></div>
            </div>
          </div>
        </section>

        <div className="dock glass-surface">
          <span className="dock-app sheet-icon">X</span>
          <span className="dock-app web-icon" />
          <Marble size={52} theme={pet} />
        </div>

        <Overlay view={view} pet={pet} detailed={launch.detailed} width={W} height={H} menuBar={MENU} send={send} onWatch={onWatch} onAnswered={onAnswered} settings={settings} />
      </div>

      <div className="controls">
        <button type="button" className="ctl ctl-primary" onClick={onRestart}>Play demo</button>
        {PREVIEWS.map((p) => (
          <button key={p.label} type="button" className={`ctl ${p.view === view ? 'ctl-on' : ''}`} onClick={() => onPreview(p.view)}>{p.label}</button>
        ))}
        <span className="ctl-sep" />
        {PET_KINDS.map(({ kind, name }) => (
          <button key={kind} type="button" className={`ctl ${pet === kind ? 'ctl-on' : ''}`} onClick={() => onPet(kind)}>{name}</button>
        ))}
        <span className="source">{source === 'brain' ? 'Live brain' : 'Scripted demo'}</span>
      </div>
    </div>
  );
}

function Lights() {
  return <span className="lights" aria-hidden="true"><i /><i /><i /></span>;
}
