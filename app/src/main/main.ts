// Electron main process for the notch pet.
// --mode=overlay (default): a transparent, click-through panel over the whole primary display,
//   drawn above the menu bar so the black island grows out of the hardware notch.
// --mode=stage: a normal 1440x1000 window that shows the pet on a mock desktop, for testing and screenshots.
import { app, BrowserWindow, Menu, Tray, globalShortcut, ipcMain, nativeImage, screen } from 'electron';
import { execFile } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { trayItems, type SettingsState } from '../shared/settings'; // T0020

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, '..', '..');
const mode = process.argv.find((a) => a.startsWith('--mode='))?.slice(7) === 'stage' ? 'stage' : 'overlay';
const shootDir = process.argv.find((a) => a.startsWith('--shoot='))?.slice(8);
const tokenArg = process.argv.find((a) => a.startsWith('--token='))?.slice(8) ?? process.env.PET_TOKEN;
const notchArg = process.argv.find((a) => a.startsWith('--notch='))?.slice(8);
const petArg = process.argv.find((a) => a.startsWith('--pet='))?.slice(6);

type PetKind = 'felix' | 'pip' | 'clippy';
let pet: PetKind = petArg === 'pip' || petArg === 'clippy' ? petArg : 'felix';
let watching = true;
let win: BrowserWindow | null = null;
let tray: Tray | null = null;
let escRegistered = false;

function createWindow() {
  const display = screen.getPrimaryDisplay();
  const { bounds, workArea } = display;
  const menuBar = Math.max(24, workArea.y - bounds.y);
  const query: Record<string, string> = { mode, pet, menuBar: String(menuBar), ...(notchArg ? { notch: notchArg } : {}), ...(tokenArg ? { token: tokenArg } : {}) };

  if (mode === 'stage') {
    win = new BrowserWindow({
      width: 1440, height: 1000, useContentSize: true, title: 'Pet stage', backgroundColor: '#0b0d16',
      webPreferences: { preload: path.join(root, 'dist/preload/preload.cjs'), contextIsolation: true, sandbox: true },
    });
  } else {
    win = new BrowserWindow({
      x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height,
      frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: false,
      resizable: false, movable: false, minimizable: false, maximizable: false, fullscreenable: false,
      skipTaskbar: true, alwaysOnTop: true, focusable: false, show: false, enableLargerThanScreen: true, roundedCorners: false,
      ...(process.platform === 'darwin' ? { type: 'panel' as const } : {}),
      webPreferences: { preload: path.join(root, 'dist/preload/preload.cjs'), contextIsolation: true, sandbox: true },
    });
    win.setAlwaysOnTop(true, 'screen-saver');
    win.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true, skipTransformProcessType: true });
    win.setIgnoreMouseEvents(true, { forward: true });
    win.setBounds(bounds);
    win.once('ready-to-show', () => win?.showInactive());
    startHitPoll();
  }

  win.on('closed', () => { win = null; });
  if (shootDir) return shoot(win, query, shootDir);
  win.loadFile(path.join(root, 'dist/renderer/index.html'), { query });
  if (process.env.PET_DEV === '1') watchRenderer(win); // npm run dev: reload when vite rebuilds
}

// npm run dev only: reload the window whenever vite rewrites dist/renderer.
async function watchRenderer(w: BrowserWindow) {
  const { watch } = await import('node:fs');
  let timer: NodeJS.Timeout | undefined;
  const watcher = watch(path.join(root, 'dist'), { recursive: true }, (_event, file) => {
    if (!file?.startsWith('renderer')) return;
    clearTimeout(timer);
    timer = setTimeout(() => { if (!w.isDestroyed()) w.webContents.reloadIgnoringCache(); }, 300);
  });
  w.on('closed', () => watcher.close());
}

// npm run shoot: one PNG per state and pet, for reviews without clicking through the app.
async function shoot(w: BrowserWindow, query: Record<string, string>, dir: string) {
  const { mkdir, writeFile } = await import('node:fs/promises');
  await mkdir(dir, { recursive: true });
  const only = process.env.PET_SHOOT_ONLY?.split(','); // T0031: e.g. PET_SHOOT_ONLY=watching,offer-crm
  for (const p of ['felix', 'pip', 'clippy']) {
    for (const preview of ['watching', 'studying', 'learning', 'offer', 'preparing', 'preflight', 'working', 'parked', 'rule', 'paused', 'done', 'review', 'review-frames', 'not-now', 'off', 'hover', 'nudge', 'settings', 'settings-start', 'settings-apps', 'settings-routines', 'settings-settings', 'offer-crm', 'offer-recorded', 'preflight-crm', 'settings-grouped', 'forecast', 'forecast-cv', 'quiet', 'forecast-acting', 'forecast-ask'].filter((v) => !only || only.includes(v))) { // T0020: settings panel, T0021: its tabs, T0027: workflow states
      await w.loadFile(path.join(root, 'dist/renderer/index.html'), { query: { ...query, pet: p, preview } });
      await new Promise((r) => setTimeout(r, 1400));
      const img = await w.webContents.capturePage();
      await writeFile(path.join(dir, `${mode}-${p}-${preview}.png`), img.toPNG());
    }
  }
  app.quit();
}

function send(channel: string, ...args: unknown[]) {
  win?.webContents.send(channel, ...args);
}

