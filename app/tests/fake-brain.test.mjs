import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';
import { WebSocket } from 'ws';

const APP_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function startFakeBrainProcess() {
  const child = spawn(process.execPath, ['scripts/fake-brain.mjs', '--fast', '--port', '0'], {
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
  it('runs on a random port with --fast and walks offer -> take_over -> question', async () => {
    const { child, ready } = startFakeBrainProcess();
    /** @type {WebSocket | null} */
    let ws = null;

    try {
      const { port } = await ready;
      ws = new WebSocket(`ws://127.0.0.1:${port}/pet`);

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
      assert.equal(suggest.remaining, 24);

      ws.send(
        JSON.stringify({
          type: 'pet:choice',
          suggestionId: suggest.suggestionId,
          traceId: null,
          choice: 'take_over',
        }),
      );

      const question = await waitFor((m) => m.type === 'run:question');
      assert.equal(question.remaining, 23);

      const progress = received.filter((m) => m.type === 'run:progress' && m.runId === question.runId);
      assert.equal(progress.length, 3);
      assert.deepEqual(
        progress.map((p) => p.label),
        ['Copying name', 'Pasting message', 'Ready to send'],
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
