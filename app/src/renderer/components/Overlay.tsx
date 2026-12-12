// Everything the pet draws: the island growing out of the notch, the cat beside it,
// the screen-edge glow while it acts, and the marble that works as its cursor.
// Text stays to one short line per card; every decision is a labelled pair of capsules.
// The pet can be dragged anywhere; dropped near the notch it docks again. While it works, the
// island shows what it is doing; hovering it (or clicking the pet) unfolds every planned step.
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import type { PetKind, PetMsg } from '../../shared/protocol';
import { PET_BOX, Pet } from '../pets/Pet';
import { Marble } from '../pets/Marble';
import { GlassButton, TextButton } from './Glass';
import { host, launch } from '../lib/host';
import { isParkNote, moodOf, type View } from '../lib/state';
import { ForecastCard, forecastH, QuietCard, quietH, quietKey } from './ForecastCard'; // T0030
import { NotchPanel, NOTCH_PANEL_H, type Settings } from './NotchPanel'; // T0020
import { withFieldEdits, workflowEnds, type End } from '../lib/workflows'; // T0027
import { EAR as PEEK_EAR, Peek } from './Peek'; // T0020

interface Props {
  view: View; pet: PetKind; width: number; height: number; menuBar: number;
  send: (m: PetMsg) => void; onWatch: (on: boolean) => void; onAnswered: (what: 'question' | 'rule' | 'save' | 'resume' | 'approve' | 'review' | 'accept') => void;
  /** T0020: hovering the notch opens these settings (the same list as the tray menu). */
  settings?: Settings;
}

const NOTCH = launch.notch; // the idle island hides inside the hardware notch
const EAR = 84;              // visible black beside the notch, room for two controls
const PANEL = 460;
const DOCK_SNAP = 70;      // dropped this close to its notch seat, the pet docks again
const ACT_H = 48;          // the live activity row under the menu bar
const STEP_H = 30;         // one row of the unfolded step list
/** Height of the message box in the activity: up to 4 lines of what is being sent. */
const messageH = (text?: string) => !text ? 0 : 42 + 17 * Math.min(4, text.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 60)), 0));
const POS_KEY = 'pet-position';
const SIDE_KEY = 'pet-side'; // T0020: which side of the notch the docked pet sits on
const NO_RECT = [-1e6, -1e6, 0, 0]; // T0020: keeps rect indices stable when a slot is empty
const SNOOZE_MIN = [1, 2, 5]; // "Not now" choices, in minutes

