import { useId } from 'react';
import type { Mood } from '../../shared/protocol';
import { Marble } from './Marble';
import './pets.css';

// Drawn in the design's own pixels: 176x80 stage (150x78 cat svg + marble that rolls beside it).
const STAGE_W = 176;
const STAGE_H = 80;

const EYE = '#5a3d55';
const LINE = '#6b4a62';

function OpenEyes() {
  return (
    <>
      <ellipse cx="89" cy="39" rx="2.6" ry="3.2" fill={EYE} />
      <ellipse cx="105" cy="39" rx="2.6" ry="3.2" fill={EYE} />
      <circle cx="90" cy="38" r=".9" fill="#fff" />
      <circle cx="106" cy="38" r=".9" fill="#fff" />
    </>
  );
}

function ClosedEyes() {
  return <path d="M86 40 Q89 37 92 40 M102 40 Q105 37 108 40" fill="none" stroke={LINE} strokeWidth="2.2" strokeLinecap="round" />;
}

/** The cat from the design. `id` keeps the gradient ids unique per instance. */
function CatSvg({ id, mood }: { id: string; mood: Mood }) {
  const fur = `url(#${id}-fur)`;
  const mauve = `url(#${id}-mauve)`;
  const coral = `url(#${id}-coral)`;
  const working = mood === 'working';
  const open = mood === 'attentive' || mood === 'asking' || working;
  // idle (sleepy cat) rests its front paw a little lower than the others
  const paw = mood === 'idle' ? { cx: 116, cy: 66, rx: 9 } : { cx: 112, cy: 64, rx: 8 };
  return (
    <svg className="pets-cat__svg" width="150" height="78" viewBox="0 0 150 78" aria-hidden="true" focusable="false">
      <defs>
        <radialGradient id={`${id}-fur`} cx="40%" cy="32%" r="72%">
          <stop offset="0" stopColor="#fef3f0" /><stop offset=".6" stopColor="#f5d8db" /><stop offset="1" stopColor="#e3b4c2" />
        </radialGradient>
        <radialGradient id={`${id}-mauve`}>
          <stop offset="0" stopColor="#a0729e" stopOpacity=".85" /><stop offset="1" stopColor="#a0729e" stopOpacity="0" />
        </radialGradient>
        <radialGradient id={`${id}-coral`}>
          <stop offset="0" stopColor="#ff7d58" stopOpacity=".85" /><stop offset="1" stopColor="#ff7d58" stopOpacity="0" />
        </radialGradient>
        <radialGradient id={`${id}-shade`}>
          <stop offset="0" stopColor="#281932" stopOpacity=".4" /><stop offset="1" stopColor="#281932" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="62" cy="73" rx="56" ry="7" fill={`url(#${id}-shade)`} />
      <path d="M22 64 Q4 62 7 46 Q10 34 21 37" fill="none" stroke="#ecc4cc" strokeWidth="9" strokeLinecap="round" />
      <path d="M9 48 Q10 38 21 37" fill="none" stroke="#a0729e" strokeOpacity=".55" strokeWidth="9" strokeLinecap="round" />
      <path d="M18 68 Q14 40 48 36 Q78 32 96 46 Q106 56 102 68 Z" fill={fur} />
      <ellipse cx="48" cy="45" rx="22" ry="9" fill={mauve} />
      <ellipse cx="70" cy="52" rx="10" ry="6" fill={coral} opacity=".55" />
      <path d="M78 30 Q76 12 82 7 Q91 13 95 22 Z M101 22 Q108 11 117 9 Q119 20 115 32 Z" fill={fur} />
      <path d="M82 25 Q82 15 84 12 Q89 16 91 22 Z M105 21 Q110 14 114 13 Q115 20 113 27 Z" fill="#f59a82" opacity=".65" />
      <circle cx="97" cy="40" r="22" fill={fur} />
      <ellipse cx="91" cy="24" rx="13" ry="7" fill={mauve} />
      <circle cx="84" cy="48" r="7" fill={coral} opacity=".7" />
      <circle cx="111" cy="48" r="7" fill={coral} opacity=".7" />
      <path d="M95 45 l2.2 2.2 l2.2 -2.2 z" fill="#e9776a" />
      <path d="M97.2 47.2 q-2 3 -4.5 2 M97.2 47.2 q2 3 4.5 2" fill="none" stroke={LINE} strokeWidth="1.4" strokeLinecap="round" />
      <ellipse cx="62" cy="68" rx="9" ry="4.5" fill="#fdeeed" />
      {open ? <OpenEyes /> : <ClosedEyes />}
      {working && (
        <g className="pets-wand">
          <path d="M112 64 L142 26" stroke="#d8c4ea" strokeWidth="4" strokeLinecap="round" />
          <circle cx="143" cy="24" r="6" fill={coral} />
          <circle cx="143" cy="24" r="2.5" fill="#fff4ee" />
        </g>
      )}
      <ellipse cx={paw.cx} cy={paw.cy} rx={paw.rx} ry="4.5" fill="#fdeeed" />
    </svg>
  );
}

/** The marble cat from the design. Box is 2.2:1 (176x80 design px scaled to `height`); the marble sits to the right of the cat. */
export function MarbleCat({ mood, height = 64, holdsMarble = true }: { mood: Mood; height?: number; holdsMarble?: boolean }) {
  const id = useId().replace(/:/g, '');
  const scale = height / STAGE_H;
  const showMarble = holdsMarble && (mood === 'idle' || mood === 'attentive' || mood === 'sulk');
  return (
    <div
      className={`pets-cat pets-cat--${mood}`}
      role="img"
      aria-label="Marble the cat"
      style={{ width: STAGE_W * scale, height }}
    >
      <div className="pets-cat__stage" style={{ transform: `scale(${scale})` }}>
        <CatSvg id={id} mood={mood} />
        {showMarble && (
          <div className={`pets-roll${mood === 'idle' ? ' pets-roll--rolling' : ''}`} aria-hidden="true">
            <div className="pets-roll__shadow" />
            <div style={{ position: 'absolute', left: 0, top: 0 }}>
              <Marble size={28} theme="marble-cat" spinning={mood === 'idle'} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
