// Fixed states for the stage's preview buttons and for screenshots (npm run shoot).
import { SCENARIO } from '../../shared/scenario.js';
import type { View } from './state';

const run = { id: 'preview', total: 7, parked: 0 };
const sent = ['Mia Schulz', 'Tom Becker'];
export const PREVIEWS: { label: string; view: View }[] = [
  { label: 'Watching', view: { phase: 'watching' } },
  { label: 'Offer', view: { phase: 'offer', suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8,
    steps: [{ label: 'Copy Name', app: 'sheet' }, { label: 'Paste', app: 'browser' }, { label: 'Send', app: 'browser' }],
    estimate: { byHandMin: 12, petMin: 1 } } } },
  { label: 'Preparing', view: { phase: 'offer', preparing: true, suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8 } } },
  { label: 'Preflight', view: { phase: 'preflight', preflight: { runId: 'preview', draftVersion: 1, drafts: SCENARIO.drafts, flagged: SCENARIO.flagged } } },
  { label: 'Working', view: { phase: 'working', sent, run: { ...run, done: 2, label: 'Copy name · Lena Fischer', target: { fx: 0.12, fy: 0.30 } } } },
  { label: 'Parked', view: { phase: 'working', sent, run: { ...run, done: 2, parked: 1, label: 'Message · Tom Becker', target: { fx: 0.80, fy: 0.68 } },
    question: { id: 'preview', rowId: SCENARIO.park.rowId, prompt: SCENARIO.park.prompt, options: SCENARIO.park.options } } },
  { label: 'Rule', view: { phase: 'working', sent, run: { ...run, done: 3, label: 'Send · Jan Weber', target: { fx: 0.96, fy: 0.74 } }, rule: { id: 'preview', text: SCENARIO.park.rule } } },
  { label: 'Paused', view: { phase: 'paused', sent, run: { ...run, done: 4, label: 'Message · Paul Wagner', target: { fx: 0.80, fy: 0.68 } } } },
  { label: 'Done', view: { phase: 'done', did: ['Copy name', 'Search', 'Pick profile', 'Write message', 'Send', 'Mark Status'], sent: SCENARIO.drafts.map((d) => d.name).filter((n) => n !== 'Ben Hoffmann'), result: { runId: 'preview', verified: 7, failed: 0, skipped: 1, handedBack: 0, canSave: true } } },
  { label: 'Review', view: { phase: 'watching', review: [{ id: 'preview', name: 'Message a lead', summary: 'Copied {Name}, searched it, sent greeting', count: 5, totalS: 720, offeredLive: false }] } },
  { label: 'Not now', view: { phase: 'muted' } },
  { label: 'Off', view: { phase: 'off' } },
];
