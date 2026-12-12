// What the pet shows, derived from brain messages only. No timers or decisions here.
import type { BrainMsg, Draft, Flag, Mood, Option, Phase, Routine, Target } from '../../shared/protocol';

export interface View {
  phase: Phase;
  suggestion?: { id: string; traceId?: string | null; message: string; eligible: number };
  preflight?: { runId: string; draftVersion: number; drafts: Draft[]; flagged: Flag[] };
  run?: { id: string; done: number; total: number; label: string; target?: Target; parked: number; note?: string };
  /** Names whose Send step ran, for the stage's mock sheet. */
  sent?: string[];
  question?: { id: string; rowId: string; prompt: string; options: Option[] };
  rule?: { id: string; text: string };
  /** Routines from the after-review, first one is on the card. */
  review?: Routine[];
  result?: { runId: string; verified: number; failed: number; skipped: number; handedBack: number; canSave: boolean; saved?: boolean; removed?: string[]; refused?: string };
  /** Rows the guard held back (never sent), shown as a note. */
  held?: number;
}

export const initialView: View = { phase: 'off' };

export function reduce(view: View, msg: BrainMsg): View {
  switch (msg.type) {
    case 'watch:state':
      return { phase: msg.watching ? 'watching' : 'off' };
    case 'pet:suggest':
      return { phase: 'offer', suggestion: { id: msg.suggestionId, traceId: msg.traceId, message: msg.message, eligible: msg.eligibleCount } };
    case 'run:preflight':
      return { phase: 'preflight', preflight: { runId: msg.runId, draftVersion: msg.draftVersion, drafts: msg.drafts, flagged: msg.flagged } };
    case 'run:progress': {
      const name = msg.label.split(' · ')[1];
      const sent = view.sent ?? [];
      return {
        // A frame already in flight must not un-pause the pet; resume is set locally when the user presses ▶.
        ...view, phase: view.phase === 'paused' ? 'paused' : 'working',
        run: { id: msg.runId, done: msg.done, total: msg.total, label: msg.label, target: msg.target ?? view.run?.target, parked: msg.parked, note: msg.note },
        sent: msg.label.startsWith('Send') && name && !sent.includes(name) ? [...sent, name] : sent,
      };
    }
    case 'run:question':
      return { ...view, question: { id: msg.questionId, rowId: msg.rowId, prompt: msg.prompt, options: msg.options } };
    case 'skill:rule-proposed':
      return { ...view, rule: { id: msg.ruleId, text: msg.text } };
    case 'run:paused':
      if (msg.reason === 'guard') return { ...view, held: (view.held ?? 0) + (msg.guard?.length ?? 1) };
      return { ...view, phase: 'paused' };
    case 'run:done':
      return { ...view, phase: 'done', question: undefined, rule: undefined, result: { runId: msg.runId, verified: msg.verified, failed: msg.failed, skipped: msg.skipped, handedBack: msg.handedBack, canSave: msg.canSave, removed: msg.removed, refused: msg.saveRefused } };
    case 'pet:muted':
      return { phase: 'muted' };
    case 'review:list':
      return { ...view, review: msg.routines.length ? msg.routines : undefined };
    case 'review:saved': {
      const rest = view.review?.filter((r) => r.id !== msg.routineId);
      return { ...view, review: rest?.length ? rest : undefined };
    }
    default:
      return view;
  }
}

/** Local answers the brain does not echo: clear the card right away. */
export function answered(view: View, what: 'question' | 'rule' | 'save' | 'resume' | 'approve' | 'review'): View {
  if (what === 'review') { const rest = view.review?.slice(1); return { ...view, review: rest?.length ? rest : undefined }; }
  if (what === 'approve') return view.phase === 'preflight' ? { ...view, phase: 'working', preflight: undefined } : view;
  if (what === 'resume') return view.phase === 'paused' ? { ...view, phase: 'working' } : view;
  if (what === 'question') return { ...view, question: undefined };
  if (what === 'rule') return { ...view, rule: undefined };
  return view.result ? { ...view, phase: 'watching', result: { ...view.result, canSave: false } } : view;
}

export function moodOf(view: View): Mood {
  if (view.question || view.rule) return 'asking';
  switch (view.phase) {
    case 'offer': case 'preflight': return 'attentive';
    case 'working': return 'working';
    case 'paused': return 'asking';
    case 'done': return 'done';
    case 'muted': return 'sulk';
    default: return 'idle';
  }
}
