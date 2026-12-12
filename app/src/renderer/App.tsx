import { useEffect, useReducer, useRef, useState } from 'react';
import type { Allowlist, BrainMsg, PetKind, PetMsg } from '../shared/protocol';
import { Overlay } from './components/Overlay';
import { Stage } from './components/Stage';
import { connectBrain, type Brain, type Source } from './lib/brain';
import { host, launch } from './lib/host';
import { answered, initialView, reduce, withAllowlist, type View } from './lib/state';
import { PREVIEWS } from './lib/previews';
import { petKind } from './pets/Pet';
import type { Settings } from './components/NotchPanel';

type Answer = 'question' | 'rule' | 'save' | 'resume' | 'approve' | 'review' | 'accept';
type Action = { kind: 'msg'; msg: BrainMsg } | { kind: 'set'; view: View } | { kind: 'answered'; what: Answer } | { kind: 'allowlist'; allowlist: Allowlist };
// Local answers go through the reducer so a brain reply that lands in the same tick (rule card) is not overwritten.
const reducer = (v: View, a: Action) => (a.kind === 'msg' ? reduce(v, a.msg) : a.kind === 'answered' ? answered(v, a.what) : a.kind === 'allowlist' ? withAllowlist(v, a.allowlist) : a.view);

export function App() {
  const [view, dispatch] = useReducer(reducer, initialView);
  const [pet, setPet] = useState<PetKind>(launch.pet);
  const [source, setSource] = useState<Source>('demo');
  const [detailed, setDetailed] = useState(launch.detailed);
  const [size, setSize] = useState({ w: innerWidth, h: innerHeight });
  const brain = useRef<Brain | null>(null);
  const viewRef = useRef(view);
  viewRef.current = view;

  const send = (msg: PetMsg) => brain.current?.send(msg);

  useEffect(() => {
    const still = PREVIEWS.find((p) => p.label.toLowerCase().replace(' ', '-') === launch.preview);
    if (still) { dispatch({ kind: 'set', view: still.view }); return; }
    const b = connectBrain((msg) => dispatch({ kind: 'msg', msg }), setSource, launch.useBrain && launch.mode === 'overlay');
    brain.current = b;
    const cancel = () => {
      // Esc: pause a run, decline an offer, cancel a preflight. Never ends a paused run by accident.
      const v = viewRef.current;
      if (v.run && v.phase === 'working') b.send({ type: 'run:pause', runId: v.run.id, reason: 'esc' });
      else if (v.phase === 'offer' && v.suggestion && !v.preparing) b.send({ type: 'pet:choice', suggestionId: v.suggestion.id, traceId: v.suggestion.traceId, choice: 'not_now' });
      else if (v.phase === 'preflight' && v.preflight) b.send({ type: 'run:cancel', runId: v.preflight.runId });
    };
    const offs = [
      host.onPet((p) => setPet(petKind(p))),
      host.onWatch((on) => b.send({ type: 'watch:toggle', watching: on })),
      host.onEscape(cancel),
      host.onRestart(() => b.restart()),
      host.onReview(() => b.send({ type: 'review:list' })),
      host.onDetailed(setDetailed),
    ];
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') cancel(); };
    const onResize = () => setSize({ w: innerWidth, h: innerHeight });
    addEventListener('keydown', onKey);
    addEventListener('resize', onResize);
    return () => { offs.forEach((off) => off()); removeEventListener('keydown', onKey); removeEventListener('resize', onResize); b.close(); };
  }, []);

  // Tell the brain the offer was really displayed, so a dismissal is not mistaken for silence (T0011).
  useEffect(() => {
    if (view.phase === 'offer' && view.suggestion) send({ type: 'pet:shown', suggestionId: view.suggestion.id, traceId: view.suggestion.traceId });
  }, [view.phase, view.suggestion?.id]);

  useEffect(() => { host.watchChanged(view.phase !== 'off'); }, [view.phase === 'off']);

  const onWatch = (on: boolean) => send({ type: 'watch:toggle', watching: on });
  const onAnswered = (what: Answer) => dispatch({ kind: 'answered', what });
  const choosePet = (p: PetKind) => { setPet(p); host.setPet(p); };
  // T0020: the notch panel; the same SETTINGS also build the tray menu in main.
  const settings: Settings = {
    state: { watching: view.phase !== 'off', pet, detailed },
    toggle: (id, next) => { if (id === 'watching') onWatch(next); else { setDetailed(next); host.detailedChanged(next); } },
    choose: (_id, value) => choosePet(value),
    action: (id) => { if (id === 'review') send({ type: 'review:list' }); else if (id === 'restart') brain.current?.restart(); else host.quit(); },
    // T0021: the notch home
    refresh: () => send({ type: 'home:get' }),
    setAllowlist: (allowlist) => { dispatch({ kind: 'allowlist', allowlist }); send({ type: 'allowlist:set', allowlist }); },
    record: (on) => send({ type: 'record:toggle', recording: on }),
  };

  if (launch.mode === 'stage') {
    return (
      <Stage view={view} pet={pet} source={source} send={send} onWatch={onWatch} onAnswered={onAnswered} onPet={choosePet}
        onRestart={() => brain.current?.restart()} onPreview={(v) => dispatch({ kind: 'set', view: v })} settings={settings} />
    );
  }
  return <Overlay view={view} pet={pet} detailed={detailed} width={size.w} height={size.h} menuBar={launch.menuBar} send={send} onWatch={onWatch} onAnswered={onAnswered} settings={settings} />;
}
