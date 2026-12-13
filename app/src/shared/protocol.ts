// Pet <-> brain messages over ws://127.0.0.1:8787/pet?token=<per-launch token> (JSON, one object per frame).
// Mirrors the WebSocket contract in PLAN_Reconciled_V2.md §5; T0008 owns the Pydantic source of truth.
// Targets are screen fractions (0..1) so a fake brain works on any display.

export type Mood = 'idle' | 'attentive' | 'working' | 'asking' | 'done' | 'sulk';
export type PetKind = 'felix' | 'pip' | 'clippy';
// A parked question or a proposed rule rides on top of working/paused (the run keeps going), see View in lib/state.ts.
export type Phase = 'off' | 'watching' | 'offer' | 'preflight' | 'working' | 'paused' | 'done' | 'muted';
export interface Target { fx: number; fy: number }

/** A message draft carries `text`; a form-fill draft (Leads → CRM, Invoices → ERP) carries `fields` (field → value), shown as a table. */
export interface Draft { rowId: string; name: string; text: string; fields?: Record<string, string> } // T0027: fields
export interface Flag { rowId: string; issue: string }
export interface Option { id: string; label: string; evidence: string[] }
/** A key step of the offered routine, shown as a chip on the detailed offer card. */
export interface Chip { label: string; app: 'sheet' | 'browser' | 'pdf' }
/** One step of the running plan, for the step list beside the pet. */
export interface PlanStep { id: string; label: string; app: 'sheet' | 'browser' }
export interface Estimate { byHandMin: number; petMin: number }
/** A routine the after-review found in the watch session (T0015). */
export interface Routine { id: string; name: string; summary: string; count: number; totalS: number; offeredLive: boolean; /** Learning Mode (T0016): thumbnail data URLs, one per step */ frames?: string[] }
/** Learning Mode (T0016): since = start in ms epoch, steps = human actions seen. */
export interface Learning { since: number; steps: number }

/** T0021 notch home: totals across every run (brain/home.py, skills/stats.json). */
export interface Stats { runs: number; rowsDone: number; secondsSaved: number; since: number }
/** A saved skill (skills/<id>/sop.json), as the Routines tab lists it. */
export interface SavedRoutine { id: string; name: string; whenToUse: string; version: number; steps: number; apps: string[]; savedAt: number;
  /** T0027: the Routines tab groups by workflowKey, headed by workflowName. */ workflowKey?: string; workflowName?: string }
/** What the pet may watch. Notes folders sit in `workbooks` with the `notes:` prefix. */
export interface Allowlist { apps: { chrome: boolean; excel: boolean; notes: boolean }; origins: string[]; workbooks: string[] }
/** Debug recorder: observations to recordings/<stamp>.jsonl, replayable with PET_REPLAY. */
export interface Recording { on: boolean; since?: number; path?: string; count?: number }
export interface Home { stats: Stats; routines: SavedRoutine[]; allowlist: Allowlist; recording: Recording }

/** T0030: the next steps of the recruiter, forecast several ahead (brain/forecast_live.py). */
export interface ForecastStep { action: string; label: string; detail: string; app: string; /** others can see it */ needsOk: boolean; /** similar past cases that went on like this */ seen: number; of: number }
/** What the CV shows for one must-have; evidence is copied from the CV (brain/cv_check.py). */
export interface CvCheck { need: string; status: 'met' | 'missing' | 'unclear'; evidence: string }
/** Applicants who have not answered for 5 days or more, the longest first. */
export interface Quiet { caseId: string; name: string; days: number; /** set: added in Excel, nobody has written to them yet */ role?: string }
/** The recruiter did the same steps for `count` new people. `again`: they said yes to it before.
 *  T0033: `now` is who they are looking up right now, `like` who they did it for before.
 *  `action` is empty if Marble knows the steps but cannot do them. */
