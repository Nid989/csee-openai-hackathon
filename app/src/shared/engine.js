import { SCENARIO } from './scenario.js';

/**
 * @typedef {import('./protocol.ts').BrainMsg} BrainMsg
 * @typedef {import('./protocol.ts').PetMsg} PetMsg
 * @typedef {import('./protocol.ts').Target} Target
 * @typedef {typeof SCENARIO & { doneHoldMs?: number }} Scenario
 */

const DONE_HOLD_MS = 4000;

/**
 * Create a pure, dependency-free scenario engine driving the pet protocol.
 *
 * @param {object} opts
 * @param {(msg: BrainMsg) => void} opts.send
 * @param {Scenario} [opts.scenario]
 * @param {(fn: () => void, ms: number) => unknown} [opts.setTimeout]
 * @param {(id: unknown) => void} [opts.clearTimeout]
 * @param {() => number} [opts.now]
 * @returns {{ receive: (petMsg: PetMsg) => void, start: () => void, stop: () => void }}
 */
export function createEngine({
  send,
  scenario = SCENARIO,
  setTimeout = (fn, ms) => globalThis.setTimeout(fn, ms),
  clearTimeout = (id) => globalThis.clearTimeout(/** @type {any} */ (id)),
  now = () => Date.now(),
}) {
  /** @type {Set<unknown>} */
  const timers = new Set();
  let seq = 0;
  /** @type {string | null} */
  let activeSuggestionId = null;
  /** @type {string | null} */
  let activeRunId = null;
  /** @type {string | null} */
  let activeQuestionId = null;

  /** @param {string} prefix */
  const nextId = (prefix) => `${prefix}-${++seq}`;

  const clearTimers = () => {
    for (const id of timers) clearTimeout(id);
    timers.clear();
  };

  const resetState = () => {
    clearTimers();
    activeSuggestionId = null;
    activeRunId = null;
    activeQuestionId = null;
  };

  /**
   * @param {() => void} fn
   * @param {number} ms
   */
  const schedule = (fn, ms) => {
    let fired = false;
    const id = setTimeout(() => {
      fired = true;
      timers.delete(id);
      fn();
    }, ms);
    if (!fired) timers.add(id);
  };

  const start = () => {
    resetState();
    send({ type: 'watch:state', watching: true });
    schedule(() => {
      const suggestionId = nextId('s');
      activeSuggestionId = suggestionId;
      send({
        type: 'pet:suggest',
        suggestionId,
        traceId: null,
        steps: [...scenario.steps],
        remaining: scenario.total,
      });
    }, scenario.offerAfterMs);
  };

  const stop = () => {
    resetState();
  };

  /** @param {string} runId */
  const playFirstLead = (runId) => {
    const entries = scenario.firstLead;

    /** @param {number} index */
    const step = (index) => {
      if (activeRunId !== runId) return;
      if (index >= entries.length) {
        const questionId = nextId('q');
        activeQuestionId = questionId;
        send({
          type: 'run:question',
          runId,
          questionId,
          remaining: Math.max(0, scenario.total - 1),
        });
        return;
      }
      const entry = entries[index];
      schedule(() => {
        if (activeRunId !== runId) return;
        send({
          type: 'run:progress',
          runId,
          done: 1,
          total: scenario.total,
          label: entry.label,
          target: entry.target,
        });
        step(index + 1);
      }, entry.ms);
    };

    step(0);
  };

  /** @param {string} runId */
  const playRest = (runId) => {
    const total = scenario.total;
    /** @type {Target[]} */
    const targets = scenario.firstLead
      .slice(0, 2)
      .map((entry) => entry.target)
      .filter(Boolean);
    const doneHoldMs = scenario.doneHoldMs ?? DONE_HOLD_MS;

    /** @param {number} done */
    const step = (done) => {
      schedule(() => {
        if (activeRunId !== runId) return;
        if (done > total) {
          activeRunId = null;
          send({
            type: 'run:done',
            runId,
            verified: total,
            failed: 0,
            skipped: 0,
          });
          schedule(start, doneHoldMs);
          return;
        }
        const target = targets.length
          ? targets[(done - 2) % targets.length]
          : undefined;
        send({
          type: 'run:progress',
          runId,
          done,
          total,
          label: 'Sending',
          ...(target ? { target } : {}),
        });
        step(done + 1);
      }, scenario.restEveryMs);
    };

    step(2);
  };

  /** @param {PetMsg} petMsg */
  const receive = (petMsg) => {
    if (!petMsg || typeof petMsg !== 'object') return;

    switch (petMsg.type) {
      case 'watch:toggle':
        if (petMsg.watching) {
          start();
        } else {
          resetState();
          send({ type: 'watch:state', watching: false });
        }
        return;

      case 'pet:shown':
        return;

      case 'pet:choice':
        if (!activeSuggestionId || petMsg.suggestionId !== activeSuggestionId) {
          return;
        }
        activeSuggestionId = null;
        if (petMsg.choice === 'not_now') {
          clearTimers();
          send({ type: 'pet:muted', untilMs: now() + scenario.muteMs });
          schedule(start, scenario.muteMs);
        } else if (petMsg.choice === 'take_over') {
          clearTimers();
          const runId = nextId('r');
          activeRunId = runId;
          activeQuestionId = null;
          playFirstLead(runId);
        }
        return;

      case 'run:answer':
        if (
          !activeRunId ||
          !activeQuestionId ||
          petMsg.runId !== activeRunId ||
          petMsg.questionId !== activeQuestionId
        ) {
          return;
        }
        activeQuestionId = null;
        if (petMsg.approve) {
          playRest(activeRunId);
        } else {
          const runId = activeRunId;
          resetState();
          send({ type: 'run:stopped', runId });
          start();
        }
        return;

      case 'run:cancel':
        if (!activeRunId || petMsg.runId !== activeRunId) return;
        {
          const runId = activeRunId;
          resetState();
          send({ type: 'run:stopped', runId });
          start();
        }
        return;
    }
  };

  return { receive, start, stop };
}
