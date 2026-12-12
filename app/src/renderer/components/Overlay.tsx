// Everything the pet draws: the island growing out of the notch, the cat beside it,
// the screen-edge glow while it acts, and the marble that works as its cursor.
// Text stays to one short line per card; every decision is a labelled pair of capsules.
// The pet can be dragged anywhere; dropped near the notch it docks again. While it works, the
// island shows what it is doing; hovering it (or clicking the pet) unfolds every planned step.
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import type { PetKind, PetMsg } from '../../shared/protocol';
import { PET_BOX, Pet } from '../pets/Pet';
import { nudgeMs } from '../pets/Sprite';
import { StudyProps } from '../pets/Study';
import { useBoop } from '../pets/boop';
import { Marble } from '../pets/Marble';
import { GlassButton, TextButton } from './Glass';
import { host, launch } from '../lib/host';
import { isParkNote, moodOf, type View } from '../lib/state';
import { ForecastCard, forecastH, PatternOffer, QuietCard, quietH, quietKey } from './ForecastCard'; // T0030
import { NotchPanel, NOTCH_PANEL_H, type Settings } from './NotchPanel'; // T0020
import { withFieldEdits } from '../lib/workflows'; // T0027
import { OFFER_W, OfferCard, offerH } from './OfferCard'; // T0031
import { MAYBE_W, MaybeEar, MaybeList, maybeH, maybeRows } from './MaybeList'; // T0035

interface Props {
  view: View; pet: PetKind; width: number; height: number; menuBar: number;
  send: (m: PetMsg) => void; onWatch: (on: boolean) => void; onAnswered: (what: 'question' | 'rule' | 'save' | 'resume' | 'approve' | 'review' | 'accept') => void;
  /** T0020: hovering the notch opens these settings (the same list as the tray menu). */
  settings?: Settings;
}

const NOTCH = launch.notch; // the idle island hides inside the hardware notch
const EAR = 62;              // visible black beside the notch, kept narrow to leave menu-bar space
const PANEL = 460;
const EAR_OPEN = 130;        // T0032: hovered, the ears widen for the bigger pet and Assist me
const CHIN = 14;             // T0032: hovered, the island hangs a little below the menu bar, so the pet can grow
const DOCK_SNAP = 70;      // dropped this close to its notch seat, the pet docks again
const ACT_H = 48;          // the live activity row under the menu bar
const STEP_H = 30;         // one row of the unfolded step list
/** Height of the message box in the activity: up to 4 lines of what is being sent. */
const messageH = (text?: string) => !text ? 0 : 42 + 17 * Math.min(4, text.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(l.length / 60)), 0));
const POS_KEY = 'pet-position';
const SIDE_KEY = 'pet-side'; // T0020: which side of the notch the docked pet sits on
const NEAR = 14; // T0031: px around the shut island that count as hovering it
const NO_RECT = [-1e6, -1e6, 0, 0]; // T0020: keeps rect indices stable when a slot is empty
// Roaming while a run works: walking speed, how far one walk goes, the rests between walks.
const ROAM_SPEED = 140; // px per second
const ROAM_REACH = 420; // px: the next spot is near the last one, so it wanders instead of jumping
const ROAM_MARGIN = 24;
const ROAM_EASE = 'cubic-bezier(0.37, 0, 0.63, 1)'; // ease-in-out: sets off and arrives softly
const REDUCED_MOTION = typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