export interface Pattern { count: number; steps: string[]; action: string; again: boolean; like?: string; now?: string; /** a screenshot (data URL, '' = none) per step, as the recruiter last did it by hand */ frames?: string[] }
export interface Send { action: string; label: string; text: string }
/** T0035: a process the model thinks likely but is not sure of (or a search hit). p = 0..1. thumb = data URL or path. */
export interface Candidate { key: string; name: string; p: number; apps: Array<'sheet' | 'pdf' | 'browser'>; thumb?: string }
export interface Forecast {
  /** First messages to several new people: the brain words the card (`opening`, `offer`), there are no steps. */ batch?: boolean;
  caseId: string; name: string; status: 'thinking' | 'ready' | 'acting' | 'ask' | 'finished';
  situation: string;
  /** The news in one spoken sentence (model), and what Marble offers to do (code, from the steps left). */
  opening?: string;
  offer?: string; did: string[]; steps: ForecastStep[]; /** why it stops early */ more: string; note: string;
  /** One question for everything left to send. */ ask: { id: string; text: string; items?: Send[]; /** button labels, if not about sending */ yes?: string; no?: string } | null;
  /** What the steps would send, word for word; `forecast:finish` with this planId approves exactly these. */ sends?: Send[]; planId?: string;
  /** The text that goes out now. */ preview?: Send | null; scope?: 'conversation' | ''; target: Target | null; checks?: CvCheck[];
  /** A screenshot (data URL, '' = none) per step, same index as `steps`: how it looked when the recruiter last did that step. */ frames?: string[];
}

export type BrainMsg =
  | { type: 'watch:state'; watching: boolean }
  | ({ type: 'learn:state' } & Learning)
  | { type: 'pet:suggest'; suggestionId: string; origin: 'discovery' | 'recall'; skillId?: string | null; sopReady: boolean; message: string; eligibleCount: number; traceId?: string | null; /** 'steer': the offer has a field to adjust its steps in words; 'learn' instead of 'accept': no agent for it, the person shows it once by hand */ choices: Array<'accept' | 'not_now' | 'never' | 'steer' | 'learn'>; steps?: Chip[]; estimate?: Estimate | null; /** T0027: e.g. "Leads → CRM" */ workflowName?: string; workflowKey?: string; /** T0031: one screenshot (data URL) per step, from the recording */ frames?: string[] }
  | { type: 'run:preflight'; runId: string; draftVersion: number; drafts: Draft[]; flagged: Flag[] }
  | { type: 'run:progress'; runId: string; done: number; total: number; label: string; target?: Target; parked: number; note?: string; /** the message typed for this lead */ message?: string; /** 1-based position of this lead */ lead?: number; rowId?: string; /** the node being done */ stepId?: string; /** every planned step, on the first frame of a run */ steps?: PlanStep[] }
  | { type: 'run:question'; runId: string; questionId: string; rowId: string; prompt: string; options: Option[] }
  // reason 'guard' (T0014): rows held back before sending; the run itself keeps going.
  | { type: 'run:paused'; runId: string; reason: 'esc' | 'stop' | 'takeover' | 'scope' | 'guard'; guard?: Array<{ rowId: string; reason: string }> }
  | { type: 'run:done'; runId: string; verified: number; failed: number; skipped: number; handedBack: number; canSave: boolean; removed?: string[]; saveRefused?: string }
  | { type: 'skill:rule-proposed'; runId: string; ruleId: string; text: string }
  | { type: 'pet:muted'; untilMs: number }
  | { type: 'review:list'; routines: Routine[] }
  // A parked question was resolved without the user (rule, hand back, run end).
  | { type: 'run:question-cleared'; runId: string; questionId: string; rowId?: string }
  // Rows the guard held back before sending (T0014); the run keeps going.
  | { type: 'run:held'; runId: string; rows: Array<{ rowId: string; reason: string }> }
  // CUA lane prototype (executor/prototype_cua_lane.py): the agent's closing summary and every row it left alone, with why.
  | { type: 'cua:result'; runId: string; summary: string; rows: Array<{ rowId: string; reason: string; options?: string[] }> }
  // CUA HITL prototype (executor/prototype_cua_hitl.py): the agent is unsure and waits for the human (options and/or free text).
  | { type: 'cua:ask'; runId: string; askId: string; prompt: string; options: string[] }
  | { type: 'review:saved'; routineId: string; saved: boolean; decision: string; skillId?: string; removed?: string[]; refused?: boolean; reason?: string }
  // T0021: the notch home (on connect, on home:get, after a save, a run, an allowlist change).
  | ({ type: 'home:state' } & Home)
  | ({ type: 'forecast:state' } & Forecast)
  | { type: 'forecast:due'; people: Quiet[]; pattern?: Pattern }
  | { type: 'forecast:clear' }
  // T0035: likely processes below the offer threshold (empty = clear), and the answer to a search
  /** open: show the list now, without a hover (after X on an offer) */
  | { type: 'pet:candidates'; candidates: Candidate[]; open?: boolean }
  | { type: 'search:result'; query: string; hits: Candidate[] };

