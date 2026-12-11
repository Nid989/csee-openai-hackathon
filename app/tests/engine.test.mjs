import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { createEngine } from '../src/shared/engine.js';
import { SCENARIO } from '../src/shared/scenario.js';

function createFakeTimers(initialNow = 1_000_000) {
  let time = initialNow;
  let nextId = 1;
  /** @type {Map<number, { at: number, fn: () => void }>} */
  const pending = new Map();

  const setTimeout = (fn, ms = 0) => {
    const id = nextId++;
    pending.set(id, { at: time + ms, fn });
    return id;
  };

  const clearTimeout = (id) => {
    pending.delete(id);
  };

  const now = () => time;

  const advance = (ms) => {
    const target = time + ms;
    while (true) {
      let earliestId = null;
      let earliestTask = null;
      for (const [id, task] of pending.entries()) {
        if (task.at <= target && (!earliestTask || task.at < earliestTask.at)) {
          earliestId = id;
          earliestTask = task;
        }
      }
      if (!earliestTask || earliestId === null) break;
      pending.delete(earliestId);
      time = earliestTask.at;
      earliestTask.fn();
    }
    time = target;
  };

  return { setTimeout, clearTimeout, now, advance, pendingCount: () => pending.size };
}

function setup(initialNow = 1_000_000) {
  const timers = createFakeTimers(initialNow);
  /** @type {any[]} */
  const sent = [];
  const engine = createEngine({
    send: (msg) => sent.push(msg),
    setTimeout: timers.setTimeout,
    clearTimeout: timers.clearTimeout,
    now: timers.now,
  });
  return { engine, sent, timers };
}

