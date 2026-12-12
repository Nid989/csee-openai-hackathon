// T0027: the pet and the notch show which workflow (offer name, field drafts, routines grouped by workflow).
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { initialView, reduce } from '../src/renderer/lib/state.ts';
import { groupRoutines, withFieldEdits, workflowEnds } from '../src/renderer/lib/workflows.ts';

const suggest = (extra = {}) => ({
  type: 'pet:suggest', suggestionId: 's-1', origin: 'discovery', skillId: null, sopReady: true,
  message: 'You added 2 leads to the CRM. Add the other 7?', eligibleCount: 7, traceId: null,
  choices: ['accept', 'not_now', 'never'], ...extra,
});

const routine = (id, extra = {}) => ({ id, name: id, whenToUse: '', version: 1, steps: 3, apps: ['browser'], savedAt: 0, ...extra });

describe('workflow names in state', () => {
  it('an offer carries workflowName and workflowKey into the view', () => {
    const v = reduce(initialView, suggest({ workflowName: 'Leads → CRM', workflowKey: 'sheet|crm|click:save-contact' }));
    assert.equal(v.phase, 'offer');
    assert.equal(v.suggestion.workflowName, 'Leads → CRM');
    assert.equal(v.suggestion.workflowKey, 'sheet|crm|click:save-contact');
  });

  it('an offer without workflowName behaves as before', () => {
    const v = reduce(initialView, suggest());
    assert.equal(v.phase, 'offer');
    assert.equal(v.suggestion.message, 'You added 2 leads to the CRM. Add the other 7?');
    assert.equal(v.suggestion.eligible, 7);
    assert.equal(v.suggestion.workflowName, undefined);
    assert.equal(v.suggestion.workflowKey, undefined);
  });

  it('preflight drafts keep their fields; text drafts are unchanged', () => {
    const drafts = [
      { rowId: 'r3', name: 'Mia Schulz', text: '', fields: { Name: 'Mia Schulz', Email: 'mia.schulz@northwind.example', Company: 'Northwind' } },
      { rowId: 'r4', name: 'Jan Weber', text: 'Hi Jan' },
    ];
    const v = reduce(initialView, { type: 'run:preflight', runId: 'run-1', draftVersion: 1, drafts, flagged: [] });
    assert.deepEqual(v.preflight.drafts[0].fields, drafts[0].fields);
    assert.equal(v.preflight.drafts[1].text, 'Hi Jan');
    assert.equal('fields' in v.preflight.drafts[1], false);
  });
});

describe('field edits on approve', () => {
  it('applies edits to field drafts only, without touching the originals', () => {
    const drafts = [
      { rowId: 'r3', name: 'Mia', text: '', fields: { Name: 'Mia', Email: 'old@x.example' } },
      { rowId: 'r4', name: 'Jan', text: 'Hi Jan' },
    ];
    const out = withFieldEdits(drafts, { r3: { Email: 'new@x.example' }, r4: { Email: 'ignored' } });
    assert.deepEqual(out[0].fields, { Name: 'Mia', Email: 'new@x.example' });
    assert.equal(out[1], drafts[1]);
    assert.equal(drafts[0].fields.Email, 'old@x.example');
  });
});

describe('workflowEnds', () => {
  it('picks the source icon from the name; the destination is a site', () => {
    assert.deepEqual(workflowEnds('Leads → CRM'), { from: 'sheet', to: 'browser' });
    assert.deepEqual(workflowEnds('Invoices → ERP'), { from: 'pdf', to: 'browser' });
  });
});

describe('groupRoutines', () => {
  it('routines without a key stay one plain list, as before', () => {
    const rs = [routine('a'), routine('b')];
    assert.deepEqual(groupRoutines(rs), [{ key: null, name: null, routines: rs }]);
  });

  it('groups by workflowKey, headed by workflowName, in order of first appearance; keyless first', () => {
    const a1 = routine('a1', { workflowKey: 'crm', workflowName: 'Leads → CRM' });
    const b1 = routine('b1', { workflowKey: 'net', workflowName: 'Leads → network' });
    const plain = routine('p');
    const a2 = routine('a2', { workflowKey: 'crm', workflowName: 'Leads → CRM' });
    const groups = groupRoutines([a1, b1, plain, a2]);
    assert.deepEqual(groups.map((g) => [g.key, g.name, g.routines.map((r) => r.id)]), [
      [null, null, ['p']],
      ['crm', 'Leads → CRM', ['a1', 'a2']],
      ['net', 'Leads → network', ['b1']],
    ]);
  });

  it('a group takes its name from any routine that has one', () => {
    const groups = groupRoutines([routine('x', { workflowKey: 'k' }), routine('y', { workflowKey: 'k', workflowName: 'Invoices → ERP' })]);
    assert.equal(groups[0].name, 'Invoices → ERP');
  });

  it('no routines, no groups', () => {
    assert.deepEqual(groupRoutines([]), []);
  });
});
