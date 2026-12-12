// T0020: the tray menu and the notch panel are both built from SETTINGS.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { SETTINGS, trayItems } from '../src/shared/settings.ts';

const state = { watching: true, pet: 'pip', detailed: false };

describe('settings registry', () => {
  it('has unique ids', () => {
    const ids = SETTINGS.map((s) => s.id);
    assert.equal(new Set(ids).size, ids.length);
  });

  it('puts every setting and every pet in the tray menu, in order', () => {
    const labels = trayItems(state, { toggle() {}, choose() {}, action() {} }).filter((i) => i.label).map((i) => i.label);
    assert.deepEqual(labels, ['Learning Mode', 'Felix', 'Pip', 'Clippy', 'Detailed cards', 'Review routines', 'Restart demo', 'Quit Pet']);
  });

  it('reflects the state and routes clicks', () => {
    const calls = [];
    const items = trayItems(state, { toggle: (...a) => calls.push(['toggle', ...a]), choose: (...a) => calls.push(['choose', ...a]), action: (...a) => calls.push(['action', ...a]) });
    const by = (l) => items.find((i) => i.label === l);
    assert.equal(by('Learning Mode').checked, true);
    assert.equal(by('Pip').checked, true);
    assert.equal(by('Felix').checked, false);
    by('Learning Mode').click(); by('Clippy').click(); by('Detailed cards').click(); by('Quit Pet').click();
    assert.deepEqual(calls, [['toggle', 'watching', false], ['choose', 'pet', 'clippy'], ['toggle', 'detailed', true], ['action', 'quit']]);
  });

  it('disables Review routines while Learning Mode is off', () => {
    const items = trayItems({ ...state, watching: false }, { toggle() {}, choose() {}, action() {} });
    assert.equal(items.find((i) => i.label === 'Review routines').enabled, false);
  });
});
