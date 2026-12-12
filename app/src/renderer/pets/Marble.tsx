import type { PetKind } from '../../shared/protocol';
import './pets.css';

/** Glossy sphere: milky periwinkle with a soft red-orange streak (Felix's marble, Pip's colours). */
export function Marble({ size, spinning = true }: { size: number; theme?: PetKind; spinning?: boolean }) {
  return (
    <span
      className="pets-marble pets-marble--felix"
      data-spinning={spinning ? '' : undefined}
      style={{ width: size, height: size, fontSize: size }}
      aria-hidden="true"
    >
      <span className="pets-sw" />
    </span>
  );
}
