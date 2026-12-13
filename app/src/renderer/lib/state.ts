// What the pet shows, derived from brain messages only. No timers or decisions here.
import type { BrainMsg, Candidate, Chip, Draft, Flag, Estimate, Forecast, Home, Learning, Mood, Option, Pattern, Phase, PlanStep, Quiet, Routine, Target } from '../../shared/protocol';
import type { Tab } from '../../shared/settings';

type Question = { id: string; rowId: string; prompt: string; options: Option[] };

export interface View {
  phase: Phase;
  suggestion?: { id: string; traceId?: string | null; message: string; eligible: number; steps?: Chip[]; estimate?: Estimate | null; /** the offer has a steer field */ canSteer?: boolean; /** no agent can run it: the person shows it once by hand */ learnOnly?: boolean; workflowName?: string; workflowKey?: string; frames?: string[] }; // T0027: workflow, T0031: frames
  /** Distinct actions of the current run, in order, for the detailed save card ("What I did"). */
  did?: string[];
  preflight?: { runId: string; draftVersion: number; drafts: Draft[]; flagged: Flag[] };
  run?: { id: string; done: number; total: number; label: string; target?: Target; parked: number; note?: string; message?: string; lead?: number; steps?: PlanStep[]; stepId?: string };
  /** Names whose Send step ran. */
  sent?: string[];
  question?: Question;
  /** Parked questions waiting behind the one on the card, oldest first. */
  queue?: Question[];
  rule?: { id: string; text: string };
  /** Routines from the after-review, first one is on the card. */
  review?: Routine[];
  result?: { runId: string; verified: number; failed: number; skipped: number; handedBack: number; canSave: boolean; saved?: boolean; removed?: string[]; refused?: string };
  /** CUA HITL: the agent waits for the human on this question. */
  ask?: { runId: string; askId: string; prompt: string; options: string[] };
  /** CUA lane: the agent's summary and the rows it skipped, with the reason. */
  cua?: { runId: string; summary: string; rows: Array<{ rowId: string; reason: string; options?: string[] }> };
  /** Rows the guard held back (never sent), shown as a note. */
  held?: number;
  /** "Do it" was clicked: the brain drafts the messages until run:preflight arrives. */
  preparing?: boolean;
  /** Learning Mode indicator (T0016); kept across phases until watching goes off. */
  learning?: Learning;
  /** T0020: previews only, the notch settings panel stays open. */
  settingsOpen?: boolean;
  /** T0032: previews only: the island as it is while hovered (wide, gear), pet picker still shut. */
  peek?: boolean;
  /** Previews only: the sleeping pet starts its nudge at once (it wakes and points at the notch). */
  nudge?: boolean;
  /** Previews only: the app in front, as main reports it in the real overlay (host.onFront). */
  front?: { name: string; icon?: string };
  /** T0021: previews only, the tab the open panel shows. */
  settingsTab?: Tab;
  /** T0021: the notch home (KPIs, saved routines, allowlist, recorder); kept across every phase. */
  home?: Home;
  /** T0030: the recruiter's next steps; kept across phases until watching goes off. */
  forecast?: Forecast;
  /** T0030: applicants who have gone quiet; gone as soon as a forecast is shown. */
  due?: Quiet[];
  /** With `due`: the steps the recruiter repeated for new people; the card offers to do the rest. */
  pattern?: Pattern;
  /** T0035: likely processes below the offer threshold; kept across phases until an offer or watching off. */
  candidates?: Candidate[];
  /** T0035: the brain's last search answer; the list shows it only while its query is the one typed last. */
  search?: { query: string; hits: Candidate[] };
  /** T0035: previews only: the text in the search field. */
  searchText?: string;
  /** T0035: previews only: the maybe list is open. */
  maybeOpen?: boolean;
  /** Counts up when the brain opens the list itself (pet:candidates open, after X on an offer). */
  listOpened?: number;
}

export const initialView: View = { phase: 'off' };

export function reduce(view: View, msg: BrainMsg): View {
  if (msg.type === 'learn:state') return { ...view, learning: { since: msg.since, steps: msg.steps } };
  if (msg.type === 'home:state') {
    const { type: _type, ...home } = msg;
    return { ...view, home };
  }
  if (msg.type === 'pet:candidates') return { ...view, candidates: msg.candidates.length ? msg.candidates : undefined, ...(msg.open ? { listOpened: (view.listOpened ?? 0) + 1 } : {}) }; // T0035
  if (msg.type === 'search:result') return { ...view, search: { query: msg.query, hits: msg.hits } };
  if (msg.type === 'forecast:clear') return { ...view, forecast: undefined, due: undefined };
  if (msg.type === 'forecast:due') return { ...view, forecast: undefined, due: msg.people, pattern: msg.pattern };
  if (msg.type === 'forecast:state') {
    const { type: _type, ...forecast } = msg;
    return { ...view, forecast, due: undefined };
  }
  const next = step(view, msg);
  const home = next.home || !view.home ? next : { ...next, home: view.home };
  const kept = home.phase === 'off' ? { ...home, forecast: undefined, due: undefined } : { ...home, forecast: home.forecast ?? view.forecast, due: home.due ?? view.due, pattern: home.pattern ?? view.pattern,
    // T0035: an offer replaces the guesses; otherwise they stay until the brain clears them
    ...(home.phase === 'offer' || home.phase === 'muted' ? {} : { candidates: home.candidates ?? view.candidates, search: home.search ?? view.search }) };
  return kept.phase === 'off' || kept.learning ? kept : { ...kept, learning: view.learning };
}

