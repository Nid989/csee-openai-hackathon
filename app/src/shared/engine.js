import { SCENARIO } from './scenario.js';

/**
 * @typedef {import('./protocol.ts').BrainMsg} BrainMsg
 * @typedef {import('./protocol.ts').PetMsg} PetMsg
 * @typedef {import('./protocol.ts').Draft} Draft
 * @typedef {Omit<typeof SCENARIO, 'drafts'> & { drafts: Draft[]; workflowName?: string; workflowKey?: string }} Scenario // T0027
 * @typedef {'off' | 'watching' | 'offer' | 'muted' | 'preflight' | 'running' | 'paused' | 'done'} EnginePhase
 */

const DEFAULT_DONE_HOLD_MS = 6000;
// How long a run waits for the presenter on a parked question or rule before handing the row back.
const DEFAULT_PARK_WAIT_MS = 20000;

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
  maybeHoldMs = 0, // T0035: how long the guesses stay before the sure offer (fake brain --maybe)
}) {
  /** @type {Set<unknown>} */
  const timers = new Set();
  let seq = 0;
  let neverSuppressed = false;

  /** @type {EnginePhase} */
  let phase = 'off';
  /** @type {string | null} */
  let activeSuggestionId = null;
  /** @type {string | null} */
  let activeRunId = null;
  /** @type {string | null} */
  let doneRunId = null;
  let activeDraftVersion = 1;
  let preflightDraftCount = 0;

  let approvedTotal = 0;
  let initialSkippedCount = 0;
  let verifiedCount = 0;
  /** @type {Draft[]} */
  let queue = [];
  /** @type {Draft | null} */
  let currentLead = null;
  let currentStepIndex = 0;
  /** @type {Draft | null} */
  let parkedLead = null;
  let hasParked = false;
  /** @type {string | null} */
  let activeQuestionId = null;
  /** @type {string | null} */
  let activeRuleId = null;
  let ruleSaved = false;
  let waitToken = 0;

  /** @param {string} prefix */
  const nextId = (prefix) => `${prefix}-${++seq}`;

  const clearTimers = () => {
    for (const id of timers) clearTimeout(id);
    timers.clear();
  };

  const resetRunState = () => {
    activeRunId = null;
    doneRunId = null;
    activeDraftVersion = 1;
    preflightDraftCount = 0;
    approvedTotal = 0;
    initialSkippedCount = 0;
    verifiedCount = 0;
    queue = [];
    currentLead = null;
    currentStepIndex = 0;
    parkedLead = null;
    hasParked = false;
    activeQuestionId = null;
    activeRuleId = null;
    ruleSaved = false;
  };

  const resetState = () => {
    clearTimers();
    phase = 'off';
    activeSuggestionId = null;
    resetRunState();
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

  // T0035: what the demo might be doing before it is sure: the scenario's own workflow and two that look alike.
  const ownKey = scenario.workflowKey ?? 'message-a-lead';
  const ownName = scenario.workflowName ?? 'Message a lead';
  /** @type {Array<{ key: string, name: string, apps: Array<'sheet' | 'pdf' | 'browser'>, words: string }>} */
  const processes = [
    { key: ownKey, name: ownName, apps: ['sheet', 'browser'], words: `${ownName} lead leads sheet excel ${scenario.workflowName ? 'crm contact form add' : 'message linkedin greeting send outreach'}` },
    { key: 'lead_to_crm', name: 'Lead into the CRM', apps: ['sheet', 'browser'], words: 'lead crm contact add new customer form' },
    { key: 'invoice_to_erp', name: 'Invoice into the ERP', apps: ['pdf', 'browser'], words: 'invoice erp book booking supplier pdf' },
    { key: 'hr_update_status', name: 'Update an applicant’s status', apps: ['sheet', 'browser'], words: 'applicant candidate status hr recruiting' },
  ].filter((p, i, all) => all.findIndex((q) => q.key === p.key) === i);
  const MAYBE = [0.48, 0.21, 0.12];

  const offer = () => {
    const suggestionId = nextId('s');
    activeSuggestionId = suggestionId;
    phase = 'offer';
    send({
      type: 'pet:suggest',
      suggestionId,
      origin: 'discovery',
      skillId: null,
      sopReady: true,
      message: scenario.message,
      eligibleCount: scenario.drafts.length,
      traceId: null,
      choices: ['accept', 'not_now', 'never'],
      ...(scenario.workflowName ? { workflowName: scenario.workflowName } : {}), // T0027
      ...(scenario.workflowKey ? { workflowKey: scenario.workflowKey } : {}), // T0027
    });
  };

  const start = () => {
    resetState();
    phase = 'watching';
    send({ type: 'watch:state', watching: true });
    if (neverSuppressed) return;

    schedule(() => { // T0035: not sure yet, two guesses (+ the search)
      if (phase !== 'watching' || neverSuppressed) return;
      send({ type: 'pet:candidates', candidates: processes.slice(0, 2).map((p, i) => ({ key: p.key, name: p.name, apps: p.apps, p: MAYBE[i] })) });
    }, Math.round(scenario.offerAfterMs / 2));
    schedule(() => {
      if (phase !== 'watching' || neverSuppressed) return;
      send({ type: 'pet:candidates', candidates: [] }); // T0035: sure now
      offer();
    }, scenario.offerAfterMs + maybeHoldMs);
  };

  const stop = () => {
    resetState();
  };

  /**
   * @param {string} runId
   * @param {{ cancelled?: boolean }} [opts]
   */
  const finishRun = (runId, { cancelled = false } = {}) => {
    clearTimers();
    const handedBack = activeQuestionId ? 1 : 0;
    const remaining = cancelled
      ? phase === 'preflight'
        ? preflightDraftCount
        : Math.max(0, approvedTotal - verifiedCount - handedBack)
      : 0;
    const skipped = initialSkippedCount + remaining;
    const verified = verifiedCount;

    resetRunState();
    phase = 'done';
    doneRunId = runId;

    send({
      type: 'run:done',
      runId,
      verified,
      failed: 0,
      skipped,
      handedBack,
      canSave: verified >= 1,
    });

    // While "Save as skill?" is up, wait for the decision; otherwise go back to watching after a beat.
    if (verified >= 1) return;
    const doneHoldMs = scenario.doneHoldMs ?? DEFAULT_DONE_HOLD_MS;
    schedule(() => {
      if (phase !== 'done' || doneRunId !== runId) return;
      start();
    }, doneHoldMs);
  };

  /** @param {string} runId */
  const scheduleCurrentStep = (runId) => {
    if (phase !== 'running' || activeRunId !== runId || !currentLead) return;

    const steps = scenario.lead;
    if (currentStepIndex >= steps.length) {
      verifiedCount += 1;
      currentLead = null;
      currentStepIndex = 0;
      advanceQueue(runId);
      return;
    }

    const step = steps[currentStepIndex];
    schedule(() => {
      if (phase !== 'running' || activeRunId !== runId || !currentLead) return;

      const lead = currentLead;
      const isLastStep = currentStepIndex === steps.length - 1;
      const isAutoRuleLead = Boolean(
        scenario.park && lead.rowId === scenario.park.autoRowId && ruleSaved,
      );

      /** @type {BrainMsg} */
      const progressMsg = {
        type: 'run:progress',
        runId,
        done: verifiedCount,
        total: approvedTotal,
        label: `${step.label} · ${lead.name}`,
        target: step.target,
        parked: activeQuestionId ? 1 : 0,
        ...(isAutoRuleLead ? { note: 'used your rule' } : {}),
      };
      send(progressMsg);

      if (isLastStep) {
        verifiedCount += 1;
        currentLead = null;
        currentStepIndex = 0;
        advanceQueue(runId);
      } else {
        currentStepIndex += 1;
        scheduleCurrentStep(runId);
      }
    }, step.ms);
  };

  /** @param {string} runId */
  const advanceQueue = (runId) => {
    if (phase !== 'running' || activeRunId !== runId) return;

    waitToken += 1;
    const blocked = () => Boolean(activeQuestionId || activeRuleId);
    /** @type {typeof queue} */
    const deferred = [];
    while (queue.length > 0) {
      const nextLead = queue.shift();
      if (!nextLead) continue;

      // The lead that shows "used your rule" waits until the presenter has answered and approved the rule.
      if (scenario.park && nextLead.rowId === scenario.park.autoRowId && blocked()) {
        deferred.push(nextLead);
        continue;
      }

      if (scenario.park && !hasParked && nextLead.rowId === scenario.park.rowId) {
        hasParked = true;
        parkedLead = nextLead;
        const questionId = nextId('q');
        activeQuestionId = questionId;
        send({
          type: 'run:question',
          runId,
          questionId,
          rowId: nextLead.rowId,
          prompt: scenario.park.prompt,
          options: scenario.park.options.map((opt) => ({
            ...opt,
            evidence: [...opt.evidence],
          })),
        });
        continue;
      }

      currentLead = nextLead;
      currentStepIndex = 0;
      queue.push(...deferred);
      scheduleCurrentStep(runId);
      return;
    }

    queue = deferred;
    if (blocked()) {
      // Nothing else to do: wait for the answer or rule decision, then hand back what is still open.
      const token = waitToken;
      schedule(() => {
        // Count leads still waiting as skipped, like a cancel, so the totals add up.
        if (token === waitToken && phase === 'running' && activeRunId === runId && !currentLead) finishRun(runId, { cancelled: true });
      }, scenario.parkWaitMs ?? DEFAULT_PARK_WAIT_MS);
      return;
    }
    finishRun(runId);
  };

  /** Continue a run that was idle waiting on the presenter. */
  const resumeIfIdle = () => {
    if (phase === 'running' && activeRunId && !currentLead) advanceQueue(activeRunId);
  };

  // T0021: the notch home, faked so previews show it without a brain.
  /** @type {import('./protocol.ts').Home} */
  const home = {
    stats: { runs: 3, rowsDone: 21, secondsSaved: 47 * 60, since: now() - 3 * 86_400_000 },
    routines: [
      { id: 'message-a-lead', name: 'Message a lead', whenToUse: 'A lead in the sheet has no Status yet: search them, send the greeting, mark Sent', version: 2, steps: 7, apps: ['spreadsheet', 'browser'], savedAt: now() - 2 * 86_400_000 },
      { id: 'post-an-idea', name: 'Post an idea', whenToUse: 'A note in Post ideas is not marked ✅: post it and tick it off', version: 1, steps: 5, apps: ['spreadsheet', 'browser'], savedAt: now() - 3 * 3_600_000 },
    ],
    allowlist: { apps: { chrome: true, excel: true, notes: true }, origins: ['http://127.0.0.1:8790'], workbooks: ['leads.xlsx', 'leads-fresh-reordered.xlsx', 'notes:Post ideas'] },
    recording: { on: false },
  };
  const sendHome = () => send({ type: 'home:state', ...home });

  /** @param {PetMsg} petMsg */
  const receive = (petMsg) => {
    if (!petMsg || typeof petMsg !== 'object') return;

    switch (petMsg.type) {
      case 'home:get':
        sendHome();
        return;

      case 'allowlist:set':
        home.allowlist = petMsg.allowlist;
        sendHome();
        return;

      case 'record:toggle':
        home.recording = petMsg.recording
          ? { on: true, since: now(), count: 0 }
          : { on: false, count: home.recording.count ?? 0, path: 'recordings/demo.jsonl' };
        sendHome();
        return;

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

      case 'search:query': { // T0035: plain word overlap, enough for the demo
        const words = petMsg.query.toLowerCase().split(/[^a-z0-9äöüß]+/).filter((w) => w.length > 2);
        const hits = processes
          .map((p) => ({ p, n: words.filter((w) => p.words.toLowerCase().includes(w)).length }))
          .filter((h) => h.n > 0)
          .sort((a, b) => b.n - a.n)
          .slice(0, 4)
          .map(({ p, n }) => ({ key: p.key, name: p.name, apps: p.apps, p: Math.min(0.95, n / Math.max(words.length, 1)) }));
        send({ type: 'search:result', query: petMsg.query, hits });
        return;
      }

      case 'pet:pick': // T0035: the demo only knows how to do its own scenario; any pick offers that
        if (phase !== 'watching') return;
        clearTimers();
        send({ type: 'pet:candidates', candidates: [] });
        offer();
        return;

      case 'pet:choice': {
        if (
          phase !== 'offer' ||
          !activeSuggestionId ||
          petMsg.suggestionId !== activeSuggestionId
        ) {
          return;
        }
        if (petMsg.choice === 'not_now') { // X: straight back to the list (the two other best guesses + the search), still watching
          activeSuggestionId = null;
          clearTimers();
          phase = 'watching';
          send({ type: 'watch:state', watching: true });
          send({ type: 'pet:candidates', open: true, candidates: processes.slice(1, 3).map((p, i) => ({ key: p.key, name: p.name, apps: p.apps, p: MAYBE[i + 1] })) });
        } else if (petMsg.choice === 'never') {
          activeSuggestionId = null;
          clearTimers();
          neverSuppressed = true;
          phase = 'watching';
          send({ type: 'watch:state', watching: true });
        } else if (petMsg.choice === 'accept') {
          activeSuggestionId = null;
          clearTimers();
          const runId = nextId('r');
          activeRunId = runId;
          activeDraftVersion = 1;
          preflightDraftCount = scenario.drafts.length;
          phase = 'preflight';
          send({
            type: 'run:preflight',
            runId,
            draftVersion: activeDraftVersion,
            drafts: scenario.drafts.map((d) => ({ ...d, ...(d.fields ? { fields: { ...d.fields } } : {}) })), // T0027
            flagged: scenario.flagged.map((f) => ({ ...f })),
          });
        }
        return;
      }

      case 'run:approve': {
        if (
          phase !== 'preflight' ||
          !activeRunId ||
          petMsg.runId !== activeRunId ||
          petMsg.draftVersion !== activeDraftVersion
        ) {
          return;
        }
        const runId = activeRunId;
        const drafts = Array.isArray(petMsg.drafts) ? petMsg.drafts : [];
        const skippedSet = new Set(Array.isArray(petMsg.skippedIds) ? petMsg.skippedIds : []);
        const approved = drafts.filter((d) => !skippedSet.has(d.rowId));

        initialSkippedCount = skippedSet.size;
        approvedTotal = approved.length;
        verifiedCount = 0;
        queue = approved.map((d) => ({ ...d, ...(d.fields ? { fields: { ...d.fields } } : {}) })); // T0027
        currentLead = null;
        currentStepIndex = 0;
        parkedLead = null;
        hasParked = false;
        activeQuestionId = null;
        activeRuleId = null;
        ruleSaved = false;

        if (approvedTotal === 0) {
          finishRun(runId);
          return;
        }

        phase = 'running';
        advanceQueue(runId);
        return;
      }

      case 'run:answer': {
        if (
          (phase !== 'running' && phase !== 'paused') ||
          !activeRunId ||
          !activeQuestionId ||
          petMsg.runId !== activeRunId ||
          petMsg.questionId !== activeQuestionId
        ) {
          return;
        }
        const runId = activeRunId;
        activeQuestionId = null;
        if (parkedLead) {
          queue.unshift(parkedLead);
          parkedLead = null;
        }
        if (petMsg.scope === 'remember' && scenario.park) {
          const ruleId = nextId('rule');
          activeRuleId = ruleId;
          send({
            type: 'skill:rule-proposed',
            runId,
            ruleId,
            text: scenario.park.rule,
          });
        }
        resumeIfIdle();
        return;
      }

      case 'skill:rule-decision': {
        if (
          (phase !== 'running' && phase !== 'paused') ||
          !activeRunId ||
          !activeRuleId ||
          petMsg.runId !== activeRunId ||
          petMsg.ruleId !== activeRuleId
        ) {
          return;
        }
        activeRuleId = null;
        ruleSaved = petMsg.decision === 'save';
        resumeIfIdle();
        return;
      }

      case 'run:pause': {
        if (phase !== 'running' || !activeRunId || petMsg.runId !== activeRunId) return;
        clearTimers();
        waitToken += 1;
        phase = 'paused';
        send({ type: 'run:paused', runId: activeRunId, reason: petMsg.reason ?? 'stop' });
        return;
      }

      case 'run:cancel': {
        if (!activeRunId || petMsg.runId !== activeRunId) return;
        if (phase === 'running' || phase === 'paused' || phase === 'preflight') finishRun(activeRunId, { cancelled: true });
        return;
      }

      case 'run:resume': {
        if (phase !== 'paused' || !activeRunId || petMsg.runId !== activeRunId) return;
        phase = 'running';
        if (currentLead) scheduleCurrentStep(activeRunId);
        else advanceQueue(activeRunId);
        return;
      }

      case 'skills:decision': {
        // Saved or not, the pet goes back to watching; no new offer until the next routine (tray: Restart demo).
        if (phase !== 'done' || !doneRunId || petMsg.runId !== doneRunId) return;
        clearTimers();
        doneRunId = null;
        phase = 'watching';
        send({ type: 'watch:state', watching: true });
        return;
      }
    }
  };

  return { receive, start, stop };
}
