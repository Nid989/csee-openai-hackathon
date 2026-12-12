// The only bridge between the sandboxed renderer and the main process.
import { contextBridge, ipcRenderer } from 'electron';

type Listener = (...args: any[]) => void;
const on = (channel: string) => (fn: Listener) => {
  const handler = (_e: unknown, ...args: any[]) => fn(...args);
  ipcRenderer.on(channel, handler);
  return () => ipcRenderer.removeListener(channel, handler);
};

contextBridge.exposeInMainWorld('petHost', {
  setHit: (hit: boolean) => ipcRenderer.send('overlay:hit', hit),
  setRects: (rects: number[][]) => ipcRenderer.send('overlay:rects', rects),
  setRunActive: (active: boolean) => ipcRenderer.send('run:active', active),
  setFocus: (on: boolean) => ipcRenderer.send('overlay:focus', on),
  setPet: (pet: string) => ipcRenderer.send('pet:set', pet),
  watchChanged: (watching: boolean) => ipcRenderer.send('watch:changed', watching),
  onPet: on('pet:set'),
  onWatch: on('watch:set'),
  onEscape: on('run:escape'),
  onRestart: on('demo:restart'),
  onReview: on('review:open'),
  onDetailed: on('cards:detailed'),
  onHover: on('overlay:hover'),
  // T0020: the notch settings panel
  detailedChanged: (on: boolean) => ipcRenderer.send('settings:detailed', on),
  quit: () => ipcRenderer.send('settings:quit'),
});