/** T0021: an allowlist edit shows right away; the brain's home:state confirms (or snaps it back). */
export function withAllowlist(view: View, allowlist: Home['allowlist']): View {
  return view.home ? { ...view, home: { ...view.home, allowlist } } : view;
}

function step(view: View, msg: BrainMsg): View {
  switch (msg.type) {
    case 'watch:state':
      return { phase: msg.watching ? 'watching' : 'off' };
    case 'pet:suggest':
      return { phase: 'offer', suggestion: { id: msg.suggestionId, traceId: msg.traceId, message: msg.message, eligible: msg.eligibleCount, steps: msg.steps, estimate: msg.estimate,
        workflowName: msg.workflowName, workflowKey: msg.workflowKey, frames: msg.frames, canSteer: msg.choices?.includes('steer'), learnOnly: !!msg.choices?.includes('learn') && !msg.choices.includes('accept') } };
    case 'run:preflight':
      return { phase: 'preflight', preflight: { runId: msg.runId, draftVersion: msg.draftVersion, drafts: msg.drafts, flagged: msg.flagged } };
    case 'run:progress': {
      const name = msg.label.split(' · ')[1];
      const sent = view.sent ?? [];
      // Progress for a parked row means it was resolved (e.g. by a rule): its question is stale.
      // Except the frame that parks it: it follows its own question and must not drop it again.
      const fresh = msg.rowId && !isParkNote(msg.note) ? dropQuestions(view, (q) => q.rowId === msg.rowId) : view;
      return {
        ...fresh,
        preparing: undefined, // the run has started: the accepted offer is no longer "preparing"
        // A frame already in flight must not un-pause the pet; resume is set locally when the user presses ▶.
        phase: view.phase === 'paused' ? 'paused' : 'working',
        run: {
          id: msg.runId, done: msg.done, total: msg.total, label: msg.label, target: msg.target ?? view.run?.target, parked: msg.parked, note: msg.note, message: msg.message, lead: msg.lead,
          steps: msg.steps ?? (view.run?.id === msg.runId ? view.run.steps : undefined), stepId: msg.stepId,
        },
        sent: msg.label.startsWith('Send') && name && !sent.includes(name) ? [...sent, name] : sent,
        did: addAction(view.did, msg.label.split(' · ')[0]),
      };
    }
    case 'run:question': {
      const q = { id: msg.questionId, rowId: msg.rowId, prompt: msg.prompt, options: msg.options };
      if (!view.question || view.question.id === q.id) return { ...view, question: q };
      return { ...view, queue: [...(view.queue ?? []).filter((x) => x.id !== q.id), q] };
    }
    case 'run:question-cleared':
      return dropQuestions(view, (q) => q.id === msg.questionId);
    case 'cua:result':
      return { ...view, phase: 'done', ask: undefined, cua: { runId: msg.runId, summary: msg.summary, rows: msg.rows } };
    case 'cua:ask':
      return { ...view, ask: { runId: msg.runId, askId: msg.askId, prompt: msg.prompt, options: msg.options } };
    case 'run:held':
      return { ...view, held: (view.held ?? 0) + msg.rows.length };
    case 'skill:rule-proposed':
      return { ...view, rule: { id: msg.ruleId, text: msg.text } };
    case 'run:paused':
      if (msg.reason === 'guard') return { ...view, held: (view.held ?? 0) + (msg.guard?.length ?? 1) };
      return { ...view, phase: 'paused' };
    case 'run:done':
      return { ...view, phase: 'done', preparing: undefined, question: undefined, queue: undefined, ask: undefined, rule: undefined, result: { runId: msg.runId, verified: msg.verified, failed: msg.failed, skipped: msg.skipped, handedBack: msg.handedBack, canSave: msg.canSave, removed: msg.removed, refused: msg.saveRefused } };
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
export function answered(view: View, what: 'question' | 'rule' | 'save' | 'resume' | 'approve' | 'review' | 'accept'): View {
  if (what === 'accept') return view.phase === 'offer' ? { ...view, preparing: true } : view;
  if (what === 'review') { const rest = view.review?.slice(1); return { ...view, review: rest?.length ? rest : undefined }; }
  if (what === 'approve') return view.phase === 'preflight' ? { ...view, phase: 'working', preflight: undefined } : view;
  if (what === 'resume') return view.phase === 'paused' ? { ...view, phase: 'working' } : view;
  if (what === 'question') return dropQuestions(view, (q) => q.id === view.question?.id);
  if (what === 'rule') return { ...view, rule: undefined };
  return view.result ? { ...view, phase: 'watching', result: { ...view.result, canSave: false } } : view;
}

/** The executor's note on the frame that parks a lead behind a question ("parked: needs your answer…"). */
export function isParkNote(note?: string): boolean {
  return !!note && note.startsWith('parked');
}

function addAction(did: string[] | undefined, action: string): string[] {
  const list = did ?? [];
  return !action || list.includes(action) ? list : [...list, action];
}

/** Removes matching questions; the next queued one moves onto the card. */
function dropQuestions(view: View, gone: (q: Question) => boolean): View {
  const left = [view.question, ...(view.queue ?? [])].filter((q): q is Question => !!q && !gone(q));
  return { ...view, question: left[0], queue: left.length > 1 ? left.slice(1) : undefined };
}

export function moodOf(view: View): Mood {
  if (view.question || view.rule || view.forecast?.status === 'ask') return 'asking';
  if (view.preparing || view.forecast?.status === 'acting') return 'working';
  switch (view.phase) {
    case 'offer': case 'preflight': return 'attentive';
    case 'working': return 'working';
    case 'paused': return 'asking';
    case 'done': return 'done';
    case 'muted': return 'sulk';
    default: return 'idle';
  }
}
