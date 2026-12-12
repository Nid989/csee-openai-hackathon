import { WebSocketServer } from 'ws';
import { readFileSync } from 'node:fs'; // T0032
import { createEngine } from '../src/shared/engine.js';
import { SCENARIOS } from '../src/shared/scenario.js'; // T0027

/**
 * @typedef {import('../src/shared/protocol.ts').BrainMsg} BrainMsg
 * @typedef {import('../src/shared/protocol.ts').PetMsg} PetMsg
 */

const HOST = '127.0.0.1';
const PATH = '/pet';
const DEFAULT_PORT = 8787;

/**
 * @param {string[]} argv
 */
function parseArgs(argv) {
  let fast = false;
  let port = DEFAULT_PORT;
  let flow = 'outreach'; // T0027
  let steps = ''; // T0032: folder with steps.json + JPEGs (see use cases/crm/workflow)
  let maybe = false; // T0035: hold the guesses 20 s before the sure offer

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--fast') {
      fast = true;
    } else if (arg === '--port' && i + 1 < argv.length) {
      port = Number(argv[++i]);
    } else if (arg.startsWith('--port=')) {
      port = Number(arg.slice('--port='.length));
    } else if (arg === '--flow' && i + 1 < argv.length) { // T0027
      flow = argv[++i];
    } else if (arg.startsWith('--flow=')) { // T0027
      flow = arg.slice('--flow='.length);
    } else if (arg === '--steps' && i + 1 < argv.length) { // T0032
      steps = argv[++i];
    } else if (arg === '--maybe') { // T0035
      maybe = true;
    } else if (arg === '--help' || arg === '-h') {
      printUsage();
      process.exit(0);
    } else {
      console.error(`Unknown argument: ${arg}`);
      printUsage();
      process.exit(1);
    }
  }

  if (!Number.isInteger(port) || port < 0 || port > 65535) {
    console.error(`Invalid port: ${port}`);
    printUsage();
    process.exit(1);
  }

  if (!Object.hasOwn(SCENARIOS, flow)) { // T0027
    console.error(`Unknown flow: ${flow}`);
    printUsage();
    process.exit(1);
  }

  return { fast, port, flow, steps, maybe };
}

function printUsage() {
  console.log('Usage: node scripts/fake-brain.mjs [--fast] [--port N] [--flow outreach|crm] [--steps DIR] [--maybe]');
  console.log('  --maybe   Keep the unsure guesses (marble ×N) 20 s before the sure offer'); // T0035
  console.log('  --fast    Divide all scenario timings by 10');
  console.log('  --flow F  Scenario: outreach (default) or crm (Leads → CRM)'); // T0027
  console.log(`  --port N  Port to listen on (default ${DEFAULT_PORT})`);
}

/**
 * @param {(typeof SCENARIOS)[keyof typeof SCENARIOS]} base // T0027
 * @param {number} factor
 */
function scaleScenario(base, factor) {
  const scale = (/** @type {number} */ ms) => Math.max(1, Math.round(ms / factor));
  return {
    ...base,
    offerAfterMs: scale(base.offerAfterMs),
    lead: base.lead.map((entry) => ({
      ...entry,
      ms: scale(entry.ms),
    })),
    doneHoldMs: scale(base.doneHoldMs),
    muteMs: scale(base.muteMs),
  };
}

const { fast, port, flow, steps: stepsDir, maybe } = parseArgs(process.argv.slice(2));

// T0032: offers carry the steps + screenshots recorded from a real run (same shape the brain sends, brain/step_shots.py)
let stepPack = null;
if (stepsDir) {
  const meta = JSON.parse(readFileSync(`${stepsDir}/steps.json`, 'utf8'));
  stepPack = {
    steps: meta.map((m) => ({ label: m.label, app: m.app ?? 'browser' })),
    frames: meta.map((m) => `data:image/jpeg;base64,${readFileSync(`${stepsDir}/${m.file}`).toString('base64')}`),
  };
  console.log(`offers carry ${stepPack.steps.length} recorded steps from ${stepsDir}`);
}
const scenario = fast ? scaleScenario(SCENARIOS[/** @type {keyof typeof SCENARIOS} */ (flow)], 10) : SCENARIOS[/** @type {keyof typeof SCENARIOS} */ (flow)]; // T0027

const wss = new WebSocketServer({ host: HOST, port, path: PATH });
let connSeq = 0;

wss.on('connection', (ws, req) => {
  const connId = ++connSeq;
  const pathname = (req.url ?? PATH).split('?')[0] || PATH;
  console.log(`[#${connId}] connected ${pathname}`);

  const engine = createEngine({
    scenario,
    maybeHoldMs: maybe ? 20_000 : 0, // T0035
    send: (/** @type {BrainMsg} */ brainMsg) => {
      const line = JSON.stringify(stepPack && brainMsg.type === 'pet:suggest' ? { ...brainMsg, ...stepPack } : brainMsg); // T0032
      console.log(`[#${connId} ->] ${line}`);
      if (ws.readyState === ws.OPEN) {
        ws.send(line);
      }
    },
  });

  ws.on('message', (data) => {
    const raw = data.toString().replace(/\s+/g, ' ').trim();
    console.log(`[#${connId} <-] ${raw}`);
    try {
      /** @type {PetMsg} */
      const petMsg = JSON.parse(raw);
      engine.receive(petMsg);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      console.error(`[#${connId} !] invalid JSON: ${msg}`);
    }
  });

  ws.on('close', () => {
    engine.stop();
    console.log(`[#${connId}] disconnected`);
  });

  ws.on('error', (err) => {
    engine.stop();
    console.error(`[#${connId} !] ws error: ${err.message}`);
  });

  engine.start();
});

wss.on('listening', () => {
  const addr = wss.address();
  const actualPort = typeof addr === 'object' && addr ? addr.port : port;
  console.log(`fake-brain listening on ws://${HOST}:${actualPort}${PATH} (fast=${fast}, flow=${flow})`);
  printUsage();
  console.log('Press Ctrl+C to stop.');
});

wss.on('error', (err) => {
  console.error(`fake-brain server error: ${err.message}`);
  process.exit(1);
});

let shuttingDown = false;
const shutdown = () => {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log('\nStopping fake-brain...');
  for (const client of wss.clients) {
    client.close(1001, 'server shutting down');
    setTimeout(() => {
      if (client.readyState !== client.CLOSED) client.terminate();
    }, 100).unref();
  }
  wss.close(() => {
    process.exit(0);
  });
};

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
