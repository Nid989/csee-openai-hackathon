import type { Mood, PetKind } from '../../shared/protocol';
import { Felix } from './Felix';
import { MarbleCat } from './MarbleCat';
import './pets.css';

/**
 * The notch pet: Felix (sprite) or the marble cat (svg). Transparent, no text, feet on the bottom edge.
 * `holdsMarble=false` once the marble has left to become the cursor: the cat hides its marble, Felix is unchanged (the sprite has it baked in).
 */
export function Pet({
  kind,
  mood,
  height = 64,
  holdsMarble = true,
}: {
  kind: PetKind;
  mood: Mood;
  height?: number;
  holdsMarble?: boolean;
}) {
  return kind === 'felix'
    ? <Felix mood={mood} height={height} holdsMarble={holdsMarble} />
    : <MarbleCat mood={mood} height={height} holdsMarble={holdsMarble} />;
}
