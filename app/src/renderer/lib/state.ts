// What the pet shows, derived from brain messages only. No timers or decisions here.
import type { BrainMsg, Mood, Phase, Target } from '../../shared/protocol';

export interface View {
  phase: Phase;
  suggestion?: { id: string; traceId?: string | null; steps: string[]; remaining: number };
  run?: { id: string; done: number; total: number; label: string; target?: Target };
  question?: { id: string; remaining: number };
  result?: { verified: number; failed: number; skipped: number };
}

export const initialView: View = { phase: 'off' };

export function reduce(view: View, msg: BrainMsg): View {
  switch (msg.type) {
    case 'watch:state':
      return { phase: msg.watching ? 'watching' : 'off' };
    case 'pet:suggest':
      return { phase: 'offer', suggestion: { id: msg.suggestionId, traceId: msg.traceId, steps: msg.steps, remaining: msg.remaining } };
    case 'run:progress':
      return { ...view, phase: 'working', question: undefined, run: { id: msg.runId, done: msg.done, total: msg.total, label: msg.label, target: msg.target ?? view.run?.target } };
    case 'run:question':
      return { ...view, phase: 'ask', question: { id: msg.questionId, remaining: msg.remaining }, run: view.run && { ...view.run, id: msg.runId } };
    case 'run:done':
      return { ...view, phase: 'done', question: undefined, result: { verified: msg.verified, failed: msg.failed, skipped: msg.skipped } };
    case 'run:stopped':
      return { phase: 'watching' };
    case 'pet:muted':
      return { phase: 'muted' };
    default:
      return view;
  }
}

export function moodOf(phase: Phase): Mood {
  switch (phase) {
    case 'offer': return 'attentive';
    case 'working': return 'working';
    case 'ask': return 'asking';
    case 'done': return 'done';
    case 'muted': return 'sulk';
    default: return 'idle';
  }
}
