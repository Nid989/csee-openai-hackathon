// The scripted demo (PLAN_Reconciled_V2.md §10) that the fake brain and the in-app fallback both play.
// Plain ESM so Node and Vite can import it. Times in ms. Targets are screen fractions.

const LEADS = [
  ['r3', 'Mia Schulz', 'Northwind'], ['r4', 'Jan Weber', 'Kontor AG'], ['r5', 'Tom Becker', 'Brightlane'],
  ['r6', 'Lena Fischer', 'Halden'], ['r7', 'Paul Wagner', 'Orbit Labs'], ['r8', 'Sara Klein', 'Fjord'],
  ['r9', 'Ben Hoffmann', ''], ['r10', 'Nora Wolf', 'Lumen'],
];

export const SCENARIO = {
  offerAfterMs: 3500,
  message: 'You did this for 2 leads. Do the other 8?',
  drafts: LEADS.map(([rowId, name, company]) => ({
    rowId, name, text: `Hi ${name.split(' ')[0]}, great to connect${company ? ` — curious how ${company} handles outreach.` : '.'}`,
  })),
  flagged: [{ rowId: 'r9', issue: 'Row 9 has no company' }],
  // One lead = these cursor stops; each lead ends with a verified send.
  lead: [
    { label: 'Copy name', target: { fx: 0.12, fy: 0.30 }, ms: 700 },
    { label: 'Message', target: { fx: 0.80, fy: 0.68 }, ms: 700 },
    { label: 'Send', target: { fx: 0.96, fy: 0.74 }, ms: 500 },
  ],
  // Jan Weber has two profiles: parked, the run continues; Lena Fischer later uses the learned rule.
  park: {
    rowId: 'r4',
    prompt: 'Which Jan Weber?',
    options: [
      { id: 'p1', label: 'Jan Weber · Kontor AG', evidence: ['company matches'] },
      { id: 'p2', label: 'Jan Weber · Freelance', evidence: [] },
    ],
    rule: 'If several people match, pick the one whose company equals the sheet’s company.',
    autoRowId: 'r6',
  },
  doneHoldMs: 6000,
  muteMs: 10 * 60 * 1000,
};