export type PetMsg =
  | { type: 'watch:toggle'; watching: boolean }
  | { type: 'pet:shown'; suggestionId: string; traceId?: string | null }
  | { type: 'pet:choice'; suggestionId: string; traceId?: string | null; /** steer: editedText says how to change the offer; the brain answers with a new pet:suggest */ choice: 'accept' | 'not_now' | 'never' | 'steer' | 'learn'; editedText?: string; /** not_now: quiet for 1, 2 or 5 min (default: the brain's PET_MUTE_S) */ muteMinutes?: number }
  | { type: 'run:approve'; runId: string; draftVersion: number; drafts: Draft[]; skippedIds: string[] }
  | { type: 'run:answer'; runId: string; questionId: string; pick: string; scope: 'this_row' | 'remember' }
  | { type: 'run:pause'; runId: string; reason?: 'esc' | 'stop' } // proposed addition to V2 §5 (Running ⇄ Paused)
  | { type: 'run:resume'; runId: string }
  | { type: 'run:cancel'; runId: string }                         // ends the run
  | { type: 'skill:rule-decision'; runId: string; ruleId: string; decision: 'save' | 'once' }
  | { type: 'skills:decision'; runId: string; decision: 'save' | 'once' }
  | { type: 'review:list' }
  | { type: 'demo:restart' } // brain mode: clear mutes and cooldowns for a fresh take
  | { type: 'review:decision'; routineId: string; decision: 'save' | 'edit' | 'dismiss' }
  // CUA HITL prototype: the human's answer to cua:ask, or stop the agent and take back control.
  | { type: 'cua:reply'; runId: string; askId: string; answer: string }
  | { type: 'cua:stop'; runId: string }
  // T0021: notch home. allowlist:set is refused whole on a bad entry (the brain echoes what it stored).
  | { type: 'home:get' }
  | { type: 'allowlist:set'; allowlist: Allowlist }
  | { type: 'record:toggle'; recording: boolean }
  // T0030: do the forecast steps. Approves the texts of that plan; "conversation": later answers to this applicant too.
  | { type: 'forecast:followup'; caseId: string }
  | { type: 'forecast:contact'; caseIds: string[] }
  | { type: 'forecast:dismiss' }
  | { type: 'forecast:finish'; planId?: string; scope?: 'plan' | 'conversation' }
  | { type: 'forecast:ok'; askId: string }
  | { type: 'forecast:stop' }
  // T0035: open the offer for one likely process or search hit; search the stored processes in plain words
  | { type: 'pet:pick'; key: string; from: 'candidate' | 'search' }
  | { type: 'search:query'; query: string }
  // T0034 "Other": Enter in the search field. The brain offers a stored workflow (maybe changed by the words) or a new task
  | { type: 'other:submit'; text: string };