export function Overlay({ view, pet, width, height, menuBar, send, onWatch, onAnswered, settings }: Props) {
  const { phase, run, question, rule, result, suggestion, preflight, review } = view;
  const routine = review?.[0];
  const [laterId, setLaterId] = useState<string | null>(null); // a parked question the user put aside
  const [remember, setRemember] = useState(true);
  const [cuaSeen, setCuaSeen] = useState<string | null>(null); // the CUA result card was closed
  const [askDone, setAskDone] = useState<string | null>(null); // the ask the human just answered, until the next one
  const [reply, setReply] = useState('');
  // T0027: form-fill preflight. Which record the field table shows, and the user's edits (rowId → field → value).
  const [fieldAt, setFieldAt] = useState(0);
  const [fieldEdits, setFieldEdits] = useState<Record<string, Record<string, string>>>({});
  useEffect(() => { setFieldAt(0); setFieldEdits({}); }, [preflight?.runId, preflight?.draftVersion]);
  const skippedIds = new Set(preflight?.flagged.map((f) => f.rowId));
  const fillDrafts = preflight?.drafts.filter((d) => d.fields && !skippedIds.has(d.rowId)) ?? [];
  const fillDraft = fillDrafts[Math.min(fieldAt, fillDrafts.length - 1)];
  const acting = phase === 'working' || phase === 'paused';
  // After "not now" on an offer the island says so for a moment, so the dismissal is not silent.
  const [ack, setAck] = useState(false);
  const [pickDone, setPickDone] = useState<string | null>(null); // T0034: this pick list was answered
  useEffect(() => { if (!ack) return; const t = setTimeout(() => setAck(false), 2400); return () => clearTimeout(t); }, [ack]);
  const [fcHidden, setFcHidden] = useState<string | null>(null); // T0030: hidden for this applicant; the ear brings it back
  const forecasting = view.forecast?.status === 'acting' || view.forecast?.status === 'ask';
  // T0035: unsure which process it is: the ear shows a marble ×N, hovering opens the list (with a search).
  const [query, setQuery] = useState(view.searchText ?? '');
  const [maybeHover, setMaybeHover] = useState(false);
  useEffect(() => { if (phase !== 'watching') { setQuery(''); setMaybeHover(false); } }, [phase]);
  useEffect(() => { if (view.searchText) setQuery(view.searchText); }, [view.searchText]); // previews arrive after the first render
  useEffect(() => { // the brain is asked once typing pauses
    const q = query.trim();
    if (!q || q === view.search?.query) return;
    const t = setTimeout(() => send({ type: 'search:query', query: q }), 400);
    return () => clearTimeout(t);
  }, [query]);
  const maybeAvail = phase === 'watching' && (!!view.candidates?.length || !!query.trim());
  const maybeOpen = maybeAvail && (maybeHover || !!query.trim() || !!view.maybeOpen);

  // Which card the island shows, most urgent first. A parked question rides on top of the running work.
  const card =
    view.ask && askDone !== view.ask.askId ? 'ask'
    : phase === 'offer' && suggestion ? 'offer'
    : view.pick && pickDone !== view.pick.id ? 'pick' // T0034
    : phase === 'preflight' && preflight ? 'preflight'
    : rule ? 'rule' // short-lived and answers the question that caused it, so it goes first
    : question && laterId !== question.id ? 'question'
    : view.cua && cuaSeen !== view.cua.runId ? 'cua'
    : phase === 'done' && result?.canSave ? 'save'
    : view.forecast && !acting && phase !== 'off' && fcHidden !== view.forecast.caseId ? 'forecast' // T0030
    : view.due?.length && !acting && phase !== 'off' && fcHidden !== quietKey(view.due) ? 'quiet'
    : routine && !acting ? 'review'
    : maybeOpen ? 'maybe' // T0035
    : ack && !acting ? 'ack'
    : null;
  // Done reports the steps the offer promised (same names), or the actions seen when there was no offer.
  const doneSteps = suggestion?.steps?.length ? suggestion.steps.map((c) => c.label) : view.did ?? [];
  const earStop = phase === 'watching' || phase === 'muted'; // the ear's Stop (watchEars below) is on while a forecast card shows
  // T0030: an HR routine we can repeat is offered like the ERP workflow (OfferCard)
  const patternOffer = card === 'quiet' && !!view.pattern?.action;
  const cardH = card === 'forecast' ? forecastH(view.forecast!, earStop) : patternOffer ? offerH(menuBar, true) : card === 'quiet' ? quietH(view.due!, view.pattern) : card === 'question' ? 44 + (question!.options.length + 2) * 40
    : card === 'rule' ? 60
    : card === 'preflight' ? (preflight!.flagged.length ? 76 : 60) + (fillDraft ? 22 + Object.keys(fillDraft.fields!).length * 28 : 0) // T0027: field table
    : card === 'offer' ? offerH(menuBar, !!suggestion!.steps?.length) // T0031
    : card === 'maybe' ? maybeH(maybeRows(view, query).rows.length) // T0035
    : card === 'ask' ? 70 + 40 + (view.ask!.options.length ? 40 : 0) + 52
    : card === 'cua' ? 60 + 22 + view.cua!.rows.length * 40
    : card === 'save' ? 60 + 46 + (doneSteps.length ? 20 + doneSteps.length * 20 : 0)
    : card === 'pick' ? 96 + view.pick!.candidates.length * 38
    : card === 'review' && routine!.frames?.length ? 60 + 48
    : card ? 60 : 0;

  // T0020: hovering the notch grows the island into the settings panel. Cards always win, and it
  // stays shut while the pet acts. Hover comes from main's cursor poll (index 0 = the island).
  const [dragging, setDragging] = useState(false);
  const [hoverAt, setHoverAt] = useState(-1);
  useEffect(() => host.onHover(setHoverAt), []);
  const [pointerIn, setPointerIn] = useState(false); // plain browser: no cursor poll from main
  const [panelOpen, setPanelOpen] = useState(false);
  // Never while the pet is held: then the whole screen is rect 0, which is not the island.
  // T0036: off and watching alike; never while it works or a card is up.
  const panelOK = !!settings && !card && !acting && !dragging && (phase === 'off' || phase === 'watching' || phase === 'muted');
  const overIsland = hoverAt === 0 || pointerIn;
  // T0031: hovering near the notch opens the full view, while off and while watching alike. After
  // "Assist me" it stays shut until the pointer has left, or it would reopen right under the cursor.
  const [hoverBlocked, setHoverBlocked] = useState(false);
  useEffect(() => { if (!overIsland) setHoverBlocked(false); }, [overIsland]);
  useEffect(() => {
    if (!panelOK || hoverBlocked) return setPanelOpen(false);
    const t = setTimeout(() => setPanelOpen(overIsland), overIsland ? 90 : 300);
    return () => clearTimeout(t);
  }, [overIsland, panelOK, hoverBlocked]);
  useEffect(() => { // T0035: same timing as the home panel: opens fast, closes a little later
    if (!maybeAvail) return setMaybeHover(false);
    const t = setTimeout(() => setMaybeHover(overIsland), overIsland ? 90 : 350);
    return () => clearTimeout(t);
  }, [overIsland, maybeAvail]);
  const assist = () => { setPanelOpen(false); setHoverBlocked(true); onWatch(true); };
  // while Marble writes or sends for the forecast, the one Stop stops that first; pressed again it ends Assist me
  const stopAssist = () => { if (card === 'forecast' && view.forecast?.status === 'acting') send({ type: 'forecast:stop' }); else onWatch(false); };
  // T0032: hover only widens the island (pet, Assist me); a click on the sleeping pet opens the pet picker below.
  const expanded = !!settings && ((panelOK && panelOpen) || (!card && !!(view.settingsOpen || view.peek)));
  const [gearOn, setGearOn] = useState(false);
  useEffect(() => { if (!expanded) setGearOn(false); }, [expanded]);
  const petsOpen = expanded && (gearOn || !!view.settingsOpen);
  const head = menuBar + (expanded ? CHIN : 0); // the row of the pet and the ear controls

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

  const wide = !!card || petsOpen || activity;
  const panelH = card ? cardH : petsOpen ? NOTCH_PANEL_H : activityH;

  // Off = nothing is recorded, so nothing is shown: the island hides in the notch and the cat is gone
  // (T0014). Watching comes back from the tray or Cmd+Shift+.
  const hidden = phase === 'off';
  // Learning Mode (T0016): red dot + time + steps beside the notch while it watches.
  const learning = phase === 'watching' && !card ? view.learning : undefined;
  // T0031: watching = a stop button in the island's right ear; the pet has popped out and sits beside the notch.
  const watchEars = (phase === 'watching' || phase === 'muted') && card !== 'offer' && !patternOffer;
  // T0036: off, the pet sleeps grey and small in the island's left ear (hovering wakes it; now and then it
  // wakes by itself and points at the notch). Assist me on, it is the full-size pet (draggable): over the
  // island's left ear, on the black, while the island is shut; beside the island's edge as soon as the island
  // opens a card (it slides out as the island grows); roaming while it works.
  const earPet = hidden;
  const asleep = hidden && earPet && !expanded;
  const nudging = useNudge(asleep, nudgeMs(pet), !!view.nudge);
  // watchEars: the island must reach past the hardware notch, or the Stop button sits behind it, unseen.
  const ears = acting || phase === 'done' || !!learning || earPet || watchEars;
  const expandedW = Math.max(PANEL, NOTCH + EAR_OPEN * 2);
  const islandW = card === 'offer' || patternOffer ? OFFER_W : card === 'maybe' ? MAYBE_W : expanded ? expandedW : wide ? PANEL : ears ? NOTCH + EAR * 2 : NOTCH;
  const islandH = head + panelH;
  // T0020: the island grows with a bounce but shrinks without one: a spring that overshoots while
  // shrinking makes it briefly narrower than its end size, and the cat hiding behind it shows.
  const growW = useGrowing(islandW), growH = useGrowing(islandH);
  const left = (width - islandW) / 2;
  const box = PET_BOX[pet];
  const petH = Math.round(menuBar * box.scale);
  // Beside the hardware notch the cat must not overlap it: the notch has no pixels.
  const petW = petH * box.ratio;
  const parked = question && laterId === question.id;
  const waiting = parked ? 1 + (view.queue?.length ?? 0) : 0;
  const catHidden = hidden;
  const inIsland = hidden; // the offer card holds no pet: it waits beside the card
  const dozing = phase === 'muted';

  // Dragging: `free` is where the user put the pet (top-left, window px), null = docked by the notch.
  const [free, setFree] = useState<{ x: number; y: number } | null>(() => loadPos());
  const grab = useRef<{ px: number; py: number; x: number; y: number; moved: boolean } | null>(null);
  // T0020: two seats, either side of the notch; a dropped pet docks on the nearer one.
  const [side, setSide] = useState<'left' | 'right'>(() => (localStorage.getItem(SIDE_KEY) === 'right' ? 'right' : 'left'));
  // On the right the Stop button sits in the ear: there the watching pet stays clear of it.
  // T0036: shut island: as far onto the black ear as it goes without reaching the hardware notch; a card: beside it.
  const tuck = (s: 'left' | 'right') => wide || !ears || (s === 'right' && watchEars) ? 0 : Math.min(petW, EAR - 4);
  const seatX = (s: 'left' | 'right') => s === 'left' ? left + tuck(s) - petW : left + islandW - tuck(s);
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
  const seated = !catHidden && !inIsland;
  // Roaming while it works: the cat leaves the notch and wanders the screen, so you see the work is
  // happening and that the pet is doing it. When the run pauses, asks or ends it walks back to its
  // seat, at walking speed, and only then tucks into the notch: it never jumps or vanishes far away.
  const roaming = phase === 'working' && !card && !question && !dragging && seated && !REDUCED_MOTION;
  const roam = useRoam(roaming, pos, { width, height, petW, petH, top: islandH + ROAM_MARGIN });
  const petShown = seated || !!roam; // out roaming (or walking home): stays visible until it is back
  const at = roam ?? pos; // where the cat is drawn (and where the marble flies out of)
  // The marble cursor comes out of the pet and rolls back into it: from the ear while the pet sits there.
  const marbleHome = petShown ? { x: at.x + petW * 0.3, y: at.y + petH * 0.8 } : { x: left + 28, y: menuBar * 0.6 };
  const handTarget = acting ? run?.target : view.forecast?.target;
  // Assist me on and nothing else going on: the pet studies what you do (glasses, a book), and
  // shows the icon of the app you switch to for a moment. A side bonus, kept small on purpose.
  const seatMood = dozing && !card ? 'sulk' : moodOf(view);
  const studying = phase === 'watching' && seated && !dozing && !dragging && seatMood === 'idle';
  const front = useFrontApp() ?? view.front;
  const frontShown = useFlash(studying ? front?.name : undefined, 2400);
  useEffect(() => {
    // While dragging the whole screen catches the pointer, so a fast drag never slips off the pet.
    host.setRects(dragging ? [[0, 0, width, height]] : [
      // T0031: the shut island catches the pointer a little around it too (hover near the notch opens it)
      wide ? [left, 0, islandW, islandH] : [left - NEAR, 0, islandW + NEAR * 2, islandH + NEAR], !petShown || roam ? NO_RECT : [pos.x, pos.y, petW, petH], // roaming: click-through, the run's real clicks never land on it
    ]);
  }, [petShown, !!roam, dragging, wide, left, islandW, islandH, pos.x, pos.y, petW, petH, width, height]);

  const [seatBoop, boopSeat] = useBoop();
  const [earBoop, boopEar] = useBoop(); // T0036: the pet in the ear
  useEffect(() => { // Done: the pet celebrates the result with a hop and a heart (back in the notch by then)
    if (card !== 'save') return;
    const t = setTimeout(earPet ? boopEar : boopSeat, 450);
    return () => clearTimeout(t);
  }, [card === 'save', result?.runId]);
  const onPetClick = () => {
    boopSeat(); // every click gets a little reaction, whatever the click then does
    if (question) return setLaterId(parked ? null : question.id); // the cat toggles the parked question
    if (acting && run) return setStepsPinned((p) => !p); // the cat pins the unfolded step list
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

  // The ear pet grows 1.3x from its left edge when the island opens; a transform does not push
  // its neighbours, so the recording dot moves out by the growth to keep its distance.
  const earGap = 4 + (expanded ? Math.round((menuBar - 2) * box.ratio * 0.3) : 0);
  // T0020: ear buttons keep at least 6 px above and below inside the menu bar.
  const small = Math.min(26, menuBar - 12);

  return (
    <div className="overlay" style={{ width, height }}>
      {acting && <div className="edge-glow" aria-hidden="true" />}

      <div className={`island-wrap ${wide || expanded ? 'island-wide' : ''} ${petsOpen && !card ? 'island-settings' : ''} ${expanded ? 'island-open' : ''}`} style={{
        // Centred by transform, so only width animates and the centre never drifts.
        left: '50%', transform: 'translateX(-50%)', width: islandW, height: islandH, minWidth: NOTCH, minHeight: menuBar,
        transition: `width var(--island-t) ${growW ? 'var(--spring)' : SHRINK}, height var(--island-t) ${growH ? 'var(--spring)' : SHRINK}`,
      }}
        onPointerEnter={() => { host.setHit(true); setPointerIn(true); }} onPointerLeave={() => { host.setHit(false); setPointerIn(false); }}>
        <div className="island" style={{ borderRadius: wide ? '0 0 30px 30px' : expanded ? '0 0 12px 12px' : '0 0 10px 10px' }}>
          {activity && (waiting > 0 || !!view.held) && (
            <div className="ear ear-left" style={{ height: head }}>
              {waiting > 0 ? (
                <button type="button" className="ear-pill ear-pill-warn" onClick={() => setLaterId(null)} title="Answer the question you put aside">
                  <span className="warn">?</span>{waiting} waiting
                </button>
              ) : (
                <span className="ear-pill" role="status"><span className="warn">!</span>{view.held} held back</span>
              )}
            </div>
          )}
          {earPet && (
            <div className="ear ear-left" style={{ height: head }}>
              {/* Off: asleep and grey (hovered too). Hovered, a click opens the pet picker. */}
              <button type="button" className={`ear-pet is-off ${asleep ? 'is-asleep' : ''} ${nudging ? 'is-nudging' : ''}`}
                onClick={() => { if (expanded) setGearOn((o) => !o); else boopEar(); }}
                aria-label="Choose your pet" aria-expanded={petsOpen} title="Choose your pet"
                onPointerEnter={() => host.setHit(true)}>
                <span className={`ear-pet-art ${expanded ? 'is-big' : ''}`}>
                  <span className="boop" ref={earBoop}>
                    <Pet kind={pet} mood="idle" pose={!asleep ? undefined : nudging ? 'nudge' : 'sleep'} height={menuBar - 2} />
                  </span>
                </span>
                {asleep && !nudging && <span className="ear-zzz" aria-hidden="true"><i>z</i><i>z</i><i>z</i></span>}
                {nudging && <span className="ear-hint" aria-hidden="true"><i /><i /><i /></span>}
              </button>
            </div>
          )}
          <div className="ear ear-right" style={{ height: head }}>
            {/* No clock or step count: only news. Routines it found wait here for the after-review. */}
            {learning && view.forecast && fcHidden === view.forecast.caseId && view.forecast.steps.length > 0 && (
              <button type="button" className="ear-pill" onClick={() => setFcHidden(null)} title="Show the forecast">{view.forecast.steps.length} ahead</button>
            )}
            {learning && !!review?.length && (
              <span className="count count-news" aria-label={`${review.length} skills found`}>{review.length} found</span>
            )}
            {phase === 'watching' && !!view.candidates?.length && (!card || card === 'maybe') && <MaybeEar n={view.candidates.length} pet={pet} open={card === 'maybe'} />}
            {watchEars && ( // T0031: Assist me can always be cancelled here, cards or not
              <button type="button" className="ear-stop" style={{ height: small }} onClick={stopAssist} onPointerEnter={() => host.setHit(true)}
                aria-label="Stop Assist me" title="Stop Assist me">
                <span className={`ear-stop-glyph ${dozing ? '' : 'is-rec'}`} aria-hidden="true" />Stop
              </button>
            )}
            {hidden && expanded && ( // T0031: the home's one action while off: start
              <button type="button" className="ear-assist" onClick={assist} onPointerEnter={() => host.setHit(true)}>
                <span className="dot dot-rec" aria-hidden="true" />Assist me
              </button>
            )}
            {card === 'offer' && suggestion && !view.preparing && <span className="ear-pill ear-pill-news">Found a skill</span>}
            {acting && run && ( // pause to look (Esc does the same), or cancel the whole run: nothing more is sent
              <>
                {phase === 'working'
                  ? <EarButton height={small} glyph="pause" label="Pause" title="Pause (Esc)" onClick={() => send({ type: 'run:pause', runId: run.id, reason: 'stop' })} />
                  : <EarButton height={small} glyph="play" label="Resume" tone="go" onClick={() => { send({ type: 'run:resume', runId: run.id }); onAnswered('resume'); }} />}
                <EarButton height={small} glyph="stop" label="Cancel" title="Cancel the run: stops now, nothing more is sent" tone="stop" onClick={() => send({ type: 'run:cancel', runId: run.id })} />
              </>
            )}
            {phase === 'done' && result && result.verified > 0 && !card && (
              <span className="done-mark" aria-label={`${result.verified} sent`}><Check />{result.verified}</span>
            )}
          </div>

          {card === 'offer' && suggestion && ( // T0031
            <OfferCard s={suggestion} pet={pet} menuBar={menuBar} preparing={view.preparing}
              onDiscard={() => { send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'not_now' }); setAck(true); }}
              onAccept={() => { send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'accept' }); onAnswered('accept'); }}
              onOther={(text) => send({ type: 'pet:choice', suggestionId: suggestion.id, traceId: suggestion.traceId, choice: 'something_else', editedText: text })} />
          )}

          {card === 'maybe' && ( // T0035
            <div className="maybe-wrap" style={{ top: head }}>
              <MaybeList view={view} pet={pet} query={query} onType={setQuery}
                onPick={(key, from) => { send({ type: 'pet:pick', key, from }); setQuery(''); setMaybeHover(false); }}
                onClose={() => setMaybeHover(false)} />
            </div>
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
                title={`${preflight.drafts.length - skippedIds.size} of ${preflight.drafts.length} ${fillDraft ? 'entries' : 'messages'} ready`}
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

          {card === 'pick' && view.pick && (() => { // T0034: after "No, something else", the person picks the workflow
            const p = view.pick;
            const pick = (key: string | null) => { send({ type: 'pet:picked', pickId: p.id, key }); setPickDone(p.id); };
            return (
              <div className="panel cands picks">
                <span className="did-title">{p.message}</span>
                {p.candidates.map((c) => (
                  <button key={c.key} type="button" className="cand cand-pick" onClick={() => pick(c.key)} onPointerEnter={() => host.setHit(true)}>
                    <span className="cand-name">{c.name}</span>
                    <span className="cand-bar"><i style={{ width: `${Math.round(c.p * 100)}%` }} /></span>
                    <span className="cand-p">{Math.round(c.p * 100)}%</span>
                  </button>
                ))}
                <div className="actions picks-foot">
                  <TextButton label={p.candidates.length ? 'None of these' : 'OK'} onClick={() => pick(null)} />
                </div>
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
            <ForecastCard f={view.forecast} pet={pet} top={menuBar} send={send} earStop={earStop} onHide={() => setFcHidden(view.forecast!.caseId)} />
          )}

          {patternOffer && view.due && (
            <PatternOffer key={quietKey(view.due)} people={view.due} pattern={view.pattern!} pet={pet} menuBar={menuBar} send={send}
              onHide={() => { setFcHidden(quietKey(view.due!)); send({ type: 'forecast:dismiss' }); }} />
          )}

          {card === 'quiet' && !patternOffer && view.due && (
            <QuietCard people={view.due} pattern={view.pattern} top={menuBar} send={send} onHide={() => { setFcHidden(quietKey(view.due!)); if (view.pattern) send({ type: 'forecast:dismiss' }); }} />
          )}

          {card === 'save' && result && (() => {
            const total = result.verified + result.skipped + result.handedBack + result.failed;
            const est = suggestion?.estimate;
            const saved = est ? Math.max(1, est.byHandMin - est.petMin) : 0;
            return (
            <Card top={
              <>
                <div className="done-head">
                  <span className="done-big"><span className="done-check"><Check /></span>{result.verified} of {total} {/erp/i.test(suggestion?.workflowName ?? '') ? 'booked' : /crm|form/i.test(suggestion?.workflowName ?? '') ? 'saved' : 'sent'}</span>
                  <span className="sub">{[result.skipped && `${result.skipped} skipped`, result.handedBack && `${result.handedBack} handed back`, result.failed && `${result.failed} failed`, saved && `about ${saved} min saved`].filter(Boolean).join(' · ') || 'all done'}</span>
                </div>
                {doneSteps.length > 0 && (
                  <div className="did">
                    <span className="did-title">Steps I took</span>
                    {doneSteps.map((d, i) => <span key={`${i}-${d}`} className="did-row"><span className="did-n">{i + 1}</span>{d}</span>)}
                  </div>
                )}
              </>
            }>
              <Line
                title="Save as skill?"
                sub={result.removed?.length ? <><span className="warn">!</span>removed: {result.removed.join(', ')}</> : 'Next time I can offer it right away'} />
              <Actions
                no={{ label: 'Just this once', onClick: () => { send({ type: 'skills:decision', runId: result.runId, decision: 'once' }); onAnswered('save'); } }}
                yes={{ label: 'Save skill', onClick: () => { send({ type: 'skills:decision', runId: result.runId, decision: 'save' }); onAnswered('save'); } }} />
            </Card>
            );
          })()}

          {card === 'ack' && (
            <Card><Line title="Okay, not now" sub="I’ll keep watching and ask another time" small /></Card>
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

          {petsOpen && settings && (
            <NotchPanel key={view.settingsTab ?? 'start'} settings={settings} top={head} status={hidden ? 'Off' : 'Watching'}
              home={view.home} tab={view.settingsTab} />
          )}

          {acting && run && <div className="progress" style={{ width: `${(run.done / run.total) * 100}%` }} />}
        </div>
      </div>

      <div className={`pet-seat ${petShown ? '' : 'pet-hidden'} ${dozing && !card ? 'is-dozing' : ''} ${dragging ? 'is-dragging' : ''} ${roam ? 'is-roaming' : ''} ${roam?.walking ? 'is-walking' : ''} ${roam?.faceLeft ? 'face-left' : ''}`} aria-hidden={!petShown}
        style={{
          left: at.x, top: at.y, width: petW, height: petH,
          ...(roam && { transition: `left ${roam.ms}ms ${ROAM_EASE}, top ${roam.ms}ms ${ROAM_EASE}, opacity 0.4s` }), ['--hide-x' as string]: `${Math.round((free ? 24 : petW) * (side === 'right' && !free ? -1 : 1))}px`,
        }}
        role="button" aria-label={parked ? 'Open the parked question' : acting ? 'Show all steps (drag to move)' : dozing ? 'Assist me is paused (drag to move)' : 'Assist me is on (drag to move)'}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
        onPointerEnter={() => host.setHit(true)} onPointerLeave={() => { if (!grab.current) host.setHit(false); }}>
        <span className="pet-face"><span className="pet-body"><span className="boop" ref={seatBoop}><Pet kind={pet} mood={seatMood} height={petH}>{studying && <StudyProps kind={pet} />}</Pet></span></span></span>
        {parked && <span className="badge" aria-hidden="true">{run?.parked || 1}</span>}
        {studying && front && frontShown && ( // the app in front, for a moment: on the pet's outer side, away from the notch
          <span key={front.name} className={`study-app ${!free && (bumped ?? side) === 'right' ? 'is-right' : ''}`} aria-hidden="true">
            {front.icon ? <img src={front.icon} alt="" draggable={false} /> : <AppGlyph app="browser" />}
          </span>
        )}
      </div>

      <MarbleCursor pet={pet} active={acting || (forecasting && !!view.forecast?.target)} start={marbleHome}
        target={handTarget && { x: handTarget.fx * width, y: handTarget.fy * height }} paused={acting ? phase === 'paused' : view.forecast?.status === 'ask'} />
    </div>
  );
}

/** A labelled pill for the right ear: run controls read as words, not as icons to guess. */
function EarButton({ height, glyph, label, title, tone, onClick }: {
  height: number; glyph: 'pause' | 'play' | 'stop'; label: string; title?: string; tone?: 'go' | 'stop'; onClick: () => void;
}) {
  return (
    <button type="button" className={`ear-stop ${tone ? `ear-btn-${tone}` : ''}`} style={{ height }} onClick={onClick}
      onPointerEnter={() => host.setHit(true)} aria-label={title ?? label} title={title ?? label}>
      <span className={`ear-glyph ear-glyph-${glyph}`} aria-hidden="true" />{label}
    </button>
  );
}

function Card({ children, top }: { children: ReactNode; top?: ReactNode }) {
  return <div className="panel">{top}<div className="panel-foot">{children}</div></div>;
}

/** Neutral app marks (no brand logos): a grid for the sheet, a globe for the browser. */
function AppGlyph({ app }: { app: 'sheet' | 'browser' }) {
  return app === 'sheet'
    ? <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><rect x="1.5" y="1.5" width="11" height="11" rx="2" fill="none" stroke="currentColor" strokeWidth="1.4" /><path d="M1.5 5.5h11M1.5 9h11M5.5 5.5v7" stroke="currentColor" strokeWidth="1.2" /></svg>
    : <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.4" /><path d="M1.5 7h11M7 1.5c-2.4 3-2.4 8 0 11M7 1.5c2.4 3 2.4 8 0 11" fill="none" stroke="currentColor" strokeWidth="1.1" /></svg>;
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

/** Idle nudge: asleep, the pet wakes now and then for `ms` (looks at the notch, points, dozes off).
 * The first one comes early so a new user sees it; `now` (previews) starts it at once. */
function useNudge(asleep: boolean, ms: number, now: boolean): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    setOn(false);
    if (!asleep || REDUCED_MOTION) return;
    let timer: ReturnType<typeof setTimeout>;
    const wait = (delay: number) => { timer = setTimeout(() => { setOn(true); timer = setTimeout(() => { setOn(false); wait(18_000 + Math.random() * 14_000); }, ms); }, delay); };
    wait(now ? 300 : 7000);
    return () => clearTimeout(timer);
  }, [asleep, ms, now]);
  return on;
}

/** The app in front while Assist me is on (name and icon), from main's poll. Undefined outside Electron. */
function useFrontApp() {
  const [front, setFront] = useState<{ name: string; icon?: string }>();
  useEffect(() => host.onFront(setFront), []);
  return front;
}

/** True for `ms` each time `key` changes to something (a new app came to the front). */
function useFlash(key: string | undefined, ms: number): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!key) return setOn(false);
    setOn(true);
    const t = setTimeout(() => setOn(false), ms);
    return () => clearTimeout(t);
  }, [key, ms]);
  return on;
}