export function Overlay({ view, pet, width, height, menuBar, send, onWatch, onAnswered, settings }: Props) {
  const { phase, run, question, rule, result, suggestion, preflight, review } = view;
  const routine = review?.[0];
  const [laterId, setLaterId] = useState<string | null>(null); // a parked question the user put aside
  const [remember, setRemember] = useState(true);
  const [cuaSeen, setCuaSeen] = useState<string | null>(null); // the CUA result card was closed
  const [askDone, setAskDone] = useState<string | null>(null); // the ask the human just answered, until the next one
  const [reply, setReply] = useState('');
  const [snoozing, setSnoozing] = useState<string | null>(null); // "Not now" was clicked: pick 1, 2 or 5 min
  // T0027: form-fill preflight. Which record the field table shows, and the user's edits (rowId → field → value).
  const [fieldAt, setFieldAt] = useState(0);
  const [fieldEdits, setFieldEdits] = useState<Record<string, Record<string, string>>>({});
  useEffect(() => { setFieldAt(0); setFieldEdits({}); }, [preflight?.runId, preflight?.draftVersion]);
  const skippedIds = new Set(preflight?.flagged.map((f) => f.rowId));
  const fillDrafts = preflight?.drafts.filter((d) => d.fields && !skippedIds.has(d.rowId)) ?? [];
  const fillDraft = fillDrafts[Math.min(fieldAt, fillDrafts.length - 1)];
  const acting = phase === 'working' || phase === 'paused';
  const [fcHidden, setFcHidden] = useState<string | null>(null); // T0030: hidden for this applicant; the ear brings it back
  const forecasting = view.forecast?.status === 'acting' || view.forecast?.status === 'ask';

  // Which card the island shows, most urgent first. A parked question rides on top of the running work.
  const card =
    view.ask && askDone !== view.ask.askId ? 'ask'
    : phase === 'offer' && suggestion ? 'offer'
    : phase === 'preflight' && preflight ? 'preflight'
    : rule ? 'rule' // short-lived and answers the question that caused it, so it goes first
    : question && laterId !== question.id ? 'question'
    : view.cua && cuaSeen !== view.cua.runId ? 'cua'
    : phase === 'done' && result?.canSave ? 'save'
    : view.forecast && !acting && phase !== 'off' && fcHidden !== view.forecast.caseId ? 'forecast' // T0030
    : view.due?.length && !acting && phase !== 'off' && fcHidden !== quietKey(view.due) ? 'quiet'
    : routine && !acting ? 'review'
    : null;
  const cardH = card === 'forecast' ? forecastH(view.forecast!) : card === 'quiet' ? quietH(view.due!) : card === 'question' ? 44 + (question!.options.length + 2) * 40
    : card === 'rule' ? 60
    : card === 'preflight' ? (preflight!.flagged.length ? 76 : 60) + (fillDraft ? 22 + Object.keys(fillDraft.fields!).length * 28 : 0) // T0027: field table
    : card === 'offer' ? 60 + (suggestion!.steps?.length ? 40 : 0) + (suggestion!.estimate ? 22 : 0) + (suggestion!.workflowName ? 34 : 0) // T0027: workflow row
    : card === 'ask' ? 70 + 40 + (view.ask!.options.length ? 40 : 0) + 52
    : card === 'cua' ? 60 + 22 + view.cua!.rows.length * 40
    : card === 'save' && view.did?.length ? 60 + 16 + view.did.length * 20
    : card === 'review' && routine!.frames?.length ? 60 + 48
    : card ? 60 : 0;

  // T0020: hovering the notch grows the island into the settings panel. Cards always win, and it
  // stays shut while the pet acts. Hover comes from main's cursor poll (index 0 = the island).
  const [dragging, setDragging] = useState(false);
  const [pulling, setPulling] = useState(false); // T0020: the peek is held
  const [hoverAt, setHoverAt] = useState(-1);
  useEffect(() => host.onHover(setHoverAt), []);
  const [pointerIn, setPointerIn] = useState(false); // stage mode has no cursor poll
  const [panelOpen, setPanelOpen] = useState(false);
  // Never while the pet or the peek is held: then the whole screen is rect 0, which is not the island.
  const panelOK = !!settings && !card && !acting && !dragging && !pulling;
  const overIsland = hoverAt === 0 || pointerIn;
  useEffect(() => {
    if (!panelOK) return setPanelOpen(false);
    const t = setTimeout(() => setPanelOpen(overIsland), overIsland ? 90 : 300);
    return () => clearTimeout(t);
  }, [overIsland, panelOK]);
  const settingsOpen = !!settings && ((panelOK && panelOpen) || (!card && !!view.settingsOpen));

  // While it acts the island is a live activity: the step being done, the lead, the progress.
  // Hover (or a click on the pet) unfolds the whole plan; a card on the island always wins.
  const activity = acting && !card;
  const plan = usePlan(run);
  const [stepsPinned, setStepsPinned] = useState(false);
  const [activityHover, setActivityHover] = useState(false);
  useEffect(() => {
    if (!activity || !run) return setActivityHover(false);
    const t = setTimeout(() => setActivityHover(overIsland), overIsland ? 90 : 300);
    return () => clearTimeout(t);
  }, [overIsland, activity, !!run]);
  const unfolded = activity && !!run && plan.steps.length > 0 && (activityHover || stepsPinned);
  const activityH = !activity ? 0 : ACT_H + messageH(run?.message) + (unfolded ? plan.steps.length * STEP_H + 12 : 0);

  const wide = !!card || settingsOpen || activity;
  const panelH = card ? cardH : settingsOpen ? NOTCH_PANEL_H : activityH;

  // Off = nothing is recorded, so nothing is shown: the island hides in the notch and the cat is gone
  // (T0014). Watching comes back from the tray or Cmd+Shift+.
  const hidden = phase === 'off';
  // Learning Mode (T0016): red dot + time + steps beside the notch while it watches; grey when paused.
  const learning = phase === 'watching' && !card ? view.learning : undefined;
  const ears = acting || phase === 'done' || !!learning;
  const islandW = wide ? PANEL : ears ? NOTCH + EAR * 2 : NOTCH;
  const islandH = menuBar + panelH;
  // T0020: the island grows with a bounce but shrinks without one: a spring that overshoots while
  // shrinking makes it briefly narrower than its end size, and the cat hiding behind it shows.
  const growW = useGrowing(islandW), growH = useGrowing(islandH);
  const left = (width - islandW) / 2;
  const box = PET_BOX[pet];
  const petH = Math.round(menuBar * box.scale);
  // Beside the hardware notch the cat must not overlap it: the notch has no pixels.
  const overlap = wide ? 0.12 : !ears ? 0 : box.overlap;
  const petRight = width - left - petH * overlap;
  const petW = petH * box.ratio;
  const parked = question && laterId === question.id;
  const waiting = parked ? 1 + (view.queue?.length ?? 0) : 0;
  // Visible cat = the screen is being recorded (T0014, T0016). Off, or learning paused because an
  // app outside the allowlist is in front: the cat slides behind the notch; the ears still say why.
  const catHidden = hidden || !!learning?.paused;
  useEffect(() => { if (!catHidden) setSummoned(false); }, [catHidden]);

  // Dragging: `free` is where the user put the pet (top-left, window px), null = docked by the notch.
  const [free, setFree] = useState<{ x: number; y: number } | null>(() => loadPos());
  // T0020: the peek was dragged out: the real pet took over the drag, so the cat you grabbed is the
  // one that comes out. It stays shown until watching starts (phase is still 'off' until main answers).
  const [summoned, setSummoned] = useState(false);
  const grab = useRef<{ px: number; py: number; x: number; y: number; moved: boolean } | null>(null);
  // T0020: two seats, either side of the notch; a dropped pet docks on the nearer one.
  const [side, setSide] = useState<'left' | 'right'>(() => (localStorage.getItem(SIDE_KEY) === 'right' ? 'right' : 'left'));
  const seatX = (s: 'left' | 'right') => s === 'left' ? width - petRight - petW : left + islandW - petH * overlap;
  // The pet never sits on the island: a pet over it docks on the side its centre is on. This also
  // moves a pet parked near the notch aside while the island grows into a card or the settings panel.
  const freePos = free && { x: clamp(free.x, 0, width - petW), y: clamp(free.y, 0, height - petH) };
  const onIsland = (p: { x: number; y: number }) => p.x < left + islandW && p.x + petW > left && p.y < islandH;
  const sideOf = (p: { x: number; y: number }): 'left' | 'right' => (p.x + petW / 2 < width / 2 ? 'left' : 'right');
  const bumped = !dragging && freePos && onIsland(freePos) ? sideOf(freePos) : null;
  const dockX = seatX(bumped ?? side);
  const pos = freePos && !bumped ? freePos : { x: dockX, y: 2 };

  // Esc is global only while it does something, so it keeps working in Chrome and Excel during a pause.
  useEffect(() => { host.setRunActive(phase === 'working' || phase === 'offer' || phase === 'preflight'); }, [phase]);
  // Clickable: the island and the cat (index 0 and 1). The marble never blocks the desktop.
  // T0020: while the cat hides, index 1 is the peek.
  const petShown = !catHidden || summoned;
  const peeking = catHidden && !wide && !summoned;
  const [peekRect, setPeekRect] = useState<number[]>(NO_RECT);
  useEffect(() => {
    // While dragging the whole screen catches the pointer, so a fast drag never slips off the pet.
    host.setRects(dragging || pulling ? [[0, 0, width, height]] : [
      [left, 0, islandW, islandH], !petShown ? (peeking ? peekRect : NO_RECT) : [pos.x, pos.y, petW, petH],
    ]);
  }, [petShown, peeking, peekRect, dragging, pulling, left, islandW, islandH, pos.x, pos.y, petW, petH, width, height]);

  const onPetClick = () => {
    if (question) return setLaterId(parked ? null : question.id); // the cat toggles the parked question
    if (acting && run) return setStepsPinned((p) => !p); // the cat pins the unfolded step list
    if (phase === 'watching' || phase === 'muted') onWatch(false);
  };

  const onDown = (e: ReactPointerEvent) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    grab.current = { px: e.clientX, py: e.clientY, x: pos.x, y: pos.y, moved: false };
  };
  const onMove = (e: { clientX: number; clientY: number }) => {
    const g = grab.current;
    if (!g) return;
    const dx = e.clientX - g.px, dy = e.clientY - g.py;
    if (!g.moved && Math.hypot(dx, dy) < 4) return; // a click, not a drag
    if (!g.moved) { g.moved = true; setDragging(true); }
    setFree({ x: g.x + dx, y: g.y + dy });
  };
  const onUp = () => {
    const g = grab.current;
    grab.current = null;
    if (!g) return;
    if (!g.moved) return onPetClick();
    setDragging(false);
    const nearest = (['left', 'right'] as const).reduce((a, b) => Math.hypot(pos.x - seatX(a), pos.y - 2) <= Math.hypot(pos.x - seatX(b), pos.y - 2) ? a : b);
    const over = onIsland(pos);
    const near = over || Math.hypot(pos.x - seatX(nearest), pos.y - 2) < DOCK_SNAP;
    const dockSide = over ? sideOf(pos) : nearest;
    if (near) { setSide(dockSide); try { localStorage.setItem(SIDE_KEY, dockSide); } catch { /* lasts until restart */ } }
    setFree(near ? null : pos);
    savePos(near ? null : pos);
  };

  // T0020: the peek hands its drag over: the real pet appears with the grabbed ear point under the
  // pointer, leaning like the peek did, and straightens up as it comes out (`pet-unpeek`). From here
  // it is an ordinary pet drag: dropped near a seat it docks, anywhere else it stays.
  const earX = petW * (side === 'right' ? 1 - PEEK_EAR[pet].x : PEEK_EAR[pet].x), earY = petH * PEEK_EAR[pet].y;
  const live = useRef({ onMove, onUp, onWatch });
  live.current = { onMove, onUp, onWatch };
  const onGrab = (at: { x: number; y: number }) => {
    const x = at.x - earX, y = at.y - earY;
    grab.current = { px: at.x, py: at.y, x, y, moved: true };
    setFree({ x, y });
    setDragging(true);
    setSummoned(true);
    const move = (e: PointerEvent) => live.current.onMove(e);
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up);
      live.current.onUp();
      live.current.onWatch(true);
      setTimeout(() => setSummoned(false), 2000); // watching did not start: hide again
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  };

  // T0020: ear buttons keep at least 6 px above and below inside the menu bar.
  const small = Math.min(26, menuBar - 12);

  return (
    <div className="overlay" style={{ width, height }}>
      {acting && <div className="edge-glow" aria-hidden="true" />}

      <div className={`island-wrap ${wide ? 'island-wide' : ''}`} style={{
        // Centred by transform, so only width animates and the centre never drifts.
        left: '50%', transform: 'translateX(-50%)', width: islandW, height: islandH, minWidth: NOTCH, minHeight: menuBar,
        transition: `width var(--island-t) ${growW ? 'var(--spring)' : SHRINK}, height var(--island-t) ${growH ? 'var(--spring)' : SHRINK}`,
      }}
        onPointerEnter={() => { host.setHit(true); setPointerIn(true); }} onPointerLeave={() => { host.setHit(false); setPointerIn(false); }}>
        <div className="island" style={{ borderRadius: wide ? '0 0 30px 30px' : '0 0 10px 10px' }}>
          {activity && (waiting > 0 || !!view.held) && (
            <div className="ear ear-left" style={{ height: menuBar }}>
              {waiting > 0 ? (
                <button type="button" className="ear-pill ear-pill-warn" onClick={() => setLaterId(null)} title="Answer the question you put aside">
                  <span className="warn">?</span>{waiting} waiting
                </button>
              ) : (
                <span className="ear-pill" role="status"><span className="warn">!</span>{view.held} held back</span>
              )}
            </div>
          )}
          {learning && (
            <div className="ear ear-left" style={{ height: menuBar }} role="status">
              <span className={`dot ${learning.paused ? '' : 'dot-rec'}`} aria-hidden="true" />
              {learning.paused ? 'Paused' : 'Learning'}
            </div>
          )}
          <div className="ear ear-right" style={{ height: menuBar }}>
            {/* No clock or step count: only news. Routines it found wait here for the after-review. */}
            {learning && view.forecast && fcHidden === view.forecast.caseId && view.forecast.steps.length > 0 && (
              <button type="button" className="ear-pill" onClick={() => setFcHidden(null)} title="Show the forecast">{view.forecast.steps.length} ahead</button>
            )}
            {learning && !!review?.length && (
              <span className="count count-news" aria-label={`${review.length} routines found`}>{review.length} found</span>
            )}
            {phase === 'working' && run && (
              <>
<GlassButton size={small} icon="x" tone="stop" label="Stop" onClick={() => send({ type: 'run:pause', runId: run.id, reason: 'stop' })} />
              </>
            )}
            {phase === 'paused' && run && (
              <>
                <GlassButton size={small} icon="play" tone="go" label="Resume" onClick={() => { send({ type: 'run:resume', runId: run.id }); onAnswered('resume'); }} />
                <GlassButton size={small} icon="x" tone="stop" label="End run" onClick={() => send({ type: 'run:cancel', runId: run.id })} />
              </>
            )}
            {phase === 'done' && result && result.verified > 0 && !card && (
              <span className="done-mark" aria-label={`${result.verified} sent`}><Check />{result.verified}</span>
            )}
          </div>

          {card === 'offer' && suggestion && (
            <Card top={(
              <>
                {suggestion.workflowName && <Workflow name={suggestion.workflowName} />}
                {!!suggestion.steps?.length && (
                  <div className="chips">
                    {suggestion.steps.map((c, i) => (
                      <span key={c.label} className="chip-wrap">
                        {i > 0 && <Arrow />}
                        <span className="chip glass-pill"><AppGlyph app={c.app} />{c.label}</span>
                      </span>
                    ))}
                  </div>
                )}
                {suggestion.estimate && (
                  <div className="estimate"><span>{suggestion.eligible} left</span><span>About {suggestion.estimate.byHandMin} min by hand, {suggestion.estimate.petMin} min for me</span></div>
                )}
              </>
            )}>
              {view.preparing ? (
                <>
                  <Line title={`Writing ${suggestion.eligible} messages…`} sub="From your two examples. Nothing is sent yet." />
                  <span className="busy" role="status" aria-label="Preparing"><Marble size={26} theme={pet} spinning /></span>
                </>
              ) : snoozing === suggestion.id ? (
                <>
                  <Line title="Ask me again in" />
                  <div className="actions">
                    <GlassButton icon="x" label="Back" onClick={() => setSnoozing(null)} />
                    {SNOOZE_MIN.map((m) => (
                      <TextButton key={m} label={`${m} min`}
                        onClick={() => { setSnoozing(null); send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'not_now', muteMinutes: m }); }} />
                    ))}
                  </div>
                </>
              ) : (
                <>
                  <Line title={suggestion.message} />
                  <Actions
                    no={{ label: 'Not now', onClick: () => setSnoozing(suggestion.id) }}
                    yes={{ label: 'Do it', onClick: () => { send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'accept' }); onAnswered('accept'); } }} />
                </>
              )}
            </Card>
          )}

          {card === 'preflight' && preflight && (
            <Card top={fillDraft && ( // T0027: form-fill drafts show their fields, one record at a time
              <div className="fields">
                <div className="fields-head">
                  <span className="fields-name">{fillDraft.name}</span>
                  {fillDrafts.length > 1 && (
                    <span className="fields-pager">
                      <button type="button" aria-label="Previous" disabled={fieldAt === 0} onClick={() => setFieldAt((i) => i - 1)}>‹</button>
                      <span className="count">{fieldAt + 1} / {fillDrafts.length}</span>
                      <button type="button" aria-label="Next" disabled={fieldAt >= fillDrafts.length - 1} onClick={() => setFieldAt((i) => i + 1)}>›</button>
                    </span>
                  )}
                </div>
                {Object.entries(fillDraft.fields!).map(([field, value]) => (
                  <label key={field} className="field-row">
                    <span className="field-key">{field}</span>
                    <input className="field-value" value={fieldEdits[fillDraft.rowId]?.[field] ?? value}
                      onFocus={() => host.setFocus(true)} onBlur={() => host.setFocus(false)}
                      onChange={(e) => { const v = e.target.value; setFieldEdits((all) => ({ ...all, [fillDraft.rowId]: { ...all[fillDraft.rowId], [field]: v } })); }} />
                  </label>
                ))}
              </div>
            )}>
              <Line
                title={`${preflight.drafts.length - skippedIds.size} ${fillDraft ? 'entries' : 'messages'} ready`}
                sub={preflight.flagged.length ? <><span className="warn">!</span>{preflight.flagged.map((f) => f.issue).join(', ')}, skipped</> : undefined} />
              <Actions
                no={{ label: 'Cancel', onClick: () => { host.setFocus(false); send({ type: 'run:cancel', runId: preflight.runId }); } }}
                yes={{ label: 'Start', onClick: () => { host.setFocus(false); send({ type: 'run:approve', runId: preflight.runId, draftVersion: preflight.draftVersion, drafts: withFieldEdits(preflight.drafts, fieldEdits), skippedIds: preflight.flagged.map((f) => f.rowId) }); /* T0027: field edits */ onAnswered('approve'); } }} />
            </Card>
          )}

          {card === 'question' && question && run && (
            <div className="panel panel-col" style={{ top: menuBar }}>
              <Line title={question.prompt} />
              {question.options.map((o) => (
                <button key={o.id} type="button" className={`option glass-pill ${o.evidence.length ? 'glass-pill-match' : ''}`}
                  onClick={() => { send({ type: 'run:answer', runId: run.id, questionId: question.id, pick: o.id, scope: remember ? 'remember' : 'this_row' }); onAnswered('question'); }}>
                  <span>{o.label}</span>
                  {o.evidence.map((e) => <span key={e} className="evidence"><Check />{e}</span>)}
                </button>
              ))}
              {/* Always a way out: the row goes back to the human (executor HAND_BACK), e.g. unexpected_screen has no options. */}
              <button type="button" className="option glass-pill"
                onClick={() => { send({ type: 'run:answer', runId: run.id, questionId: question.id, pick: 'self', scope: 'this_row' }); onAnswered('question'); }}>
                <span>I’ll do this one myself</span>
              </button>
              <label className="remember">
                <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                <span className="switch" aria-hidden="true" />Remember for similar cases
              </label>
            </div>
          )}

          {card === 'rule' && rule && run && (
            <Card>
              <Line title={rule.text} small />
              <Actions
                no={{ label: 'Just this once', onClick: () => { send({ type: 'skill:rule-decision', runId: run.id, ruleId: rule.id, decision: 'once' }); onAnswered('rule'); } }}
                yes={{ label: 'Save rule', onClick: () => { send({ type: 'skill:rule-decision', runId: run.id, ruleId: rule.id, decision: 'save' }); onAnswered('rule'); } }} />
            </Card>
          )}

          {card === 'ask' && view.ask && (() => {
            const a = view.ask;
            const answer = (text: string) => {
              if (!text.trim()) return;
              send({ type: 'cua:reply', runId: a.runId, askId: a.askId, answer: text.trim() });
              setAskDone(a.askId); setReply(''); host.setFocus(false);
            };
            const stop = () => { send({ type: 'cua:stop', runId: a.runId }); setAskDone(a.askId); setReply(''); host.setFocus(false); };
            return (
              <div className="panel ask-card">
                <span className="did-title"><span className="warn">?</span>Not sure, need you</span>
                <span className="ask-prompt">{a.prompt}</span>
                {!!a.options.length && (
                  <div className="ask-options">
                    {a.options.map((o) => <button key={o} className="ask-pill" onClick={() => answer(o)}>{o}</button>)}
                  </div>
                )}
                <form className="ask-reply" onSubmit={(e) => { e.preventDefault(); answer(reply); }}>
                  <input value={reply} placeholder="Or write back…" onChange={(e) => setReply(e.target.value)}
                    onFocus={() => host.setFocus(true)} onBlur={() => host.setFocus(false)}
                    onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); (e.target as HTMLInputElement).blur(); } }} />
                  <GlassButton icon="check" tone="go" label="Send" onClick={() => answer(reply)} />
                  <GlassButton icon="x" tone="stop" label="Cancel" onClick={stop} />
                </form>
              </div>
            );
          })()}

          {card === 'cua' && view.cua && (
            <Card top={
              <div className="did">
                <span className="did-title">{view.cua.rows.length ? `Skipped ${view.cua.rows.length}, not sure` : 'Nothing skipped'}</span>
                {view.cua.rows.map((r) => (
                  <span key={r.rowId} className="did-row cua-row" title={r.options?.join(' · ')}>
                    <span className="warn">!</span><b>{r.rowId}</b>&nbsp;{r.reason}
                  </span>
                ))}
              </div>
            }>
              <Line title="Done" sub={view.cua.summary} small />
              <div className="actions">
                <GlassButton icon="check" tone="go" label="Got it" onClick={() => setCuaSeen(view.cua!.runId)} />
              </div>
            </Card>
          )}

          {card === 'forecast' && view.forecast && (
            <ForecastCard f={view.forecast} pet={pet} top={menuBar} send={send} onHide={() => setFcHidden(view.forecast!.caseId)} />
          )}

          {card === 'quiet' && view.due && (
            <QuietCard people={view.due} top={menuBar} send={send} onHide={() => setFcHidden(quietKey(view.due!))} />
          )}

          {card === 'save' && result && (
            <Card top={!!view.did?.length && (
              <div className="did">
                <span className="did-title">What I did</span>
                {view.did.map((d, i) => <span key={d} className="did-row"><span className="did-n">{i + 1}</span>{d}</span>)}
              </div>
            )}>
              <Line
                title="Save as skill?"
                sub={result.removed?.length ? <><span className="warn">!</span>removed: {result.removed.join(', ')}</>
                  : [`${result.verified} sent`, result.skipped && `${result.skipped} skipped`, result.handedBack && `${result.handedBack} handed back`, result.failed && `${result.failed} failed`].filter(Boolean).join(' · ')} />
              <Actions
                no={{ label: 'Just this once', onClick: () => { send({ type: 'skills:decision', runId: result.runId, decision: 'once' }); onAnswered('save'); } }}
                yes={{ label: 'Save skill', onClick: () => { send({ type: 'skills:decision', runId: result.runId, decision: 'save' }); onAnswered('save'); } }} />
            </Card>
          )}

          {card === 'review' && routine && (
            <Card top={!!routine.frames?.length && (
              <div className="thumbs">{routine.frames.map((src, i) => <img key={i} src={src} alt={`Step ${i + 1}`} />)}</div>
            )}>
              <Line
                title={`Save “${routine.name}” as skill?`}
                sub={`${routine.count}× · ~${Math.max(1, Math.round(routine.totalS / 60))} min${review!.length > 1 ? ` · ${review!.length - 1} more` : ''}`} />
              <Actions
                no={{ label: 'Dismiss', onClick: () => { send({ type: 'review:decision', routineId: routine.id, decision: 'dismiss' }); onAnswered('review'); } }}
                yes={{ label: 'Save skill', onClick: () => { send({ type: 'review:decision', routineId: routine.id, decision: 'save' }); onAnswered('review'); } }} />
            </Card>
          )}

          {activity && <Activity run={run} plan={plan} paused={phase === 'paused'} pet={pet} top={menuBar} unfolded={unfolded} />}

          {settingsOpen && settings && (
            <NotchPanel key={view.settingsTab ?? 'start'} settings={settings} top={menuBar} status={hidden ? 'Off' : view.learning?.paused ? 'Paused' : 'Learning'}
              home={view.home} tab={view.settingsTab} />
          )}

          {acting && run && <div className="progress" style={{ width: `${(run.done / run.total) * 100}%` }} />}
        </div>
      </div>

      {peeking && (
        <Peek pet={pet} side={side} edge={side === 'right' ? left + islandW : left} menuBar={menuBar} asleep={!hidden} onRect={setPeekRect} onPulling={setPulling}
          onGrab={onGrab} onPull={() => onWatch(true)} />
      )}

      <div className={`pet-seat ${petShown ? '' : 'pet-hidden'} ${dragging ? 'is-dragging' : ''} ${summoned && dragging ? 'pet-unpeek' : ''}`} aria-hidden={!petShown}
        style={{
          left: pos.x, top: pos.y, width: petW, height: petH, ['--hide-x' as string]: `${Math.round((free ? 24 : petW) * (side === 'right' && !free ? -1 : 1))}px`,
          ...(summoned && dragging && {
            transformOrigin: `${earX}px ${earY}px`,
            ['--from-rot' as string]: `${side === 'right' ? PEEK_EAR[pet].rot : -PEEK_EAR[pet].rot}deg`, ['--from-scale' as string]: PEEK_EAR[pet].scale / box.scale,
          }),
        }}
        role="button" aria-label={parked ? 'Open the parked question' : acting ? 'Show all steps (drag to move)' : 'Stop watching (drag to move)'}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
        onPointerEnter={() => host.setHit(true)} onPointerLeave={() => { if (!grab.current) host.setHit(false); }}>
        <Pet kind={pet} mood={moodOf(view)} height={petH} />
        {parked && <span className="badge" aria-hidden="true">{run?.parked || 1}</span>}
      </div>

      {forecasting && view.forecast?.target && <MarbleCursor pet={pet} start={{ x: pos.x + petW * 0.3, y: pos.y + petH * 0.8 }} target={{ x: view.forecast.target.fx * width, y: view.forecast.target.fy * height }} paused={view.forecast.status === 'ask'} />}
      {acting && <MarbleCursor pet={pet} start={{ x: pos.x + petW * 0.3, y: pos.y + petH * 0.8 }} target={run?.target && { x: run.target.fx * width, y: run.target.fy * height }} paused={phase === 'paused'} />}
    </div>
  );
}


