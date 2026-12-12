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
    rule: 'Several matches: pick the one at the sheet’s company.',
    autoRowId: 'r6',
  },
  doneHoldMs: 6000,
  muteMs: 10 * 60 * 1000,
};

// T0027: second scenario, "Leads → CRM" (form-fill drafts carry `fields`, `text` stays empty).
// Ben Hoffmann (r9) has no email: flagged and skipped up front.
const crmEmail = (/** @type {string} */ name, /** @type {string} */ company) =>
  company ? `${name.toLowerCase().replace(' ', '.')}@${company.toLowerCase().replace(/\s+/g, '')}.example` : '';

export const CRM_SCENARIO = { // T0027
  workflowName: 'Leads → CRM',
  workflowKey: 'sheet|crm|click:save-contact',
  offerAfterMs: 3500,
  message: 'You added 2 leads to the CRM. Add the other 7?',
  drafts: LEADS.map(([rowId, name, company]) => ({
    rowId, name, text: '',
    fields: { Name: name, Email: crmEmail(name, company), Company: company },
  })),
  flagged: [{ rowId: 'r9', issue: 'Row 9 has no email' }],
  lead: [
    { label: 'Copy name', target: { fx: 0.12, fy: 0.30 }, ms: 700 },
    { label: 'Fill form', target: { fx: 0.80, fy: 0.62 }, ms: 700 },
    { label: 'Save contact', target: { fx: 0.92, fy: 0.80 }, ms: 500 },
  ],
  park: {
    rowId: 'r4',
    prompt: 'Jan Weber is already in the CRM. Update or skip?',
    options: [
      { id: 'p1', label: 'Update contact', evidence: ['same email'] },
      { id: 'p2', label: 'Skip', evidence: [] },
    ],
    rule: 'Contact already in the CRM: update it.',
    autoRowId: 'r6',
  },
  doneHoldMs: 6000,
  muteMs: 10 * 60 * 1000,
};

export const SCENARIOS = { outreach: SCENARIO, crm: CRM_SCENARIO }; // T0027
