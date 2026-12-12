// Talks to the brain at ws://127.0.0.1:8787/pet and reconnects until it answers. Stage mode and ?brain=off
// play the scripted demo locally with the same engine the fake brain uses.
import type { BrainMsg, PetMsg } from '../../shared/protocol';
import { createEngine } from '../../shared/engine.js';

export type Source = 'brain' | 'demo';
export interface Brain { send(msg: PetMsg): void; restart(): void; close(): void }

const token = new URLSearchParams(location.search).get('token');
const URL = `ws://127.0.0.1:8787/pet${token ? `?token=${encodeURIComponent(token)}` : ''}`;

/** Default every list a card maps over, so a partial frame from a live brain can never blank the overlay. */
function normalize(m: any): BrainMsg {
  if (!m || typeof m.type !== 'string') throw new Error('bad frame');
  if (m.type === 'run:progress') return { ...m, label: m.label ?? '', parked: m.parked ?? 0 };
  if (m?.type === 'run:preflight') return { ...m, drafts: m.drafts ?? [], flagged: m.flagged ?? [] };
  if (m.type === 'home:state') return {
    ...m,
    stats: { runs: 0, rowsDone: 0, secondsSaved: 0, since: 0, ...m.stats },
    routines: m.routines ?? [],
    allowlist: { ...m.allowlist, apps: { chrome: true, excel: true, notes: true, ...m.allowlist?.apps }, origins: m.allowlist?.origins ?? [], workbooks: m.allowlist?.workbooks ?? [] },
    recording: m.recording ?? { on: false },
  };
  if (m.type === 'forecast:state') return { ...m, did: m.did ?? [], steps: m.steps ?? [], ask: m.ask ?? null, target: m.target ?? null, checks: m.checks ?? [] };
  if (m.type === 'forecast:due') return { ...m, people: m.people ?? [] };
  if (m?.type === 'run:question') return { ...m, options: (m.options ?? []).map((o: any) => ({ ...o, evidence: o.evidence ?? [] })) };
  return m;
}

export function connectBrain(onMsg: (m: BrainMsg) => void, onSource: (s: Source) => void, tryBrain: boolean): Brain {
  let ws: WebSocket | null = null;
  let engine: { receive(m: PetMsg): void; start(): void; stop(): void } | null = null;
  let closed = false;
  let desiredWatching = true;

  const startDemo = () => {
    if (closed || engine) return;
    engine = createEngine({ send: (m: BrainMsg) => onMsg(m) });
    onSource('demo');
    engine!.start();
  };

  // Overlay with a brain: never fall back to the scripted demo (the jury would see fake sends).
  // Reconnect every second instead, and keep Assist me running as soon as the brain answers.
  const open = () => {
    if (closed) return;
    ws = new WebSocket(URL);
    ws.onopen = () => { onSource('brain'); ws!.send(JSON.stringify({ type: 'watch:toggle', watching: desiredWatching })); };
    ws.onmessage = (e) => {
      try {
        const msg = normalize(JSON.parse(String(e.data)));
        if (msg.type === 'watch:state' && !msg.watching && desiredWatching) {
          ws!.send(JSON.stringify({ type: 'watch:toggle', watching: true }));
          return;
        }
        onMsg(msg);
      } catch { /* ignore malformed frames */ }
    };
    ws.onclose = () => { if (!closed) setTimeout(open, 1000); };
  };
  if (tryBrain) open();
  else startDemo();

  return {
    send(msg) {
      if (msg.type === 'watch:toggle') desiredWatching = msg.watching;
      if (engine) engine.receive(msg);
      else if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
    },
    restart() {
      if (!engine) { if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'demo:restart' })); return; }
      engine.stop();
      engine.start();
    },
    close() { closed = true; engine?.stop(); ws?.close(); },
  };
}
