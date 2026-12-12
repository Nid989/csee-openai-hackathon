// T0021: the notch's fun KPIs, computed from the brain's totals (brain/home.py Stats).
import type { SavedRoutine, Stats } from './protocol';

export interface Kpi { icon: string; value: string; label: string }

export const COFFEE_S = 300; // one coffee break, ~5 min
export const EPISODE_S = 22 * 60; // one sitcom episode

/** 0 → "0 min", 47 min → "47 min", 72 min → "1 h 12 min", 3 h → "3 h". */
export function duration(seconds: number): string {
  const min = Math.floor(Math.max(0, seconds) / 60);
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Three tiles: time saved, coffees, and one fun line that fits the numbers best. Empty before the first run. */
export function kpis(stats: Stats | undefined, routines: SavedRoutine[] = []): Kpi[] {
  const s = stats?.secondsSaved ?? 0;
  if (!stats || (stats.runs === 0 && s === 0)) return [];
  const coffees = Math.floor(s / COFFEE_S);
  const episodes = Math.floor(s / EPISODE_S);
  const fun: Kpi = episodes >= 1
    ? { icon: '📺', value: String(episodes), label: episodes === 1 ? 'episode you could have watched' : 'episodes you could have watched' }
    : stats.rowsDone > 0
      ? { icon: '✍️', value: String(stats.rowsDone), label: `${stats.rowsDone === 1 ? 'row' : 'rows'}, zero typos` }
      : { icon: '🧠', value: String(routines.length), label: `${routines.length === 1 ? 'routine' : 'routines'} learned` };
  return [
    { icon: '⏱', value: duration(s), label: `saved in ${plural(stats.runs, 'run')}` },
    { icon: '☕', value: String(coffees), label: coffees === 1 ? 'coffee you could have had' : 'coffees you could have had' },
    fun,
  ];
}

/** "just now", "5 min ago", "3 h ago", "2 d ago". */
export function ago(ms: number, now = Date.now()): string {
  const min = Math.floor((now - ms) / 60_000);
  if (min < 1) return 'just now';
  if (min < 60) return `${min} min ago`;
  const h = Math.floor(min / 60);
  return h < 24 ? `${h} h ago` : `${Math.floor(h / 24)} d ago`;
}
