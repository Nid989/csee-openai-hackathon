// The scripted demo the fake brain (scripts/fake-brain.mjs) and the in-app fallback both play.
// Plain ESM so Node and Vite can import it. Times in ms. Targets are screen fractions.

export const SCENARIO = {
  offerAfterMs: 3500,
  steps: ['Copy name', 'Paste in DM', 'Send'],
  total: 24,
  firstLead: [
    { label: 'Copying name', target: { fx: 0.12, fy: 0.30 }, ms: 1800 },
    { label: 'Pasting message', target: { fx: 0.80, fy: 0.68 }, ms: 1800 },
    { label: 'Ready to send', target: { fx: 0.96, fy: 0.74 }, ms: 900 },
  ],
  restEveryMs: 160,
  muteMs: 10 * 60 * 1000,
};
