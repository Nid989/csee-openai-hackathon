import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';
import { WebSocket } from 'ws';

const APP_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function startFakeBrainProcess(extraArgs = []) { // T0027
  const child = spawn(process.execPath, ['scripts/fake-brain.mjs', '--fast', '--port', '0', ...extraArgs], {
    cwd: APP_DIR,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  const ready = new Promise((resolveReady, rejectReady) => {
    let stdout = '';
    let stderr = '';

    child.stdout.on('data', (chunk) => {
      stdout += chunk.toString();
      const match = stdout.match(/ws:\/\/127\.0\.0\.1:(\d+)\/pet/);
      if (match) {
        resolveReady({ port: Number(match[1]) });
      }
    });

    child.stderr.on('data', (chunk) => {
      stderr += chunk.toString();
    });

    child.once('error', rejectReady);
    child.once('exit', (code) => {
      rejectReady(new Error(`fake-brain exited early (${code}): ${stderr || stdout}`));
    });
  });

  return { child, ready };
}

describe('fake-brain CLI', () => {
  it('runs on a random port with --fast, accepts ?token=, and walks full new protocol flow', async () => {
    const { child, ready } = startFakeBrainProcess();
    /** @type {WebSocket | null} */
    let ws = null;

    try {
      const { port } = await ready;
      ws = new WebSocket(`ws://127.0.0.1:${port}/pet?token=test-launch-token`);

      /** @type {any[]} */
      const received = [];
      /** @type {((msg: any) => void) | null} */
      let waiter = null;

      ws.on('message', (data) => {
        const msg = JSON.parse(data.toString());
        received.push(msg);
        if (waiter) {
          const resolveWait = waiter;
          waiter = null;
          resolveWait(msg);
        }
      });

      await new Promise((resolveOpen, rejectOpen) => {
        ws.once('open', resolveOpen);
        ws.once('error', rejectOpen);
      });

      const waitFor = async (predicate, timeoutMs = 5000) => {
        const deadline = Date.now() + timeoutMs;
        while (true) {
          const match = received.find(predicate);
          if (match) return match;
          const left = deadline - Date.now();
          if (left <= 0) {
            throw new Error(`Timed out waiting for message; received: ${JSON.stringify(received)}`);
          }
          await new Promise((resolveNext, rejectNext) => {
            const timer = setTimeout(() => {
              waiter = null;
              rejectNext(new Error('Timed out waiting for ws message'));
            }, left);
            waiter = (msg) => {
              clearTimeout(timer);
              resolveNext(msg);
            };
          });
        }
      };

      const watchMsg = await waitFor((m) => m.type === 'watch:state');
      assert.equal(watchMsg.watching, true);

      const suggest = await waitFor((m) => m.type === 'pet:suggest');
      assert.equal(suggest.origin, 'discovery');
      assert.equal(suggest.eligibleCount, 8);
      assert.deepEqual(suggest.choices, ['accept', 'not_now', 'never']);

      ws.send(
        JSON.stringify({
          type: 'pet:choice',
          suggestionId: suggest.suggestionId,
          traceId: null,
          choice: 'accept',
        }),
      );

      const preflight = await waitFor((m) => m.type === 'run:preflight');
      assert.equal(preflight.draftVersion, 1);
      assert.equal(preflight.drafts.length, 8);
      assert.equal(preflight.flagged.length, 1);

      ws.send(
        JSON.stringify({
          type: 'run:approve',
          runId: preflight.runId,
          draftVersion: preflight.draftVersion,
          drafts: preflight.drafts,
          skippedIds: ['r9'],
        }),
      );

      const question = await waitFor((m) => m.type === 'run:question' && m.runId === preflight.runId);
      assert.equal(question.rowId, 'r4');

      // Wait for at least one progress message while parked=1, then answer with remember
      const parkedProgress = await waitFor(
        (m) => m.type === 'run:progress' && m.runId === preflight.runId && m.parked === 1,
      );
      assert.equal(parkedProgress.done, 1);

      ws.send(
        JSON.stringify({
          type: 'run:answer',
          runId: preflight.runId,
          questionId: question.questionId,
          pick: 'p1',
          scope: 'remember',
        }),
      );

      const ruleProposed = await waitFor(
        (m) => m.type === 'skill:rule-proposed' && m.runId === preflight.runId,
      );

      ws.send(
        JSON.stringify({
          type: 'skill:rule-decision',
          runId: preflight.runId,
          ruleId: ruleProposed.ruleId,
          decision: 'save',
        }),
      );

      const done = await waitFor((m) => m.type === 'run:done' && m.runId === preflight.runId);
      assert.deepEqual(done, {
        type: 'run:done',
        runId: preflight.runId,
        verified: 7,
        failed: 0,
        skipped: 1,
        handedBack: 0,
        canSave: true,
      });

      const lenaMsgs = received.filter(
        (m) =>
          m.type === 'run:progress' &&
          m.runId === preflight.runId &&
          m.label.endsWith('Lena Fischer'),
      );
      assert.equal(lenaMsgs.length, 3);
      assert.ok(lenaMsgs.every((m) => m.note === 'used your rule'));

      const watchCountBefore = received.filter((m) => m.type === 'watch:state').length;
      ws.send(
        JSON.stringify({
          type: 'skills:decision',
          runId: preflight.runId,
          decision: 'save',
        }),
      );

      await waitFor(
        () => received.filter((m) => m.type === 'watch:state').length > watchCountBefore,
      );
    } finally {
      if (ws && ws.readyState === ws.OPEN) {
        ws.close();
      }
      const exitPromise = new Promise((resolveExit) => {
        child.once('exit', (code, signal) => resolveExit({ code, signal }));
      });
      child.kill('SIGINT');
      const { code } = await exitPromise;
      assert.equal(code, 0);
    }
  });
});

// T0027
describe('fake-brain CLI --flow crm', () => {
  it('offers the Leads → CRM workflow with form-fill drafts', async () => {
    const { child, ready } = startFakeBrainProcess(['--flow', 'crm']);
    /** @type {WebSocket | null} */
    let ws = null;
    try {
      const { port } = await ready;
      ws = new WebSocket(`ws://127.0.0.1:${port}/pet`);
      const suggest = await new Promise((resolveMsg, rejectMsg) => {
        const timer = setTimeout(() => rejectMsg(new Error('no pet:suggest')), 5000);
        ws.on('message', (data) => {
          const msg = JSON.parse(data.toString());
          if (msg.type === 'pet:suggest') {
            clearTimeout(timer);
            resolveMsg(msg);
          }
        });
      });
      assert.equal(suggest.workflowName, 'Leads → CRM');
      assert.equal(suggest.workflowKey, 'sheet|crm|click:save-contact');
    } finally {
      if (ws && ws.readyState === ws.OPEN) ws.close();
      const exitPromise = new Promise((resolveExit) => child.once('exit', (code) => resolveExit(code)));
      child.kill('SIGINT');
      assert.equal(await exitPromise, 0);
    }
  });
});