describe('createEngine', () => {
  it('starts watching, offers after offerAfterMs, and handles watch:toggle', () => {
    const { engine, sent, timers } = setup();

    engine.start();
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);

    timers.advance(SCENARIO.offerAfterMs - 1);
    assert.equal(sent.length, 0);

    timers.advance(1);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');
    assert.equal(typeof sent[0].suggestionId, 'string');
    assert.equal(sent[0].traceId, null);
    assert.deepEqual(sent[0].steps, SCENARIO.steps);
    assert.equal(sent[0].remaining, SCENARIO.total);

    sent.length = 0;
    engine.receive({ type: 'watch:toggle', watching: false });
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: false }]);
    assert.equal(timers.pendingCount(), 0);

    timers.advance(SCENARIO.offerAfterMs * 2);
    assert.equal(sent.length, 0);

    engine.receive({ type: 'watch:toggle', watching: true });
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
    timers.advance(SCENARIO.offerAfterMs);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');
  });

  it('walks take_over -> firstLead -> question -> approve -> done -> watching -> re-offer', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;

    engine.receive({ type: 'pet:shown', suggestionId: suggest.suggestionId, traceId: null });
    assert.equal(sent.length, 0);

    engine.receive({
      type: 'pet:choice',
      suggestionId: suggest.suggestionId,
      traceId: null,
      choice: 'take_over',
    });

    const leadMs = SCENARIO.firstLead.reduce((sum, item) => sum + item.ms, 0);
    timers.advance(leadMs);

    const progressMsgs = sent.filter((m) => m.type === 'run:progress');
    assert.equal(progressMsgs.length, SCENARIO.firstLead.length);
    const runId = progressMsgs[0].runId;
    assert.equal(typeof runId, 'string');

    SCENARIO.firstLead.forEach((entry, i) => {
      assert.deepEqual(progressMsgs[i], {
        type: 'run:progress',
        runId,
        done: 1,
        total: SCENARIO.total,
        label: entry.label,
        target: entry.target,
      });
    });

    const question = sent.find((m) => m.type === 'run:question');
    assert.ok(question);
    assert.equal(question.runId, runId);
    assert.equal(typeof question.questionId, 'string');
    assert.equal(question.remaining, SCENARIO.total - 1);

    sent.length = 0;
    engine.receive({
      type: 'run:answer',
      runId,
      questionId: question.questionId,
      approve: true,
    });

    const remainingCount = SCENARIO.total - 1;
    timers.advance(remainingCount * SCENARIO.restEveryMs);

    assert.equal(sent.length, remainingCount);
    const target0 = SCENARIO.firstLead[0].target;
    const target1 = SCENARIO.firstLead[1].target;
    for (let i = 0; i < remainingCount; i += 1) {
      assert.deepEqual(sent[i], {
        type: 'run:progress',
        runId,
        done: i + 2,
        total: SCENARIO.total,
        label: 'Sending',
        target: i % 2 === 0 ? target0 : target1,
      });
    }

    sent.length = 0;
    timers.advance(SCENARIO.restEveryMs);
    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:done',
        runId,
        verified: SCENARIO.total,
        failed: 0,
        skipped: 0,
      },
    ]);

    timers.advance(3999);
    assert.equal(sent.length, 0);

    timers.advance(1);
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);

    timers.advance(SCENARIO.offerAfterMs - 1);
    assert.equal(sent.length, 0);

    timers.advance(1);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');
    assert.notEqual(sent[0].suggestionId, suggest.suggestionId);
  });

  it('stops and re-watches when question is denied (approve: false)', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'take_over' });
    timers.advance(SCENARIO.firstLead.reduce((sum, item) => sum + item.ms, 0));

    const question = sent.find((m) => m.type === 'run:question');
    sent.length = 0;

    engine.receive({
      type: 'run:answer',
      runId: question.runId,
      questionId: question.questionId,
      approve: false,
    });

    assert.deepEqual(sent.splice(0), [
      { type: 'run:stopped', runId: question.runId },
      { type: 'watch:state', watching: true },
    ]);

    timers.advance(SCENARIO.offerAfterMs);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');
  });

  it('cancels mid-run during firstLead and during rest progress', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    // Cancel during firstLead
    const suggest1 = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;
    engine.receive({ type: 'pet:choice', suggestionId: suggest1.suggestionId, choice: 'take_over' });
    timers.advance(SCENARIO.firstLead[0].ms);
    const runId1 = sent[0].runId;
    sent.length = 0;

    engine.receive({ type: 'run:cancel', runId: runId1 });
    assert.deepEqual(sent.splice(0), [
      { type: 'run:stopped', runId: runId1 },
      { type: 'watch:state', watching: true },
    ]);

    // Ensure old run's remaining firstLead/question timers were cancelled
    timers.advance(SCENARIO.offerAfterMs);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');

    // Cancel during rest progress
    const suggest2 = sent[0];
    sent.length = 0;
    engine.receive({ type: 'pet:choice', suggestionId: suggest2.suggestionId, choice: 'take_over' });
    timers.advance(SCENARIO.firstLead.reduce((sum, item) => sum + item.ms, 0));
    const question2 = sent.find((m) => m.type === 'run:question');
    sent.length = 0;

    engine.receive({
      type: 'run:answer',
      runId: question2.runId,
      questionId: question2.questionId,
      approve: true,
    });
    timers.advance(SCENARIO.restEveryMs * 3);
    assert.equal(sent.length, 3);
    sent.length = 0;

    engine.receive({ type: 'run:cancel', runId: question2.runId });
    assert.deepEqual(sent.splice(0), [
      { type: 'run:stopped', runId: question2.runId },
      { type: 'watch:state', watching: true },
    ]);

    timers.advance(SCENARIO.offerAfterMs);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');
  });

  it('mutes on not_now, then resumes watching after muteMs and re-offers', () => {
    const startNow = 50_000;
    const { engine, sent, timers } = setup(startNow);
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;

    engine.receive({
      type: 'pet:choice',
      suggestionId: suggest.suggestionId,
      choice: 'not_now',
    });

    assert.deepEqual(sent.splice(0), [
      { type: 'pet:muted', untilMs: startNow + SCENARIO.offerAfterMs + SCENARIO.muteMs },
    ]);

    timers.advance(SCENARIO.muteMs - 1);
    assert.equal(sent.length, 0);

    timers.advance(1);
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);

    timers.advance(SCENARIO.offerAfterMs - 1);
    assert.equal(sent.length, 0);

    timers.advance(1);
    assert.equal(sent.length, 1);
    assert.equal(sent[0].type, 'pet:suggest');
  });

  it('ignores stale suggestionId, runId, and questionId messages and stops cleanly', () => {
    const { engine, sent, timers } = setup();
    engine.start();

    // Before offer exists
    engine.receive({ type: 'pet:choice', suggestionId: 's-999', choice: 'take_over' });
    assert.equal(sent.length, 1); // only initial watch:state

    timers.advance(SCENARIO.offerAfterMs);
    const suggest = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;

    // Wrong suggestionId ignored, real suggestionId still active
    engine.receive({ type: 'pet:choice', suggestionId: 'wrong-s', choice: 'take_over' });
    assert.equal(sent.length, 0);

    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'take_over' });
    // Duplicate suggestionId ignored
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'not_now' });

    timers.advance(SCENARIO.firstLead.reduce((sum, item) => sum + item.ms, 0));
    const question = sent.find((m) => m.type === 'run:question');
    sent.length = 0;

    // Stale runId / questionId ignored
    engine.receive({ type: 'run:answer', runId: 'wrong-r', questionId: question.questionId, approve: true });
    engine.receive({ type: 'run:answer', runId: question.runId, questionId: 'wrong-q', approve: true });
    engine.receive({ type: 'run:cancel', runId: 'wrong-r' });
    assert.equal(sent.length, 0);

    // Real answer succeeds
    engine.receive({ type: 'run:answer', runId: question.runId, questionId: question.questionId, approve: false });
    assert.deepEqual(sent.splice(0), [
      { type: 'run:stopped', runId: question.runId },
      { type: 'watch:state', watching: true },
    ]);

    // Stale answer/cancel after run stopped ignored
    engine.receive({ type: 'run:answer', runId: question.runId, questionId: question.questionId, approve: true });
    engine.receive({ type: 'run:cancel', runId: question.runId });
    assert.equal(sent.length, 0);

    // stop() cancels pending timers
    engine.stop();
    timers.advance(SCENARIO.offerAfterMs * 2);
    assert.equal(sent.length, 0);
  });
});
