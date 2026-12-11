import type { PetKind } from '../../shared/protocol';
import './pets.css';

/** Glossy sphere. 'marble-cat': the design's pink marble. 'felix': milky periwinkle with a soft red-orange streak. */
export function Marble({ size, theme, spinning = true }: { size: number; theme: PetKind; spinning?: boolean }) {
  return (
    <span
      className={`pets-marble pets-marble--${theme === 'felix' ? 'felix' : 'cat'}`}
      data-spinning={spinning ? '' : undefined}
      style={{ width: size, height: size, fontSize: size }}
      aria-hidden="true"
    >
      <span className="pets-sw" />
    </span>
  );
}