type Roam = { x: number; y: number; ms: number; walking: boolean; faceLeft: boolean };

/** While `on`: the cat steps out from `from` (its seat), then walks to a random nearby spot, rests,
 * and walks on. When `on` ends it walks back to `from` at the same speed; null once it is there.
 * Every move is a walk (a CSS transition from wherever it is), so it never teleports. */
function useRoam(on: boolean, from: { x: number; y: number },
  area: { width: number; height: number; petW: number; petH: number; top: number }): Roam | null {
  const [roam, setRoam] = useState<Roam | null>(null);
  const live = useRef({ from, area });
  live.current = { from, area };
  const cur = useRef<{ x: number; y: number } | null>(null); // where the last walk ends (null = seated)
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const go = (next: { x: number; y: number }, then: () => void) => {
      const here = cur.current ?? live.current.from;
      const ms = clamp((Math.hypot(next.x - here.x, next.y - here.y) / ROAM_SPEED) * 1000, 500, 6000);
      setRoam({ ...next, ms, walking: true, faceLeft: next.x < here.x - 1 });
      cur.current = next;
      timer = setTimeout(then, ms);
    };
    if (!on) {
      if (!cur.current) return; // already home
      const home = () => {
        const seat = live.current.from;
        const c = cur.current!;
        if (Math.hypot(seat.x - c.x, seat.y - c.y) > 2) return go(seat, home); // the seat moved: walk on
        cur.current = null;
        setRoam(null); // drawn at the seat now, exactly where the walk ended
      };
      go(live.current.from, home);
      return () => clearTimeout(timer);
    }
    let first = !cur.current; // coming out of the seat (not resuming mid-screen)
    const wander = () => {
      const a = live.current.area, c = cur.current ?? live.current.from;
      const maxX = Math.max(ROAM_MARGIN, a.width - a.petW - ROAM_MARGIN);
      const minY = Math.min(a.top, a.height - a.petH - ROAM_MARGIN), maxY = a.height - a.petH - ROAM_MARGIN;
      const angle = Math.random() * Math.PI * 2, dist = ROAM_REACH * (0.4 + Math.random() * 0.6);
      // First a hop straight down, clear of the island; every spot after that is below it too, so
      // no walk ever crosses the notch.
      const next = first ? { x: c.x, y: minY + Math.random() * 40 }
        : { x: clamp(c.x + Math.cos(angle) * dist, ROAM_MARGIN, maxX), y: clamp(c.y + Math.sin(angle) * dist, minY, maxY) };
      first = false;
      go(next, () => {
        setRoam((r) => r && { ...r, walking: false });
        timer = setTimeout(wander, 800 + Math.random() * 2200); // sits a moment, then walks on
      });
    };
    timer = setTimeout(wander, cur.current ? 300 : 600); // first it pops out beside the notch
    return () => clearTimeout(timer);
  }, [on]);
  return roam;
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