function Card({ children, top }: { children: ReactNode; top?: ReactNode }) {
  return <div className="panel">{top}<div className="panel-foot">{children}</div></div>;
}

function Arrow() {
  return <svg className="chip-arrow" width="12" height="10" viewBox="0 0 12 10" aria-hidden="true"><path d="M1 5h9M6.5 1.5 10 5 6.5 8.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

/** Neutral app marks (no brand logos): a grid for the sheet, a globe for the browser. */
function AppGlyph({ app }: { app: 'sheet' | 'browser' }) {
  return app === 'sheet'
    ? <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><rect x="1.5" y="1.5" width="11" height="11" rx="2" fill="none" stroke="currentColor" strokeWidth="1.4" /><path d="M1.5 5.5h11M1.5 9h11M5.5 5.5v7" stroke="currentColor" strokeWidth="1.2" /></svg>
    : <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.4" /><path d="M1.5 7h11M7 1.5c-2.4 3-2.4 8 0 11M7 1.5c2.4 3 2.4 8 0 11" fill="none" stroke="currentColor" strokeWidth="1.1" /></svg>;
}

/** T0027: which workflow the offer means, e.g. [sheet] → [browser] Leads → CRM. */
function Workflow({ name }: { name: string }) {
  const { from, to } = workflowEnds(name);
  return (
    <div className="workflow">
      <span className="workflow-ends" aria-hidden="true"><EndGlyph end={from} /><Arrow /><EndGlyph end={to} /></span>
      <span className="workflow-name">{name}</span>
    </div>
  );
}

function EndGlyph({ end }: { end: End }) {
  return end === 'pdf'
    ? <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1.5h5.5L11 4v8.5H3z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" /><path d="M8.5 1.5V4H11M5 7.5h4M5 10h4" fill="none" stroke="currentColor" strokeWidth="1.1" /></svg>
    : <AppGlyph app={end} />;
}

function Line({ title, sub, small }: { title: string; sub?: ReactNode; small?: boolean }) {
  return <div className="line"><span className={small ? 'ask ask-small' : 'ask'}>{title}</span>{sub && <span className="sub">{sub}</span>}</div>;
}

function Actions({ no, yes }: { no: { label: string; onClick: () => void }; yes: { label: string; onClick: () => void } }) {
  return (
    <div className="actions">
      <TextButton label={no.label} onClick={no.onClick} />
      <TextButton primary label={yes.label} onClick={yes.onClick} />
    </div>
  );
}

type RunView = NonNullable<View['run']>;

type Plan = { steps: Array<{ id: string; label: string; app: 'sheet' | 'browser' }>; at: number; action?: string; name?: string };

/** The run's plan and where it is: every step of one lead, the index of the one being done. */
function usePlan(run: RunView | undefined): Plan {
  // Older brains send no plan: then the steps are the actions seen so far, in order.
  const seen = useRef<{ runId?: string; actions: string[] }>({ actions: [] });
  if (!run) return { steps: [], at: 0 };
  const [action, name] = run.label.split(' · ');
  if (seen.current.runId !== run.id) seen.current = { runId: run.id, actions: [] };
  if (action && !seen.current.actions.includes(action)) seen.current.actions = [...seen.current.actions, action];
  const steps = run.steps?.length ? run.steps : seen.current.actions.map((l) => ({ id: l, label: l, app: 'browser' as const }));
  const at = Math.max(0, run.stepId ? steps.findIndex((s) => s.id === run.stepId) : steps.findIndex((s) => s.label === action));
  return { steps, at, action, name };
}

/** The island while the pet acts: the step being done and the lead on one row, the plan below it when unfolded. */
function Activity({ run, plan, paused, pet, top, unfolded }: {
  run?: RunView; plan: Plan; paused: boolean; pet: PetKind; top: number; unfolded: boolean;
}) {
  const current = plan.steps[plan.at]?.label ?? plan.action;
  // The parking frame's note is not news: the question itself shows on the island.
  const note = run?.note && !isParkNote(run.note) ? run.note : undefined;
  return (
    <div className="panel activity" style={{ top }} role="status" aria-live="polite">
      <div className="act-row">
        <span className="act-mark">{paused ? <span className="step-dot" /> : <Marble size={18} theme={pet} spinning />}</span>
        <span className="act-text">
          <span className="act-label">{!run ? 'Starting…' : paused ? 'Paused' : current}</span>
          {run && (note
            ? <span className="act-sub act-sub-ok"><Check />{note}</span>
            : plan.name && <span className="act-sub">{paused && current ? `${current} · ` : ''}{plan.name}</span>)}
        </span>
        {run && <span className="act-lead">{run.lead ?? Math.min(run.done + 1, run.total)}<span className="act-of"> of {run.total}</span></span>}
      </div>
      {run?.message && (
        <div className="act-message">
          <span className="act-message-head">{run.stepId === 'mark' ? 'Sent' : run.stepId === 'send' ? 'Sending' : 'Writing'}</span>
          <p>{run.message}</p>
        </div>
      )}
      {unfolded && (
        <ol className="steps-list act-steps">
          {plan.steps.map((s, i) => {
            const state = i < plan.at ? 'done' : i === plan.at ? 'now' : 'next';
            return (
              <li key={s.id} className={`step step-${state}`} aria-current={state === 'now' ? 'step' : undefined}>
                <span className="step-mark">{state === 'done' ? <Check /> : state === 'now' ? <span className={paused ? 'step-dot' : 'step-live'} /> : <span className="step-ring" />}</span>
                <span className="step-label">{s.label}</span>
                <span className="step-app"><AppGlyph app={s.app} /></span>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

const SHRINK = 'cubic-bezier(0.32, 0.72, 0, 1)'; // T0020: eases out, never past the end size

/** T0020: did `v` last grow (true) or shrink? Changes only when `v` does, so other re-renders keep it. */
function useGrowing(v: number) {
  const last = useRef({ v, grow: true });
  if (v !== last.current.v) last.current = { v, grow: v > last.current.v };
  return last.current.grow;
}

function clamp(v: number, lo: number, hi: number) {
  return Math.min(Math.max(v, lo), Math.max(lo, hi));
}

function loadPos(): { x: number; y: number } | null {
  try {
    const v = JSON.parse(localStorage.getItem(POS_KEY) ?? 'null');
    return v && typeof v.x === 'number' && typeof v.y === 'number' ? v : null;
  } catch {
    return null;
  }
}

function savePos(p: { x: number; y: number } | null) {
  try {
    if (p) localStorage.setItem(POS_KEY, JSON.stringify(p));
    else localStorage.removeItem(POS_KEY);
  } catch { /* storage off: the position lasts until restart */ }
}

function Check() {
  return <svg width="11" height="11" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5 8.5 15 16.5 5.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

const MARBLE_CURSOR = 26;

function MarbleCursor(props: { pet: PetKind; start: { x: number; y: number }; target?: { x: number; y: number }; paused: boolean }) {
  const [pos, setPos] = useState(props.start);
  useEffect(() => {
    if (!props.target) return;
    const id = requestAnimationFrame(() => setPos(props.target!));
    return () => cancelAnimationFrame(id);
  }, [props.target?.x, props.target?.y]);
  // The marble is the cursor: centred on the point it acts on, a ripple each time it lands.
  const r = MARBLE_CURSOR / 2;
  return (
    <div className={`marble-cursor ${props.paused ? 'is-paused' : ''}`} style={{ transform: `translate(${pos.x - r}px, ${pos.y - r}px)` }} aria-hidden="true">
      {props.target && <span key={`${props.target.x},${props.target.y}`} className="marble-ripple" />}
      <Marble size={MARBLE_CURSOR} theme={props.pet} spinning={!props.paused} />
    </div>
  );
}
