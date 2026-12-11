// Pet <-> brain messages over ws://127.0.0.1:8787/pet (JSON, one object per frame).
// Subset of the WebSocket contract in PLAN_Reconciled_V1.md §5, only what the notch pet shows.
// Targets are screen fractions (0..1) so a fake brain works on any display.

export type Mood = 'idle' | 'attentive' | 'working' | 'asking' | 'done' | 'sulk';
export type PetKind = 'felix' | 'marble-cat';
export type Phase = 'off' | 'watching' | 'offer' | 'working' | 'ask' | 'done' | 'muted';
export interface Target { fx: number; fy: number }

export type BrainMsg =
  | { type: 'watch:state'; watching: boolean }
  | { type: 'pet:suggest'; suggestionId: string; traceId?: string | null; steps: string[]; remaining: number }
  | { type: 'run:progress'; runId: string; done: number; total: number; label: string; target?: Target }
  | { type: 'run:question'; runId: string; questionId: string; remaining: number }
  | { type: 'run:done'; runId: string; verified: number; failed: number; skipped: number }
  | { type: 'run:stopped'; runId: string }
  | { type: 'pet:muted'; untilMs: number };

export type PetMsg =
  | { type: 'watch:toggle'; watching: boolean }
  | { type: 'pet:shown'; suggestionId: string; traceId?: string | null }
  | { type: 'pet:choice'; suggestionId: string; traceId?: string | null; choice: 'take_over' | 'not_now' }
  | { type: 'run:answer'; runId: string; questionId: string; approve: boolean }
  | { type: 'run:cancel'; runId: string };
