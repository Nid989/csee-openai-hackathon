// Talks to the brain at ws://127.0.0.1:8787/pet. If no brain answers, plays the scripted demo locally
// with the same engine the fake brain uses, so the app always has something to show.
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
  if (m?.type === 'run:question') return { ...m, options: (m.options ?? []).map((o: any) => ({ ...o, evidence: o.evidence ?? [] })) };
  return m;
}

export function connectBrain(onMsg: (m: BrainMsg) => void, onSource: (s: Source) => void, tryBrain: boolean): Brain {
  let ws: WebSocket | null = null;
  let engine: { receive(m: PetMsg): void; start(): void; stop(): void } | null = null;
  let closed = false;

  const startDemo = () => {
    if (closed || engine) return;
    engine = createEngine({ send: (m: BrainMsg) => onMsg(m) });
    onSource('demo');
    engine!.start();
  };

  if (tryBrain) {
    ws = new WebSocket(URL);
    const fallback = setTimeout(() => { ws?.close(); startDemo(); }, 900);
    ws.onopen = () => { clearTimeout(fallback); onSource('brain'); };
    ws.onmessage = (e) => { try { onMsg(normalize(JSON.parse(String(e.data)))); } catch { /* ignore malformed frames */ } };
    ws.onerror = () => { clearTimeout(fallback); startDemo(); };
    ws.onclose = () => { if (!closed && !engine) startDemo(); };
  } else {
    startDemo();
  }

  return {
    send(msg) {
      if (engine) engine.receive(msg);
      else if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
    },
    restart() {
      if (!engine) return;
      engine.stop();
      engine.start();
    },
    close() { closed = true; engine?.stop(); ws?.close(); },
  };
}
