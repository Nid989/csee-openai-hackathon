// npm run dev [-- --mode=stage]: hot reload for the pet.
//  - renderer (React): vite rebuilds on every save, the window reloads itself (PET_DEV=1 in main.ts)
//  - main + preload: esbuild rebuilds on every save, Electron restarts
import { spawn } from 'node:child_process';
import { build as viteBuild } from 'vite';
import { context } from 'esbuild';

const electronArgs = ['.', ...(process.argv.slice(2).length ? process.argv.slice(2) : ['--mode=overlay'])];
const common = { bundle: true, platform: 'node', target: 'node22', external: ['electron'], logLevel: 'warning' };

let child = null;
let quitting = false;
let restart = null;

function start() {
  child = spawn(electronBin(), electronArgs, { stdio: 'inherit', env: { ...process.env, PET_DEV: '1' } });
  child.on('exit', (code) => {
    if (child && !restart && !quitting) { // the user quit the app: stop the dev loop too
      quitting = true;
      process.exit(code ?? 0);
    }
  });
}
function electronBin() { return process.platform === 'win32' ? 'node_modules/.bin/electron.cmd' : 'node_modules/.bin/electron'; }

function reload() {
  if (quitting) return;
  clearTimeout(restart);
  restart = setTimeout(() => {
    restart = null;
    if (!child) return start();
    const old = child;
    child = null;
    old.once('exit', start);
    old.kill();
  }, 150);
}

const hot = { name: 'hot', setup(b) { let first = true; b.onEnd((r) => { if (first) { first = false; return; } if (!r.errors.length) { console.log('[dev] main/preload rebuilt, restarting Electron'); reload(); } }); } };
const main = await context({ ...common, entryPoints: ['src/main/main.ts'], outfile: 'dist/main/main.js', format: 'esm', plugins: [hot] });
const preload = await context({ ...common, entryPoints: ['src/preload/preload.ts'], outfile: 'dist/preload/preload.cjs', format: 'cjs', plugins: [hot] });
await Promise.all([main.watch(), preload.watch()]);

// Renderer: watch build. The first bundle must exist before Electron starts.
const watcher = await viteBuild({ build: { watch: {} }, logLevel: 'warn' });
await new Promise((resolve) => {
  watcher.on('event', (e) => {
    if (e.code === 'BUNDLE_END') { resolve(); e.result?.close?.(); }
    if (e.code === 'ERROR') console.error('[dev] renderer build error:', e.error?.message ?? e.error);
  });
});
console.log('[dev] watching src/, Electron starts now (save a file to see it reload)');
start();

for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { quitting = true; child?.kill(); process.exit(0); });
