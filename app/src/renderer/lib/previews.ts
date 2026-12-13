// Fixed states for screenshots (npm run shoot) and ?preview=<name>.
import { CRM_SCENARIO, SCENARIO } from '../../shared/scenario.js'; // T0027: CRM_SCENARIO
import type { Candidate, Forecast, Home } from '../../shared/protocol';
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
const learning = { since: Date.now() - 252_000, steps: 23 };
const frame = (n: number) => `data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='160' height='100'><rect width='160' height='100' fill='#2c2c2e'/><rect x='12' y='14' width='136' height='10' rx='3' fill='#48484a'/><rect x='12' y='34' width='90' height='8' rx='3' fill='#3a3a3c'/><text x='140' y='88' fill='#8e8e93' font-family='sans-serif' font-size='18' text-anchor='end'>${n}</text></svg>`)}`;
// T0021: the notch home with numbers, as the demo engine fakes it.
const home: Home = {
  stats: { runs: 3, rowsDone: 21, secondsSaved: 47 * 60, since: Date.now() - 3 * 86_400_000 },
  routines: [
    { id: 'message-a-lead', name: 'Message a lead', whenToUse: 'A lead in the sheet has no Status yet: search them, send the greeting, mark Sent', version: 2, steps: 7, apps: ['spreadsheet', 'browser'], savedAt: Date.now() - 2 * 86_400_000 },
    { id: 'post-an-idea', name: 'Post an idea', whenToUse: 'A note in Post ideas is not marked ✅: post it and tick it off', version: 1, steps: 5, apps: ['spreadsheet', 'browser'], savedAt: Date.now() - 3 * 3_600_000 },
  ],
  allowlist: { apps: { chrome: true, excel: true, notes: false }, origins: ['http://127.0.0.1:8790', 'https://www.linkedin.com'], workbooks: ['leads.xlsx', 'leads-fresh-reordered.xlsx', 'notes:Post ideas'] },
  recording: { on: true, since: Date.now() - 42_000, count: 17 },
};
// T0030: an applicant of demo/hr, as brain/forecast_live.py sends it
const forecast: Forecast = {
  caseId: 'A13', name: 'Simon Falk', status: 'ready', situation: 'Applies for Data Engineer; CV does not show the experience', opening: 'Simon’s CV shows no production work yet.', offer: 'Shall I take care of the rest?', did: ['Open the CV'], more: '', note: '', ask: null, target: null,
  steps: [
    { action: 'open_role', label: 'Check the role facts', detail: 'Compare Simon’s CV with Python, SQL and production pipelines', app: 'sheet', needsOk: false, seen: 3, of: 3 },
    { action: 'add_to_tracker', label: 'Add to the applicant sheet', detail: 'New, CV shows no production work', app: 'sheet', needsOk: false, seen: 3, of: 3 },
  ],
};
// A reply that waits for the one OK: CV checks, a step that sends, the text word for word, screenshots of two steps
const answer: Forecast = {
  caseId: 'A07', name: 'Robert Lang', status: 'ready', situation: 'Applies for Data Engineer; the CV fits', opening: 'Robert’s CV lists Airflow, dbt, Python and SQL.', offer: 'Shall I suggest some times?', did: ['Open the CV'], more: 'After that I’m not sure yet', note: '', ask: null, target: null, planId: 'preview',
  checks: [
    { need: 'Python', status: 'met', evidence: 'Python (5 years), Airflow, dbt' },
    { need: 'SQL', status: 'met', evidence: 'SQL, BigQuery, Postgres' },
    { need: 'pipelines in production', status: 'unclear', evidence: 'Built data pipelines for the reporting team' },
  ],
  steps: [
    { action: 'open_role', label: 'Check the role facts', detail: 'Compare Robert’s CV with the must-haves', app: 'sheet', needsOk: false, seen: 4, of: 5 },
    { action: 'check_calendar', label: 'Check the calendar', detail: 'Find two free slots next week', app: 'calendar', needsOk: false, seen: 4, of: 5 },
    { action: 'reply_email', label: 'Reply by email', detail: 'Suggest Tuesday 10:00 or Wednesday 14:00', app: 'mail', needsOk: true, seen: 4, of: 5 },
    { action: 'update_tracker', label: 'Update the applicant sheet', detail: 'Interview suggested', app: 'sheet', needsOk: false, seen: 5, of: 5 },
  ],
  sends: [{ action: 'reply_email', label: 'Reply by email', text: 'Hi Robert,\n\nthank you for your application as Data Engineer. Your work with Airflow and dbt fits what we are looking for. Would Tuesday at 10:00 or Wednesday at 14:00 suit you for a first call of 30 minutes?\n\nBest regards\nLea' }],
  frames: [frame(2), '', frame(4), ''],
};
const applicants = ['Nina Vogel', 'Omar Haddad', 'Ben Krüger', 'Carla Sommer', 'David Petrov', 'Elif Aydin', 'Farid Nasser', 'Greta Lindqvist'].map((name, i) => ({ caseId: `E0${i + 1}`, name, days: 0, role: 'Data Engineer' }));

// T0031: the recorded CRM workflow (use cases/crm/workflow/steps, cut from the cua-driver video), loaded from disk next to dist/
const recorded = { steps: [{ label: "Copy company name", app: 'browser' as const }, { label: "Copy the city", app: 'browser' as const }, { label: "Copy the industry", app: 'browser' as const }, { label: "Copy the domain", app: 'browser' as const }, { label: "Copy the headcount", app: 'browser' as const }, { label: "Copy the phone", app: 'browser' as const }, { label: "Save the company", app: 'browser' as const }, { label: "Copy contact name", app: 'browser' as const }, { label: "Copy the e-mail", app: 'browser' as const }, { label: "Copy the job title", app: 'browser' as const }, { label: "Save the contacts", app: 'browser' as const }],
  frames: ["01.jpg", "02.jpg", "03.jpg", "04.jpg", "05.jpg", "06.jpg", "07.jpg", "08.jpg", "09.jpg", "10.jpg", "11.jpg"].map((f) => `../../../use%20cases/crm/workflow/steps/${f}`) };

// T0035: unsure which process it is (the stored workflows of recipes/workflows, as workflow_watch.py names them)
const candidates: Candidate[] = [
  { key: 'invoice_to_erp', name: 'Invoice into the ERP', p: 0.54, apps: ['pdf', 'browser'] },
  { key: 'credit_note_to_erp', name: 'Credit note into the ERP', p: 0.22, apps: ['pdf', 'browser'] },
]; // at most 2 (+ the search, "Other"), as the brain sends them

export const PREVIEWS: { label: string; view: View }[] = [
  { label: 'Watching', view: { phase: 'watching' } },
  { label: 'Studying', view: { phase: 'watching', learning, front: { name: 'Browser' } } }, // popped out: glasses, book, the app in front
  { label: 'Learning', view: { phase: 'watching', learning } },
  { label: 'Offer', view: { phase: 'offer', suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8,
    steps: [{ label: 'Copy Name', app: 'sheet' }, { label: 'Paste', app: 'browser' }, { label: 'Send', app: 'browser' }],
    estimate: { byHandMin: 12, petMin: 1 } } } },
  // T0027: Leads → CRM offer and its field-table preflight
  { label: 'Offer CRM', view: { phase: 'offer', suggestion: { id: 'preview', message: CRM_SCENARIO.message, eligible: 7, workflowName: CRM_SCENARIO.workflowName, workflowKey: CRM_SCENARIO.workflowKey,
    steps: [{ label: 'Copy Name', app: 'sheet' }, { label: 'Open the CRM', app: 'browser' }, { label: 'Fill form', app: 'browser' }, { label: 'Save contact', app: 'browser' }, { label: 'Mark Added', app: 'sheet' }], // T0031: more steps, the strip scrolls
    estimate: { byHandMin: 10, petMin: 1 }, canSteer: true } } }, // the steer field
  { label: 'Offer recorded', view: { phase: 'offer', suggestion: { id: 'preview', message: 'You built 2 CRM records from 4 sources. Do the next account?', eligible: 3, workflowName: 'Sources → CRM',
    ...recorded, estimate: { byHandMin: 10, petMin: 1 } } } }, // T0031
  // A workflow with no agent: recognised, "I can't do this one yet", Show me once instead of Do for me
  { label: 'Offer learn', view: { phase: 'offer', suggestion: { id: 'preview', message: "This looks like: Credit note into the ERP. I can't do this one yet.", eligible: 1,
    workflowName: 'Credit note into the ERP', workflowKey: 'credit_note_to_erp', learnOnly: true,
    steps: [{ label: 'Open the credit note', app: 'sheet' }, { label: 'Open the ERP', app: 'browser' }, { label: 'Fill form', app: 'browser' }, { label: 'Book', app: 'browser' }] } } },
  { label: 'Maybe', view: { phase: 'watching', learning, candidates } }, // T0035
  { label: 'Maybe open', view: { phase: 'watching', learning, candidates, maybeOpen: true } },
  { label: 'Maybe search', view: { phase: 'watching', learning, candidates, searchText: 'add a new lead to the crm', search: { query: 'add a new lead to the crm', hits: [
    { key: 'lead_to_crm', name: 'Lead into the CRM', p: 0.92, apps: ['sheet', 'browser'] },
    { key: 'add-a-contact', name: 'Add a contact', p: 0.61, apps: ['sheet', 'browser'] },
  ] } } },
  { label: 'Maybe nothing', view: { phase: 'watching', learning, candidates, searchText: 'refund a double payment', search: { query: 'refund a double payment', hits: [] } } },
  { label: 'Preflight CRM', view: { phase: 'preflight', preflight: { runId: 'preview', draftVersion: 1, drafts: CRM_SCENARIO.drafts, flagged: CRM_SCENARIO.flagged } } },
  { label: 'Preparing', view: { phase: 'offer', preparing: true, suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8 } } },
  { label: 'Agent starting', view: { phase: 'offer', preparing: true, suggestion: { id: 'rc-preview', message: 'This looks like: Invoice into the ERP. Step 2 of 5. Shall I finish it?', eligible: 1, workflowName: 'Invoices → ERP',
    steps: [{ label: 'Open the invoice PDF', app: 'pdf' }, { label: 'Fill the invoice form', app: 'browser' }, { label: 'Book it', app: 'browser' }] } } }, // takeover starting: Stop cancels it
  { label: 'Preflight', view: { phase: 'preflight', preflight: { runId: 'preview', draftVersion: 1, drafts: SCENARIO.drafts, flagged: SCENARIO.flagged } } },
  { label: 'Working', view: { phase: 'working', sent, run: { ...run, done: 2, label: 'Copy Name · Lena Fischer', stepId: 's1', target: { fx: 0.12, fy: 0.30 } } } },
  { label: 'Agent', view: { phase: 'working', sent, run: { ...run, id: 'rc-run-preview', done: 2, label: 'Copy Name · Lena Fischer', stepId: 's1', target: { fx: 0.12, fy: 0.30 } } } }, // takeover: Stop · Esc, no Pause
  { label: 'Parked', view: { phase: 'working', sent, run: { ...run, done: 2, parked: 1, label: 'Click Message · Tom Becker', stepId: 's4', target: { fx: 0.80, fy: 0.68 } },
    question: { id: 'preview', rowId: SCENARIO.park.rowId, prompt: SCENARIO.park.prompt, options: SCENARIO.park.options } } },
  { label: 'Rule', view: { phase: 'working', sent, run: { ...run, done: 3, label: 'Click Send · Jan Weber', stepId: 's6', target: { fx: 0.96, fy: 0.74 } }, rule: { id: 'preview', text: SCENARIO.park.rule } } },
  { label: 'Paused', view: { phase: 'paused', sent, run: { ...run, done: 4, label: 'Write message · Paul Wagner', stepId: 's5', target: { fx: 0.80, fy: 0.68 } } } },
  { label: 'Done', view: { phase: 'done', suggestion: { id: 'preview', message: SCENARIO.message, eligible: 8, steps: [{ label: 'Copy Name', app: 'sheet' }, { label: 'Paste', app: 'browser' }, { label: 'Send', app: 'browser' }], estimate: { byHandMin: 12, petMin: 1 } }, did: ['Copy name', 'Search', 'Pick profile', 'Write message', 'Send', 'Mark Status'], sent: SCENARIO.drafts.map((d) => d.name).filter((n) => n !== 'Ben Hoffmann'), result: { runId: 'preview', verified: 7, failed: 0, skipped: 1, handedBack: 0, canSave: true } } },
  { label: 'Review', view: { phase: 'watching', review: [{ id: 'preview', name: 'Message a lead', summary: 'Copied {Name}, searched it, sent greeting', count: 5, totalS: 720, offeredLive: false }] } },
  { label: 'Review frames', view: { phase: 'watching', review: [{ id: 'preview', name: 'Message a lead', summary: 'Copied {Name}, searched it, sent greeting', count: 5, totalS: 720, offeredLive: false, frames: [1, 2, 3, 4, 5, 6].map(frame) }] } },
  { label: 'Not now', view: { phase: 'muted' } },
  { label: 'Off', view: { phase: 'off' } },
  { label: 'Hover', view: { phase: 'off', peek: true } }, // T0032: idle island hovered
  { label: 'Nudge', view: { phase: 'off', nudge: true } }, // asleep in the notch, it wakes and points at it
  { label: 'Settings', view: { phase: 'off', settingsOpen: true, home: { ...home, stats: { runs: 0, rowsDone: 0, secondsSaved: 0, since: 0 }, recording: { on: false } } } }, // T0020
  { label: 'Settings start', view: { phase: 'watching', learning, settingsOpen: true, home } }, // T0021: notch tabs
  { label: 'Settings apps', view: { phase: 'watching', settingsOpen: true, settingsTab: 'apps', home } },
  { label: 'Settings routines', view: { phase: 'watching', settingsOpen: true, settingsTab: 'routines', home } },
  { label: 'Settings grouped', view: { phase: 'watching', settingsOpen: true, settingsTab: 'routines', home: { ...home, routines: [ // T0027
    { ...home.routines[0], workflowKey: 'sheet|network|click:send', workflowName: 'Leads → network' },
    { id: 'add-a-contact', name: 'Add a contact', whenToUse: 'A lead has no CRM entry yet: fill the contact form, mark Added', version: 1, steps: 6, apps: ['spreadsheet', 'browser'], savedAt: Date.now() - 3_600_000, workflowKey: 'sheet|crm|click:save-contact', workflowName: 'Leads → CRM' },
  ] } } },
  { label: 'Settings settings', view: { phase: 'watching', settingsOpen: true, settingsTab: 'settings', home } },
  { label: 'Forecast', view: { phase: 'watching', learning, forecast } }, // T0030
  { label: 'Forecast-cv', view: { phase: 'watching', learning, forecast: { ...forecast, checks: [
    { need: 'Python', status: 'missing', evidence: '' },
    { need: 'SQL', status: 'unclear', evidence: 'SQL: beginner course' },
    { need: 'pipelines in production', status: 'missing', evidence: 'No production work listed.' },
  ] } } },
  { label: 'New people', view: { phase: 'watching', learning, due: [{ caseId: 'E01', name: 'Nina Vogel', days: 0, role: 'Data Engineer' }, { caseId: 'E02', name: 'Omar Haddad', days: 0, role: 'Account Executive' }],
    pattern: { count: 2, again: false, action: 'send_connection', steps: ['Search on LinkedIn', 'Open the LinkedIn profile', 'Send a connection request'] } } },
  { label: 'Excel-ask', view: { phase: 'watching', learning, forecast: { caseId: 'new:x', name: '', batch: true, status: 'ask', situation: '', opening: 'Shall I update your Excel sheet?', offer: 'It changed on the site, not in Excel yet', did: [], steps: [], more: '', note: '', target: null,
    ask: { id: 'a', text: 'Nina Vogel: Contacted', yes: 'Yes, update it', no: 'Not now' } } } },
  { label: 'New-ask', view: { phase: 'watching', learning, forecast: { caseId: 'new:E01', name: '', batch: true, status: 'ask', situation: '', opening: 'This is what I would send. OK?', offer: 'First contact, from your Excel list', did: [], steps: [], more: '', note: '', target: null,
    ask: { id: 'a', text: '', items: [
      { action: 'reply_linkedin', label: 'Nina Vogel · LinkedIn', text: 'Hi Nina, I’m looking for a Data Engineer for our team in Munich, three days remote. Your pipeline work at Kranich caught my eye. Open to a short chat? Lea' },
      { action: 'reply_email', label: 'Omar Haddad · Email', text: 'Hi Omar, we’re hiring an Account Executive in Munich or Berlin. Would you be open to a short chat about it? Lea' }] } } } },
  // a routine Marble knows but cannot do (no action): the steps and who is left; "for 0 people" must never show
  { label: 'Pattern-like', view: { phase: 'watching', learning, due: applicants,
    pattern: { count: 1, again: false, action: '', like: 'Jonas Weber', now: 'Nina Vogel', steps: ['Copy Name from Excel', 'Search on LinkedIn', 'Open the LinkedIn profile', 'Reply on LinkedIn', 'Reply by email'], frames: [frame(1), frame(2), '', frame(4), ''] } } },
  { label: 'Pattern-count', view: { phase: 'watching', learning, due: applicants.slice(0, 2),
    pattern: { count: 0, again: false, action: '', steps: ['Search on LinkedIn', 'Open the LinkedIn profile', 'Reply on LinkedIn', 'Reply by email'] } } },
  { label: 'Forecast-send', view: { phase: 'watching', learning, forecast: answer } },
  { label: 'Forecast-thinking', view: { phase: 'watching', learning, forecast: { ...answer, status: 'thinking', sends: [] } } },
  { label: 'Forecast-preview', view: { phase: 'watching', learning, forecast: { ...answer, status: 'acting', did: ['Open the CV', 'Check the role facts', 'Check the calendar'], steps: answer.steps.slice(2), preview: answer.sends![0], target: { fx: 0.6, fy: 0.55 } } } },
  { label: 'Forecast-done', view: { phase: 'watching', learning, forecast: { ...answer, status: 'finished', did: answer.steps.map((s) => s.label), steps: [], sends: [], more: '' } } },
  { label: 'Forecast-chat', view: { phase: 'watching', learning, forecast: { ...answer, status: 'finished', scope: 'conversation', did: answer.steps.map((s) => s.label), steps: [], sends: [], more: '', checks: [], note: 'Robert has not picked a time yet.' } } },
  { label: 'Quiet', view: { phase: 'watching', learning, due: [{ caseId: 'A15', name: 'Malik Osei', days: 8 }, { caseId: 'A14', name: 'Hannah Reuter', days: 6 }] } },
  { label: 'Forecast-acting', view: { phase: 'watching', learning, forecast: { ...forecast, status: 'acting', target: { fx: 0.68, fy: 0.6 } } } },
  { label: 'Forecast-ask', view: { phase: 'watching', learning, forecast: { ...forecast, status: 'ask', steps: [answer.steps[2]], ask: { id: 'a', text: 'Simon Falk applied for Data Engineer, but his CV shows no production work with Python, SQL or pipelines, only a weekend bootcamp. Should we still invite him?' } } } },
];
