import type { PetKind } from '../../shared/protocol';
import { SHEETS } from './Sprite';

// While Assist me watches, the pet studies what you do: reading glasses and an open book.
// Drawn over the sprite cell in the cell's own pixels, so it lines up at every size.
// Eye centres and the book's seat are measured on each pet's rest frame (row 0).
const FACE: Record<PetKind, { eyes: [number, number]; y: number; r: number; book: { x: number; y: number; w: number } }> = {
  felix: { eyes: [62, 103], y: 71, r: 17, book: { x: 82, y: 198, w: 84 } },
  pip: { eyes: [57, 143], y: 92, r: 30, book: { x: 100, y: 190, w: 100 } },
  clippy: { eyes: [37, 66], y: 102, r: 15, book: { x: 51, y: 200, w: 62 } },
};

/** Glasses on the nose and a book in front of the paws. A side bonus: it must never draw the eye. */
export function StudyProps({ kind }: { kind: PetKind }) {
  const { cellW, cellH } = SHEETS[kind];
  const { eyes: [l, r], y, r: lens, book } = FACE[kind];
  const stroke = Math.max(2.5, lens * 0.2);
  const s = book.w / 40; // the book is drawn 40 x 22, spine at x = 20, standing on y = 22
  return (
    <svg className="study" viewBox={`0 0 ${cellW} ${cellH}`} aria-hidden="true">
      <g className="study-glasses" fill="rgba(190, 220, 255, 0.2)" stroke="#20222b" strokeWidth={stroke} strokeLinecap="round">
        <circle cx={l} cy={y} r={lens} />
        <circle cx={r} cy={y} r={lens} />
        <path d={`M${l + lens} ${y - lens * 0.2} Q${(l + r) / 2} ${y - lens * 0.75} ${r - lens} ${y - lens * 0.2}`} fill="none" />
        <path className="study-glint" d={`M${l - lens * 0.45} ${y - lens * 0.1} l${lens * 0.45} ${-lens * 0.5} M${r - lens * 0.45} ${y - lens * 0.1} l${lens * 0.45} ${-lens * 0.5}`}
          fill="none" stroke="#fff" strokeWidth={stroke * 0.7} />
      </g>
      <g transform={`translate(${book.x - book.w / 2} ${book.y - 22 * s}) scale(${s})`}>
        <g className="study-book">
          <path d="M1 7 L20 4 L39 7 V21 L20 18 L1 21 Z" fill="#2c3a6b" stroke="#fff" strokeWidth="1.2" strokeLinejoin="round" />
          <path d="M3 6.2 L20 3.2 V17 L3 19.6 Z" fill="#fff8e7" />
          <path d="M37 6.2 L20 3.2 V17 L37 19.6 Z" fill="#fff3d6" />
          <path d="M6 9.4 L17 7.6 M6 12.4 L17 10.6 M6 15.4 L14 14 M23 7.6 L34 9.4 M23 10.6 L34 12.4 M23 13.6 L31 15" stroke="#b9a27a" strokeWidth="1" strokeLinecap="round" fill="none" />
          <path className="study-page" d="M37 6.2 L20 3.2 V17 L37 19.6 Z" fill="#fffdf5" stroke="#e3d5b3" strokeWidth="0.5" />
        </g>
      </g>
    </svg>
  );
}