function MarbleCursor({ pet, active, start, target, paused }: {
  pet: PetKind; active: boolean; start: { x: number; y: number }; target?: { x: number; y: number } | null; paused: boolean;
}) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null); // null = the marble is in the pet
  const home = useRef(start);
  home.current = start; // the pet walks around: roll back to where it is now
  useEffect(() => {
    if (active) return setPos((p) => p ?? home.current);
    setPos((p) => p && home.current);
    const t = setTimeout(() => setPos(null), 800); // after the 0.75 s glide
    return () => clearTimeout(t);
  }, [active]);
  useEffect(() => {
    if (!active || !target) return;
    // Two frames: the marble must be painted at the pet once, or it would jump instead of glide.
    let id = requestAnimationFrame(() => { id = requestAnimationFrame(() => setPos(target)); });
    return () => cancelAnimationFrame(id);
  }, [active, target?.x, target?.y]);
  if (!pos) return null;
  // The marble is the cursor: centred on the point it acts on, a ripple each time it lands.
  const r = MARBLE_CURSOR / 2;
  return (
    <div className={`marble-cursor ${active ? '' : 'is-leaving'} ${active && paused ? 'is-paused' : ''}`} style={{ transform: `translate(${pos.x - r}px, ${pos.y - r}px)` }} aria-hidden="true">
      {active && target && <span key={`${target.x},${target.y}`} className="marble-ripple" />}
      <span className="marble-morph"><Marble size={MARBLE_CURSOR} theme={pet} spinning={!paused} /></span>
    </div>
  );
}
