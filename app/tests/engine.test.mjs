import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { createEngine } from '../src/shared/engine.js';
import { CRM_SCENARIO, SCENARIO } from '../src/shared/scenario.js';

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

function setup(initialNow = 1_000_000, scenario = SCENARIO) {
  const timers = createFakeTimers(initialNow);
  /** @type {any[]} */
  const sent = [];
  const engine = createEngine({
    scenario,
    send: (msg) => sent.push(msg),
    setTimeout: timers.setTimeout,
    clearTimeout: timers.clearTimeout,
    now: timers.now,
  });
  return { engine, sent, timers };
}

const LEAD_MS = SCENARIO.lead.reduce((sum, step) => sum + step.ms, 0);

describe('createEngine', () => {
  it('starts watching, offers after offerAfterMs, and handles watch:toggle', () => {
    const { engine, sent, timers } = setup();

    engine.start();
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);

    timers.advance(SCENARIO.offerAfterMs - 1);
    // T0035: halfway it is not sure yet: two guesses (+ the search)
    const maybe = sent.splice(0);
    assert.deepEqual(maybe.map((m) => m.type), ['pet:candidates']);
    assert.equal(maybe[0].candidates.length, 2);

    timers.advance(1);
    assert.deepEqual(sent.shift(), { type: 'pet:candidates', candidates: [] }); // sure now: the guesses go
    assert.equal(sent.length, 1);
    const suggest = sent.shift();
    assert.equal(suggest.type, 'pet:suggest');
    assert.equal(typeof suggest.suggestionId, 'string');
    assert.deepEqual(suggest, {
      type: 'pet:suggest',
      suggestionId: suggest.suggestionId,
      origin: 'discovery',
      skillId: null,
      sopReady: true,
      message: SCENARIO.message,
      eligibleCount: SCENARIO.drafts.length,
      traceId: null,
      choices: ['accept', 'not_now', 'never'],
    });

    engine.receive({ type: 'watch:toggle', watching: false });
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: false }]);
    assert.equal(timers.pendingCount(), 0);

    timers.advance(SCENARIO.offerAfterMs * 2);
    assert.equal(sent.length, 0);

    engine.receive({ type: 'watch:toggle', watching: true });
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
    timers.advance(SCENARIO.offerAfterMs);
    assert.deepEqual(sent.map((m) => m.type), ['pet:candidates', 'pet:candidates', 'pet:suggest']); // T0035
  });

  it('T0035: answers a search and offers on a pick before it is sure', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    sent.length = 0;
    timers.advance(SCENARIO.offerAfterMs / 2);
    assert.equal(sent.shift().type, 'pet:candidates');

    engine.receive({ type: 'search:query', query: 'send a linkedin message' });
    const res = sent.shift();
    assert.equal(res.type, 'search:result');
    assert.equal(res.query, 'send a linkedin message');
    assert.equal(res.hits[0].name, 'Message a lead');
    engine.receive({ type: 'search:query', query: 'zzz qqq' });
    assert.deepEqual(sent.shift(), { type: 'search:result', query: 'zzz qqq', hits: [] });

    engine.receive({ type: 'pet:pick', key: res.hits[0].key, from: 'search' });
    assert.deepEqual(sent.map((m) => m.type), ['pet:candidates', 'pet:suggest']);
    sent.length = 0;
    timers.advance(SCENARIO.offerAfterMs * 2);
    assert.equal(sent.length, 0); // the timed offer does not come a second time
  });

  it('X (not_now) goes straight back to the open list, still watching; a pick offers again', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;

    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'not_now' });

    const [state, list, ...rest] = sent.splice(0);
    assert.deepEqual(state, { type: 'watch:state', watching: true });
    assert.equal(list.type, 'pet:candidates');
    assert.equal(list.open, true);
    assert.equal(list.candidates.length, 2);
    assert.ok(list.candidates.every((c) => c.key !== suggest.workflowKey || !suggest.workflowKey)); // the declined one is not listed
    assert.equal(rest.length, 0);

    timers.advance(SCENARIO.muteMs); // nothing is muted, and no timed offer comes back by itself
    assert.equal(sent.length, 0);

    engine.receive({ type: 'pet:pick', key: list.candidates[0].key, from: 'candidate' });
    assert.deepEqual(sent.map((m) => m.type), ['pet:candidates', 'pet:suggest']);
    assert.notEqual(sent[1].suggestionId, suggest.suggestionId);
  });

  it('stops offering permanently on this engine after never', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;

    engine.receive({
      type: 'pet:choice',
      suggestionId: suggest.suggestionId,
      choice: 'never',
    });

    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
    assert.equal(timers.pendingCount(), 0);

    timers.advance(SCENARIO.muteMs * 2);
    assert.equal(sent.length, 0);

    engine.receive({ type: 'watch:toggle', watching: false });
    engine.receive({ type: 'watch:toggle', watching: true });
    assert.deepEqual(sent.splice(0), [
      { type: 'watch:state', watching: false },
      { type: 'watch:state', watching: true },
    ]);

    timers.advance(SCENARIO.offerAfterMs * 2);
    assert.equal(sent.length, 0);
  });

  it('walks accept -> preflight -> approve -> park r4 -> remember/save rule -> r6 note -> done -> skills:decision watches without re-offering', () => {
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
      choice: 'accept',
    });

    assert.equal(sent.length, 1);
    const preflight = sent.shift();
    assert.equal(preflight.type, 'run:preflight');
    assert.equal(typeof preflight.runId, 'string');
    assert.equal(preflight.draftVersion, 1);
    assert.deepEqual(preflight.drafts, SCENARIO.drafts);
    assert.deepEqual(preflight.flagged, SCENARIO.flagged);

    const runId = preflight.runId;
    const total = SCENARIO.drafts.length - 1; // skip r9

    engine.receive({
      type: 'run:approve',
      runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: ['r9'],
    });

    // Lead 1: r3 Mia Schulz
    timers.advance(LEAD_MS);
    const r3Msgs = sent.filter((m) => m.type === 'run:progress');
    assert.equal(r3Msgs.length, SCENARIO.lead.length);
    SCENARIO.lead.forEach((step, idx) => {
      assert.deepEqual(r3Msgs[idx], {
        type: 'run:progress',
        runId,
        done: 0,
        total,
        label: `${step.label} · Mia Schulz`,
        target: step.target,
        parked: 0,
      });
    });

    // r4 Jan Weber is immediately parked; r5 Tom Becker starts
    const question = sent.find((m) => m.type === 'run:question');
    assert.deepEqual(question, {
      type: 'run:question',
      runId,
      questionId: question.questionId,
      rowId: 'r4',
      prompt: SCENARIO.park.prompt,
      options: SCENARIO.park.options,
    });
    sent.length = 0;

    // Advance first step of r5 while r4 is still parked
    timers.advance(SCENARIO.lead[0].ms);
    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:progress',
        runId,
        done: 1,
        total,
        label: `${SCENARIO.lead[0].label} · Tom Becker`,
        target: SCENARIO.lead[0].target,
        parked: 1,
      },
    ]);

    // Answer r4 with scope 'remember'
    engine.receive({
      type: 'run:answer',
      runId,
      questionId: question.questionId,
      pick: 'p1',
      scope: 'remember',
    });

    assert.equal(sent.length, 1);
    const ruleProposed = sent.shift();
    assert.deepEqual(ruleProposed, {
      type: 'skill:rule-proposed',
      runId,
      ruleId: ruleProposed.ruleId,
      text: SCENARIO.park.rule,
    });

    engine.receive({
      type: 'skill:rule-decision',
      runId,
      ruleId: ruleProposed.ruleId,
      decision: 'save',
    });

    // Finish r5 (remaining 2 steps) with parked=0
    timers.advance(SCENARIO.lead[1].ms + SCENARIO.lead[2].ms);
    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:progress',
        runId,
        done: 1,
        total,
        label: `${SCENARIO.lead[1].label} · Tom Becker`,
        target: SCENARIO.lead[1].target,
        parked: 0,
      },
      {
        type: 'run:progress',
        runId,
        done: 1,
        total,
        label: `${SCENARIO.lead[2].label} · Tom Becker`,
        target: SCENARIO.lead[2].target,
        parked: 0,
      },
    ]);

    // Next lead must be the parked lead r4 Jan Weber
    timers.advance(LEAD_MS);
    const r4Msgs = sent.splice(0);
    assert.equal(r4Msgs.length, SCENARIO.lead.length);
    assert.ok(r4Msgs.every((m) => m.done === 2 && m.parked === 0 && m.label.endsWith('Jan Weber')));
    assert.ok(r4Msgs.every((m) => m.note === undefined));

    // Next lead is r6 Lena Fischer (park.autoRowId), which carries note: 'used your rule'
    timers.advance(LEAD_MS);
    const r6Msgs = sent.splice(0);
    assert.equal(r6Msgs.length, SCENARIO.lead.length);
    SCENARIO.lead.forEach((step, idx) => {
      assert.deepEqual(r6Msgs[idx], {
        type: 'run:progress',
        runId,
        done: 3,
        total,
        label: `${step.label} · Lena Fischer`,
        target: step.target,
        parked: 0,
        note: 'used your rule',
      });
    });

    // Finish r7, r8, r10 (3 remaining leads)
    timers.advance(LEAD_MS * 3);
    const doneMsg = sent.pop();
    assert.equal(sent.length, SCENARIO.lead.length * 3);
    assert.ok(sent.every((m) => m.note === undefined));
    assert.deepEqual(doneMsg, {
      type: 'run:done',
      runId,
      verified: 7,
      failed: 0,
      skipped: 1,
      handedBack: 0,
      canSave: true,
    });
    sent.length = 0;

    // While "Save as skill?" is up (verified >= 1), finishRun waits for skills:decision instead of auto-restarting
    timers.advance(SCENARIO.doneHoldMs * 2);
    assert.equal(sent.length, 0);
    assert.equal(timers.pendingCount(), 0);

    // skills:decision returns to watching and schedules no new offer
    engine.receive({ type: 'skills:decision', runId, decision: 'save' });
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
    assert.equal(timers.pendingCount(), 0);

    timers.advance(SCENARIO.offerAfterMs * 2);
    assert.equal(sent.length, 0);
  });

  it('omits note when rule is not saved (once) and waits for skills:decision without doneHoldMs restart', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    sent.length = 0;

    engine.receive({
      type: 'run:approve',
      runId: preflight.runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: ['r9'],
    });

    timers.advance(LEAD_MS);
    const question = sent.find((m) => m.type === 'run:question');
    sent.length = 0;

    // Answer with scope 'remember' but choose 'once' on the rule
    engine.receive({
      type: 'run:answer',
      runId: preflight.runId,
      questionId: question.questionId,
      pick: 'p1',
      scope: 'remember',
    });
    const ruleMsg = sent.find((m) => m.type === 'skill:rule-proposed');
    assert.ok(ruleMsg);
    engine.receive({
      type: 'skill:rule-decision',
      runId: preflight.runId,
      ruleId: ruleMsg.ruleId,
      decision: 'once',
    });
    sent.length = 0;

    // Run r5, r4, r6, r7, r8, r10
    timers.advance(LEAD_MS * 6);
    const lenaMsgs = sent.filter((m) => m.type === 'run:progress' && m.label.endsWith('Lena Fischer'));
    assert.equal(lenaMsgs.length, SCENARIO.lead.length);
    assert.ok(lenaMsgs.every((m) => !('note' in m)));

    const done = sent.find((m) => m.type === 'run:done');
    assert.equal(done.verified, 7);
    sent.length = 0;

    // verified >= 1 waits for skills:decision rather than restarting after doneHoldMs
    timers.advance(SCENARIO.doneHoldMs);
    assert.equal(sent.length, 0);
    assert.equal(timers.pendingCount(), 0);

    engine.receive({ type: 'skills:decision', runId: preflight.runId, decision: 'once' });
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
    assert.equal(timers.pendingCount(), 0);
  });

  it('defers r6 while unanswered, waits parkWaitMs idle, then hands back the open question', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    sent.length = 0;

    engine.receive({
      type: 'run:approve',
      runId: preflight.runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: ['r9'],
    });

    // Run all 5 non-deferred, non-parked leads (r3, r5, r7, r8, r10) without answering r4; r6 is deferred
    timers.advance(LEAD_MS * 5);

    const progress = sent.filter((m) => m.type === 'run:progress');
    assert.equal(progress.length, SCENARIO.lead.length * 5);
    assert.ok(progress.every((m) => !m.label.endsWith('Lena Fischer')));
    const afterQuestion = progress.slice(SCENARIO.lead.length);
    assert.ok(afterQuestion.every((m) => m.parked === 1));
    assert.equal(sent.find((m) => m.type === 'run:done'), undefined);
    sent.length = 0;

    // Run waits idle up to parkWaitMs (20000 ms) before finishing and handing back r4
    timers.advance(20_000 - 1);
    assert.equal(sent.length, 0);

    timers.advance(1);
    const done = sent.find((m) => m.type === 'run:done');
    assert.deepEqual(done, {
      type: 'run:done',
      runId: preflight.runId,
      verified: 5,
      failed: 0,
      skipped: 2, // r9 flagged + r6 still deferred when the wait ran out
      handedBack: 1,
      canSave: true,
    });
    assert.equal(timers.pendingCount(), 0);
  });

  it('runs deferred r6 with note when question is answered late (after Tom Becker finishes) and rule is saved', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    const runId = preflight.runId;
    sent.length = 0;

    engine.receive({
      type: 'run:approve',
      runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: ['r9'],
    });

    // Finish r3, park r4, finish Tom Becker (r5) plus r7, r8, r10 while r6 stays deferred
    timers.advance(LEAD_MS * 5);
    const question = sent.find((m) => m.type === 'run:question');
    assert.ok(question);
    const earlyProgress = sent.filter((m) => m.type === 'run:progress');
    assert.equal(earlyProgress.length, SCENARIO.lead.length * 5);
    assert.ok(earlyProgress.some((m) => m.label.endsWith('Tom Becker')));
    assert.ok(earlyProgress.every((m) => !m.label.endsWith('Lena Fischer')));
    assert.equal(sent.find((m) => m.type === 'run:done'), undefined);
    sent.length = 0;

    // Answer r4 late with scope 'remember'; r4 resumes and runs, while r6 remains deferred for the rule card
    engine.receive({
      type: 'run:answer',
      runId,
      questionId: question.questionId,
      pick: 'p1',
      scope: 'remember',
    });

    const ruleProposed = sent.shift();
    assert.equal(ruleProposed.type, 'skill:rule-proposed');

    timers.advance(LEAD_MS);
    const r4Msgs = sent.splice(0);
    assert.equal(r4Msgs.length, SCENARIO.lead.length);
    assert.ok(r4Msgs.every((m) => m.type === 'run:progress' && m.label.endsWith('Jan Weber') && m.parked === 0));

    // Still idle waiting for skill:rule-decision before running r6
    timers.advance(1000);
    assert.equal(sent.length, 0);

    // Save the rule: Lena Fischer (r6) resumes and runs with 'used your rule'
    engine.receive({
      type: 'skill:rule-decision',
      runId,
      ruleId: ruleProposed.ruleId,
      decision: 'save',
    });

    timers.advance(LEAD_MS);
    const done = sent.pop();
    const r6Msgs = sent.splice(0);
    assert.equal(r6Msgs.length, SCENARIO.lead.length);
    SCENARIO.lead.forEach((step, idx) => {
      assert.deepEqual(r6Msgs[idx], {
        type: 'run:progress',
        runId,
        done: 6,
        total: 7,
        label: `${step.label} · Lena Fischer`,
        target: step.target,
        parked: 0,
        note: 'used your rule',
      });
    });
    assert.deepEqual(done, {
      type: 'run:done',
      runId,
      verified: 7,
      failed: 0,
      skipped: 1,
      handedBack: 0,
      canSave: true,
    });
  });

  it('pauses on run:pause, resumes on run:resume, and cancels immediately on run:cancel', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    const runId = preflight.runId;
    sent.length = 0;

    engine.receive({
      type: 'run:approve',
      runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: ['r9'],
    });

    // Finish r3 (verified=1), park r4, run first step of r5
    timers.advance(LEAD_MS + SCENARIO.lead[0].ms);
    sent.length = 0;

    // Pause while running r5
    engine.receive({ type: 'run:pause', runId });
    assert.deepEqual(sent.splice(0), [{ type: 'run:paused', runId, reason: 'stop' }]);

    // Timers must be halted while paused, and another run:pause while paused is ignored
    timers.advance(LEAD_MS * 5);
    engine.receive({ type: 'run:pause', runId, reason: 'esc' });
    assert.equal(sent.length, 0);

    // Resume from step 1 of r5
    engine.receive({ type: 'run:resume', runId });
    timers.advance(SCENARIO.lead[1].ms);
    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:progress',
        runId,
        done: 1,
        total: 7,
        label: `${SCENARIO.lead[1].label} · Tom Becker`,
        target: SCENARIO.lead[1].target,
        parked: 1,
      },
    ]);

    // Finish r5 (verified=2), defer r6 while r4 is parked, start r7 step 0
    timers.advance(SCENARIO.lead[2].ms + SCENARIO.lead[0].ms);
    assert.equal(sent.length, 2);
    assert.ok(sent[1].label.endsWith('Paul Wagner'));
    sent.length = 0;

    // Pause again during r7 with explicit reason, then cancel while paused
    engine.receive({ type: 'run:pause', runId, reason: 'esc' });
    assert.deepEqual(sent.splice(0), [{ type: 'run:paused', runId, reason: 'esc' }]);

    engine.receive({ type: 'run:cancel', runId });
    // Verified: r3, r5 (2). HandedBack: r4 (1). Remaining: r6, r7, r8, r10 (4). Initial skipped: r9 (1).
    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:done',
        runId,
        verified: 2,
        failed: 0,
        skipped: 5,
        handedBack: 1,
        canSave: true,
      },
    ]);
  });

  it('sets canSave false when cancelled before any lead is verified', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    const runId = preflight.runId;
    sent.length = 0;

    engine.receive({
      type: 'run:approve',
      runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: [],
    });

    timers.advance(SCENARIO.lead[0].ms);
    sent.length = 0;

    engine.receive({ type: 'run:cancel', runId });

    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:done',
        runId,
        verified: 0,
        failed: 0,
        skipped: SCENARIO.drafts.length,
        handedBack: 0,
        canSave: false,
      },
    ]);

    timers.advance(SCENARIO.doneHoldMs);
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
  });

  it('handles run:cancel during preflight cleanly', () => {
    const { engine, sent, timers } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);

    const suggest = sent.find((m) => m.type === 'pet:suggest');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    sent.length = 0;

    engine.receive({ type: 'run:cancel', runId: preflight.runId });
    assert.deepEqual(sent.splice(0), [
      {
        type: 'run:done',
        runId: preflight.runId,
        verified: 0,
        failed: 0,
        skipped: SCENARIO.drafts.length,
        handedBack: 0,
        canSave: false,
      },
    ]);

    timers.advance(SCENARIO.doneHoldMs);
    assert.deepEqual(sent.splice(0), [{ type: 'watch:state', watching: true }]);
  });

  it('ignores stale or mismatched ids everywhere and stops cleanly', () => {
    const { engine, sent, timers } = setup();
    engine.start();

    // Before offer exists
    engine.receive({ type: 'pet:choice', suggestionId: 's-999', choice: 'accept' });
    assert.equal(sent.length, 1);

    timers.advance(SCENARIO.offerAfterMs);
    const suggest = sent.find((m) => m.type === 'pet:suggest');
    sent.length = 0;

    // Wrong suggestionId ignored
    engine.receive({ type: 'pet:choice', suggestionId: 'wrong-s', choice: 'accept' });
    assert.equal(sent.length, 0);

    // Real accept works, duplicate ignored
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'accept' });
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, choice: 'not_now' });
    assert.equal(sent.length, 1);
    const preflight = sent.shift();

    // Mismatched runId or draftVersion in run:approve ignored
    engine.receive({
      type: 'run:approve',
      runId: 'wrong-r',
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: [],
    });
    engine.receive({
      type: 'run:approve',
      runId: preflight.runId,
      draftVersion: 2,
      drafts: preflight.drafts,
      skippedIds: [],
    });
    assert.equal(timers.pendingCount(), 0);

    // Approve with matching runId & draftVersion
    engine.receive({
      type: 'run:approve',
      runId: preflight.runId,
      draftVersion: 1,
      drafts: preflight.drafts,
      skippedIds: ['r9'],
    });
    timers.advance(LEAD_MS);
    const question = sent.find((m) => m.type === 'run:question');
    sent.length = 0;

    // Stale/wrong ids for answer, cancel, resume, rule-decision, skills:decision
    engine.receive({
      type: 'run:answer',
      runId: 'wrong-r',
      questionId: question.questionId,
      pick: 'p1',
      scope: 'remember',
    });
    engine.receive({
      type: 'run:answer',
      runId: preflight.runId,
      questionId: 'wrong-q',
      pick: 'p1',
      scope: 'remember',
    });
    engine.receive({ type: 'run:pause', runId: 'wrong-r' });
    engine.receive({ type: 'run:cancel', runId: 'wrong-r' });
    engine.receive({ type: 'run:resume', runId: preflight.runId }); // not paused
    engine.receive({ type: 'skills:decision', runId: preflight.runId, decision: 'save' }); // not done
    assert.equal(sent.length, 0);

    // Valid answer with remember
    engine.receive({
      type: 'run:answer',
      runId: preflight.runId,
      questionId: question.questionId,
      pick: 'p1',
      scope: 'remember',
    });
    const rule = sent.shift();
    assert.equal(rule.type, 'skill:rule-proposed');

    // Duplicate answer ignored, wrong ruleId ignored
    engine.receive({
      type: 'run:answer',
      runId: preflight.runId,
      questionId: question.questionId,
      pick: 'p2',
      scope: 'this_row',
    });
    engine.receive({
      type: 'skill:rule-decision',
      runId: preflight.runId,
      ruleId: 'wrong-rule',
      decision: 'save',
    });
    engine.receive({
      type: 'skill:rule-decision',
      runId: 'wrong-r',
      ruleId: rule.ruleId,
      decision: 'save',
    });
    assert.equal(sent.length, 0);

    // stop() cancels all pending timers cleanly
    engine.stop();
    assert.equal(timers.pendingCount(), 0);
    timers.advance(SCENARIO.offerAfterMs * 10);
    assert.equal(sent.length, 0);
  });
});

