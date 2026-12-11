// Fixed states for the stage's preview buttons and for screenshots (npm run shoot).
import type { View } from './state';

const run = { id: 'preview', total: 24 };
export const PREVIEWS: { label: string; view: View }[] = [
  { label: 'Watching', view: { phase: 'watching' } },
  { label: 'Offer', view: { phase: 'offer', suggestion: { id: 'preview', steps: ['Copy name', 'Paste in DM', 'Send'], remaining: 24 } } },
  { label: 'Working', view: { phase: 'working', run: { ...run, done: 1, label: 'Copying name', target: { fx: 0.12, fy: 0.30 } } } },
  { label: 'Ask', view: { phase: 'ask', run: { ...run, done: 1, label: 'Ready to send', target: { fx: 0.96, fy: 0.74 } }, question: { id: 'preview', remaining: 23 } } },
  { label: 'Done', view: { phase: 'done', result: { verified: 24, failed: 0, skipped: 0 } } },
  { label: 'Not now', view: { phase: 'muted' } },
  { label: 'Off', view: { phase: 'off' } },
];