function setWatching(next: boolean) {
  watching = next;
  send('watch:set', watching);
  buildTray();
}

// While Assist me is on, the pet shows the icon of the app in front for a moment (renderer: host.onFront).
// lsappinfo needs no permission prompt; the icon comes from the app bundle itself.
let frontPath = '';
const frontIcons = new Map<string, string>();
const lsappinfo = (args: string[]) => new Promise<string>((resolve) => execFile('lsappinfo', args, { timeout: 1500 }, (err, out) => resolve(err ? '' : out)));
function startFrontPoll() {
  if (process.platform !== 'darwin') return;
  let busy = false;
  setInterval(async () => {
    if (!watching) { frontPath = ''; return; } // on again: the app in front is news once more
    if (busy || !win || win.isDestroyed()) return;
    busy = true;
    try {
      const asn = (await lsappinfo(['front'])).trim();
      const info = asn ? await lsappinfo(['info', asn]) : '';
      const bundle = /bundle path="([^"]+)"/.exec(info)?.[1];
      if (!bundle || bundle === frontPath || process.execPath.startsWith(bundle)) return; // nothing new, or the pet itself
      frontPath = bundle;
      if (!frontIcons.has(bundle)) frontIcons.set(bundle, (await app.getFileIcon(bundle, { size: 'normal' })).toDataURL());
      if (frontPath === bundle) send('app:front', { name: /^"([^"]+)"/.exec(info)?.[1] ?? path.basename(bundle, '.app'), icon: frontIcons.get(bundle) });
    } catch { /* no icon this time: the pet just keeps reading */ } finally { busy = false; }
  }, 1000);
}

function setPet(next: PetKind) {
  pet = next;
  send('pet:set', pet);
  buildTray();
}

function buildTray() {
  if (!tray) {
    const icon = nativeImage.createFromPath(path.join(root, 'assets/tray.png'));
    tray = new Tray(icon);
    tray.setToolTip('Pet');
  }
  // T0020: the menu comes from the settings registry, the notch panel shows the same list.
  const state: SettingsState = { watching, pet };
  tray.setContextMenu(Menu.buildFromTemplate(trayItems(state, {
    toggle: (_id, next) => setWatching(next),
    choose: (_id, value) => setPet(value),
    action: () => app.quit(),
  })));
}

// The renderer tells us when the pointer is over something clickable, so the rest stays click-through.
// Renderer pointer events get lost after Space switches or sleep, so main also polls the cursor
// against the clickable rects the renderer reports (the openpets pattern).
let rects: number[][] = [];
let ignoring = true;
let hovered = -1;
function setIgnore(ignore: boolean) {
  if (ignore === ignoring || !win) return;
  ignoring = ignore;
  win.setIgnoreMouseEvents(ignore, { forward: true });
}
function startHitPoll() {
  const timer = setInterval(() => {
    if (!win || win.isDestroyed()) return clearInterval(timer);
    const p = screen.getCursorScreenPoint();
    const b = win.getBounds();
    const x = p.x - b.x, y = p.y - b.y;
    const at = rects.findIndex(([rx, ry, rw, rh]) => x >= rx && x <= rx + rw && y >= ry && y <= ry + rh);
    setIgnore(at < 0);
    // A non-activating panel gets no reliable :hover, so the renderer learns it from here.
    if (at !== hovered) { hovered = at; send('overlay:hover', at); }
  }, 50);
}
ipcMain.on('overlay:rects', (_e, r: number[][]) => { rects = r; });
ipcMain.on('overlay:hit', (_e, hit: boolean) => {
  if (mode === 'overlay') setIgnore(!hit);
});

// Esc stops the pet, but only while it is acting or asking, so Esc keeps working in other apps otherwise.
ipcMain.on('run:active', (_e, active: boolean) => {
  if (active && !escRegistered) {
    escRegistered = globalShortcut.register('Escape', () => send('run:escape'));
  } else if (!active && escRegistered) {
    globalShortcut.unregister('Escape');
    escRegistered = false;
  }
});

// The overlay never takes focus (it must not steal typing), except while the CUA ask card's text box is in use.
ipcMain.on('overlay:focus', (_e, on: boolean) => {
  if (!win || win.isDestroyed() || mode !== 'overlay') return;
  win.setFocusable(on);
  if (on) { app.focus({ steal: true }); win.focus(); } else win.blur();
});

ipcMain.handle('pet:get', () => pet);
ipcMain.on('pet:set', (_e, next: PetKind) => setPet(next));
ipcMain.on('watch:changed', (_e, next: boolean) => { watching = next; buildTray(); });
// T0020: the notch panel changes settings in the renderer and tells main, so the tray follows.
ipcMain.on('settings:quit', () => app.quit());

app.whenReady().then(() => {
  if (process.platform === 'darwin' && mode === 'overlay') app.dock?.hide();
  createWindow();
  buildTray();
  if (!shootDir) startFrontPoll();
  globalShortcut.register('CommandOrControl+Shift+.', () => setWatching(!watching));
  screen.on('display-metrics-changed', () => {
    if (mode === 'overlay' && win) win.setBounds(screen.getPrimaryDisplay().bounds);
  });
});

app.on('will-quit', () => globalShortcut.unregisterAll());
app.on('window-all-closed', () => app.quit());