// T0027
describe('scenario workflow metadata', () => {
  it('crm suggest carries workflowName/workflowKey and preflight drafts carry fields', () => {
    const { engine, timers, sent } = setup(1_000_000, CRM_SCENARIO);
    engine.start();
    timers.advance(CRM_SCENARIO.offerAfterMs);
    const suggest = sent.find((m) => m.type === 'pet:suggest');
    assert.equal(suggest.workflowName, 'Leads → CRM');
    assert.equal(suggest.workflowKey, 'sheet|crm|click:save-contact');
    engine.receive({ type: 'pet:choice', suggestionId: suggest.suggestionId, traceId: null, choice: 'accept' });
    const preflight = sent.find((m) => m.type === 'run:preflight');
    assert.ok(preflight.drafts.every((d) => d.text === '' && d.fields && 'Email' in d.fields));
    assert.notEqual(preflight.drafts[0].fields, CRM_SCENARIO.drafts[0].fields);
  });

  it('outreach suggest has no workflow keys', () => {
    const { engine, timers, sent } = setup();
    engine.start();
    timers.advance(SCENARIO.offerAfterMs);
    const suggest = sent.find((m) => m.type === 'pet:suggest');
    assert.equal('workflowName' in suggest, false);
    assert.equal('workflowKey' in suggest, false);
  });
});
