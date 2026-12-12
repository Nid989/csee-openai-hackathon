// T0027: which workflow the pet means. Pure helpers for the offer card, the preflight and the Routines tab.
import type { Draft, SavedRoutine } from '../../shared/protocol';

export type End = 'sheet' | 'pdf' | 'browser';

/** Source and destination icons from a name like "Leads → CRM" or "Invoices → ERP". */
export function workflowEnds(name: string): { from: End; to: End } {
  const [src = ''] = name.split('→').map((p) => p.trim().toLowerCase());
  return { from: /invoice|pdf/.test(src) ? 'pdf' : 'sheet', to: 'browser' };
}

export interface RoutineGroup { key: string | null; name: string | null; routines: SavedRoutine[] }

/** Routines with the same workflowKey share a group, headed by its workflowName; order of first appearance.
 *  Routines without a key form one plain group (key null), first, as the tab showed them before. */
export function groupRoutines(routines: SavedRoutine[]): RoutineGroup[] {
  const plain: SavedRoutine[] = [];
  const groups = new Map<string, RoutineGroup>();
  for (const r of routines) {
    if (!r.workflowKey) { plain.push(r); continue; }
    const g = groups.get(r.workflowKey);
    if (g) { g.routines.push(r); if (!g.name && r.workflowName) g.name = r.workflowName; }
    else groups.set(r.workflowKey, { key: r.workflowKey, name: r.workflowName ?? null, routines: [r] });
  }
  return [...(plain.length ? [{ key: null, name: null, routines: plain }] : []), ...groups.values()];
}

/** The drafts to approve, with the user's field edits applied (rowId → field → value). Drafts without fields pass unchanged. */
export function withFieldEdits(drafts: Draft[], edits: Record<string, Record<string, string>>): Draft[] {
  return drafts.map((d) => d.fields && edits[d.rowId] ? { ...d, fields: { ...d.fields, ...edits[d.rowId] } } : d);
}
