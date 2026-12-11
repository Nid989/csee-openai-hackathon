// Stage mode: the pet on a mock desktop (wallpaper, sheet, messages), sized like the design (1440x900),
// with a control bar to replay the demo, preview each state and switch pets.
import type { PetKind, PetMsg } from '../../shared/protocol';
import { Overlay } from './Overlay';
import { Marble } from '../pets/Marble';
import type { View } from '../lib/state';
import { PREVIEWS } from '../lib/previews';
import type { Source } from '../lib/brain';

const W = 1440, H = 900, MENU = 34;

const LEADS: [string, string, string][] = [
  ['Lena Hofmann', 'Hofmann Labs', 'Head of Operations'],
  ['Jonas Weber', 'Kranich GmbH', 'Founder'],
  ['Priya Natarajan', 'Northfold', 'VP Sales'],
  ['Tom Becker', 'Isarwerk', 'COO'],
  ['Sofia Marino', 'Lumetra', 'Growth Lead'],
  ['Felix Braun', 'Quartzline', 'CTO'],
  ['Ana Ribeiro', 'Tidepool AI', 'Head of RevOps'],
  ['Max Schulz', 'Brezel Data', 'CEO'],
];

interface Props {
  view: View; pet: PetKind; source: Source;
  send: (m: PetMsg) => void; onWatch: (on: boolean) => void; onPet: (p: PetKind) => void;
  onRestart: () => void; onPreview: (v: View) => void;
}

export function Stage({ view, pet, source, send, onWatch, onPet, onRestart, onPreview }: Props) {
  const sent = view.phase === 'done' ? LEADS.length : view.run && (view.phase === 'working' || view.phase === 'ask') ? Math.min(view.run.done - 1, LEADS.length) : 0;
  const composing = view.phase === 'ask' || (view.phase === 'working' && (view.run?.target?.fx ?? 0) > 0.5);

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
            const isSent = i < sent;
            const isActive = view.phase === 'working' && i === sent && !composing;
            return (
              <div key={name} className="grid">
                <span className="rownum">{i + 2}</span>
                <span className={isActive ? 'cell-active' : ''}>{name}</span><span>{company}</span><span className="muted">{role}</span>
                <span className={isSent ? 'status-sent' : 'status-new'}>{isSent ? 'Sent' : 'New'}</span>
              </div>
            );
          })}
        </section>

        <section className="win messages" aria-label="Messages">
          <div className="titlebar"><Lights /><span className="url">network.demo/messages</span></div>
          <div className="msg-body">
            <aside className="threads">
              {LEADS.slice(0, 6).map(([name], i) => (
                <div key={name} className={`thread ${i === 0 ? 'thread-on' : ''}`}>
                  <span className="avatar" style={{ background: ['#7c5cff', '#e0794a', '#2f9e6e', '#3a7bd5', '#c2477a', '#8a6d3b'][i] }}>{name.split(' ').map((w) => w[0]).join('')}</span>
                  <span className="thread-text"><b>{name}</b><span>{i < sent ? `You: Hi ${name.split(' ')[0]}…` : 'Connected recently'}</span></span>
                </div>
              ))}
            </aside>
            <div className="convo">
              <div className="convo-head"><b>Lena Hofmann</b><span>Head of Operations at Hofmann Labs</span></div>
              <div className="convo-log">
                {sent > 0 && <p className="bubble">Hi Lena, I saw Hofmann Labs is growing its ops team. Would a 15 minute chat next week make sense?</p>}
              </div>
              <div className={`composer ${composing ? 'composer-on' : ''}`}>{composing ? 'Hi Lena, I saw Hofmann Labs is growing its ops team. Would a 15 minute chat next week make sense?' : 'Write a message…'}</div>
              <div className="composer-foot"><span className={`send ${composing ? 'send-on' : ''}`}>Send</span></div>
            </div>
          </div>
        </section>

        <div className="dock glass-surface">
          <span className="dock-app sheet-icon">X</span>
          <span className="dock-app web-icon" />
          <Marble size={52} theme={pet} />
        </div>

        <Overlay view={view} pet={pet} width={W} height={H} menuBar={MENU} send={send} onWatch={onWatch} />
      </div>

      <div className="controls">
        <button type="button" className="ctl ctl-primary" onClick={onRestart}>Play demo</button>
        {PREVIEWS.map((p) => (
          <button key={p.label} type="button" className={`ctl ${p.view.phase === view.phase ? 'ctl-on' : ''}`} onClick={() => onPreview(p.view)}>{p.label}</button>
        ))}
        <span className="ctl-sep" />
        <button type="button" className={`ctl ${pet === 'felix' ? 'ctl-on' : ''}`} onClick={() => onPet('felix')}>Felix</button>
        <button type="button" className={`ctl ${pet === 'marble-cat' ? 'ctl-on' : ''}`} onClick={() => onPet('marble-cat')}>Marble cat</button>
        <span className="source">{source === 'brain' ? 'Live brain' : 'Scripted demo'}</span>
      </div>
    </div>
  );
}

function Lights() {
  return <span className="lights" aria-hidden="true"><i /><i /><i /></span>;
}
