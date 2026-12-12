// T0021: the notch's fun KPIs.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { ago, duration, kpis } from '../src/shared/kpis.ts';

const stats = (secondsSaved, runs = 1, rowsDone = 8) => ({ runs, rowsDone, secondsSaved, since: 0 });

describe('kpis', () => {
  it('formats durations', () => {
    assert.equal(duration(0), '0 min');
    assert.equal(duration(47 * 60), '47 min');
    assert.equal(duration(72 * 60), '1 h 12 min');
    assert.equal(duration(3 * 3600), '3 h');
  });

  it('shows nothing before the first run', () => {
    assert.deepEqual(kpis(undefined), []);
    assert.deepEqual(kpis(stats(0, 0, 0)), []);
  });

  it('counts coffees and picks the fun tile', () => {
    const [time, coffee, fun] = kpis(stats(47 * 60, 2));
    assert.equal(time.value, '47 min');
    assert.equal(time.label, 'saved in 2 runs');
    assert.equal(coffee.value, '9');
    assert.equal(fun.icon, '📺'); // 47 min = 2 episodes
    assert.equal(fun.value, '2');
    assert.deepEqual(kpis(stats(600))[2], { icon: '✍️', value: '8', label: 'rows, zero typos' }); // under one episode
    assert.equal(kpis(stats(299, 1, 1))[1].label, 'coffees you could have had');
    assert.equal(kpis(stats(299, 1, 1))[1].value, '0');
  });

  it('says how long ago', () => {
    const now = 10 * 86_400_000;
    assert.equal(ago(now - 10_000, now), 'just now');
    assert.equal(ago(now - 5 * 60_000, now), '5 min ago');
    assert.equal(ago(now - 3 * 3_600_000, now), '3 h ago');
    assert.equal(ago(now - 2 * 86_400_000, now), '2 d ago');
  });
});
