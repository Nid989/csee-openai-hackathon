// Fixed states for the stage's preview buttons and for screenshots (npm run shoot).
import { SCENARIO } from '../../shared/scenario.js';
import type { View } from './state';

const steps = [
  { id: 's1', label: 'Copy Name', app: 'sheet' as const }, { id: 's2', label: 'Click Search', app: 'browser' as const },
  { id: 's3', label: 'Pick profile', app: 'browser' as const }, { id: 's4', label: 'Click Message', app: 'browser' as const },
  { id: 's5', label: 'Write message', app: 'browser' as const }, { id: 's6', label: 'Click Send', app: 'browser' as const },
  { id: 's7', label: 'Type in Status', app: 'sheet' as const },
];
const run = { id: 'preview', total: 7, parked: 0, steps };
const sent = ['Mia Schulz', 'Tom Becker'];
// Learning Mode (T0016): 4 min 12 s in, 23 steps; grey placeholder frames for the review card.
const learning = { since: Date.now() - 252_000, steps: 23, paused: false };
const frame = (n: number) => `data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='160' height='100'><rect width='160' height='100' fill='#2c2c2e'/><rect x='12' y='14' width='136' height='10' rx='3' fill='#48484a'/><rect x='12' y='34' width='90' height='8' rx='3' fill='#3a3a3c'/><text x='140' y='88' fill='#8e8e93' font-family='sans-serif' font-size='18' text-anchor='end'>${n}</text></svg>`)}`;
export const PREVIEWS: { label: string; view: View }[] = [
  { label: 'Watching', view: { phase: 'watching' } },
  { label: 'Learning', view: { phase: 'watching', learning } },
  { label: 'Learning paused', view: { phase: 'watching', learning: { ...learning, paused: true } } },
  { label: 'Offer', view: { phase: 'offer', suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8,
    steps: [{ label: 'Copy Name', app: 'sheet' }, { label: 'Paste', app: 'browser' }, { label: 'Send', app: 'browser' }],
    estimate: { byHandMin: 12, petMin: 1 } } } },
  { label: 'Preparing', view: { phase: 'offer', preparing: true, suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8 } } },
  { label: 'Preflight', view: { phase: 'preflight', preflight: { runId: 'preview', draftVersion: 1, drafts: SCENARIO.drafts, flagged: SCENARIO.flagged } } },
  { label: 'Working', view: { phase: 'working', sent, run: { ...run, done: 2, label: 'Copy Name · Lena Fischer', stepId: 's1', target: { fx: 0.12, fy: 0.30 } } } },
  { label: 'Parked', view: { phase: 'working', sent, run: { ...run, done: 2, parked: 1, label: 'Click Message · Tom Becker', stepId: 's4', target: { fx: 0.80, fy: 0.68 } },
    question: { id: 'preview', rowId: SCENARIO.park.rowId, prompt: SCENARIO.park.prompt, options: SCENARIO.park.options } } },
  { label: 'Rule', view: { phase: 'working', sent, run: { ...run, done: 3, label: 'Click Send · Jan Weber', stepId: 's6', target: { fx: 0.96, fy: 0.74 } }, rule: { id: 'preview', text: SCENARIO.park.rule } } },
  { label: 'Paused', view: { phase: 'paused', sent, run: { ...run, done: 4, label: 'Write message · Paul Wagner', stepId: 's5', target: { fx: 0.80, fy: 0.68 } } } },
  { label: 'Done', view: { phase: 'done', did: ['Copy name', 'Search', 'Pick profile', 'Write message', 'Send', 'Mark Status'], sent: SCENARIO.drafts.map((d) => d.name).filter((n) => n !== 'Ben Hoffmann'), result: { runId: 'preview', verified: 7, failed: 0, skipped: 1, handedBack: 0, canSave: true } } },
  { label: 'Review', view: { phase: 'watching', review: [{ id: 'preview', name: 'Message a lead', summary: 'Copied {Name}, searched it, sent greeting', count: 5, totalS: 720, offeredLive: false }] } },
  { label: 'Review frames', view: { phase: 'watching', review: [{ id: 'preview', name: 'Message a lead', summary: 'Copied {Name}, searched it, sent greeting', count: 5, totalS: 720, offeredLive: false, frames: [1, 2, 3, 4, 5, 6].map(frame) }] } },
  { label: 'Not now', view: { phase: 'muted' } },
  { label: 'Off', view: { phase: 'off' } },
  { label: 'Settings', view: { phase: 'watching', settingsOpen: true } }, // T0020
];
