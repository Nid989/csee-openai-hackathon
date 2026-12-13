// T0035: the model sees a few likely processes but none for sure (under 90 %). The ear shows a marble
// and ×N; hovering the island opens this list: one row per process (app icon, name, apps, how likely),
// and a search field on top to describe a process in your own words. A pick opens the normal offer.
import { useEffect, useRef, useState } from 'react';
import type { Candidate, PetKind } from '../../shared/protocol';
import type { View } from '../lib/state';
import { host } from '../lib/host';
import { Marble } from '../pets/Marble';
import { AppGlyph } from './OfferCard';
import type { End } from '../lib/workflows';

export const MAYBE_W = 440;
const SEARCH_H = 34;
const ROW_H = 46;
const EMPTY_H = 46; // two lines: "nothing matches" says how to show it once
const MAX_ROWS = 4;

/** The rows the list shows: the hits for `query` while there is one, else the candidates. busy = still waiting for the brain. */
export function maybeRows(view: View, query: string): { rows: Candidate[]; from: 'candidate' | 'search'; busy: boolean } {
  const q = query.trim();
  if (!q) return { rows: (view.candidates ?? []).slice(0, MAX_ROWS), from: 'candidate', busy: false };
  const answered = view.search?.query === q;
  return { rows: answered ? view.search!.hits.slice(0, MAX_ROWS) : [], from: 'search', busy: !answered };
}

/** The query as the empty line quotes it: short enough that the line stays at two rows. */
const clip = (q: string) => (q.length > 40 ? `${q.slice(0, 39)}…` : q);

/** Panel height below the ear row. */
export function maybeH(rows: number): number {
  return 8 + SEARCH_H + 8 + (rows ? rows * ROW_H : EMPTY_H) + 12;
}

export function MaybeList({ view, pet, query, onType, onSubmit, onPick, onClose }: {
  view: View; pet: PetKind;
  /** What the search field holds (the overlay keeps it, so the island can size itself). */
  query: string; onType: (text: string) => void;
  /** Enter: the words go to the brain, which offers a stored workflow or plans a new task (T0034 "Other"). */
  onSubmit: (text: string) => void;
  onPick: (key: string, from: 'candidate' | 'search') => void;
  /** Esc in an empty search field. */
  onClose: () => void;
}) {
  const { rows, from, busy: searching } = maybeRows(view, query);
  const [planning, setPlanning] = useState(''); // the words sent with Enter, until the answer comes
  // the brain answers "nothing runs here" with an empty search result for these words; an offer closes the list anyway
  useEffect(() => { if (planning && view.search?.query === planning && !view.search.hits.length) setPlanning(''); }, [view.search, planning]);
  useEffect(() => { if (!planning) return; const t = setTimeout(() => setPlanning(''), 30000); return () => clearTimeout(t); }, [planning]);
  useEffect(() => { if (planning && planning !== query.trim()) setPlanning(''); }, [query, planning]);
  const busy = searching || !!planning;
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => () => host.setFocus(false), []); // never leave the overlay holding the keyboard
  const empty = !query.trim() ? 'Not sure yet: say what to do, then Enter' : planning ? 'Making a plan…' : busy ? 'Looking…' : `I can’t do “${clip(query.trim())}” here. Show me once: do it by hand while I watch, and I’ll learn the steps.`;

  return (
    <div className="maybe">
      <form className="maybe-search" onSubmit={(e) => { e.preventDefault(); const t = query.trim(); if (t && !planning) { setPlanning(t); onSubmit(t); } }}>
        <SearchGlyph />
        <input ref={input} value={query} placeholder="Other: say what to do, then Enter" spellCheck={false}
          onChange={(e) => onType(e.target.value)}
          onFocus={() => host.setFocus(true)} onBlur={() => host.setFocus(false)}
          onKeyDown={(e) => {
            if (e.key !== 'Escape') return;
            e.stopPropagation();
            if (query) onType(''); else { input.current?.blur(); onClose(); }
          }} />
        {busy && <Marble size={14} theme={pet} spinning />}
      </form>

      {rows.length ? (
        <ul className="maybe-rows" aria-label={from === 'search' ? 'Search results' : 'Processes this might be'}>
          {rows.map((c, i) => (
            <li key={c.key} style={{ animationDelay: `${i * 0.04}s` }}>
              <button type="button" className="maybe-row" onClick={() => onPick(c.key, from)} title={`Open ${c.name}`}>
                <AppIcon app={c.apps[c.apps.length - 1] ?? 'browser'} />
                <span className="maybe-main">
                  <span className="maybe-name">{c.name}</span>
                  <span className="maybe-apps">
                    {c.apps.map((a, j) => <span key={`${a}-${j}`} className="maybe-app">{j > 0 && <i aria-hidden="true">→</i>}<AppGlyph app={a} /></span>)}
                    <span className="maybe-bar" aria-hidden="true"><i style={{ width: `${Math.round(c.p * 100)}%` }} /></span>
                  </span>
                </span>
                <span className="maybe-p">{Math.round(c.p * 100)}%</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="maybe-empty" role="status">{empty}</p>
      )}
    </div>
  );
}

/** The ear: a marble and how many processes it might be. */
export function MaybeEar({ n, pet, open }: { n: number; pet: PetKind; open: boolean }) {
  return (
    <span key={n} className={`ear-maybe ${open ? 'is-open' : ''}`} role="status" aria-label={`Might be ${n} processes`} title="Not sure yet: hover to see what it might be">
      <Marble size={13} theme={pet} spinning={false} />
      <span className="ear-maybe-n">×{n}</span>
    </span>
  );
}

/** The program or website the work happens in (the workflow's last app), as a small app icon. */
function AppIcon({ app }: { app: End }) {
  const name = app === 'sheet' ? 'Spreadsheet' : app === 'pdf' ? 'PDF' : 'Website';
  return <span className={`maybe-icon app-${app}`} title={name} aria-label={name}><AppGlyph app={app} /></span>;
}

function SearchGlyph() {
  return <svg className="maybe-search-glyph" width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><circle cx="6" cy="6" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.5" /><path d="M9.5 9.5 13 13" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>;
}
