---
id: T0036
title: Off the pet sleeps grey in the notch; on, the full-size pet sits on the black ear and moves beside the island when a card opens or it works
owner: "@diersmann"
status: done
priority: high
paths: [app/src/renderer/notch.css]  # + the ear pet / pet seat parts of app/src/renderer/components/Overlay.tsx marked `T0036`, `.ear-assist` in styles.css
---

## Goal
One home for the pet: the notch's left ear. Off (and muted) it is grey there; watching or waiting (offer card aside) it is in colour there; it jumps out and runs around only while it does work handed to it (a run, a forecast step it does itself), and walks back into the notch when that ends.

## Needs from others
- none

## For others
- **Off:** the small pet sleeps grey in the island's left ear (grey hovered too); hovered, a click opens the pet picker.
- **Assist me on, island shut (watching, muted):** the full-size pet (same size as when it works, draggable) sits over the island's left ear, on the black, hanging below the bar: `tuck = min(petW, EAR - 4)`, so it never reaches the hardware notch. Docked on the right it stays beside the island (the Stop button is there).
- **A card opens (offer, preflight, question, maybe list, done) or it works:** it sits beside the island's edge (`tuck = 0`) and slides out as the island grows. It stays there while it works (animations only); dragged away, it walks back to its seat. The offer card shows the marble instead of a second pet.
- Hovered, the ears sit at the picker's inset (22 px), so opening the picker does not squeeze the pet and buttons inward. Hovered corners 12 px.
- **Assist me** is a dark glass pill like Stop (was white).

## Log
- 2026-12-12: pet home in the notch, grey off/muted, hop out to work, walk back; hover/picker while watching; picker no longer squeezes the island; Assist me dark. typecheck green, 32 app tests, shots checked (off, hover, settings, watching, not-now, preflight, working, done). Not tried live on the notch Mac.
- 2026-12-12: changed after feedback: active = always outside beside the island (not in the ear); offer card shows the marble; picker by clicking the pet while watching.
- 2026-12-12: final placement after feedback: full-size pet on the black ear while the island is shut, beside it when a card opens or it works.
- 2026-12-13 (@Duysburg): one seat only (left ear). No roaming while it works; dragged away, it walks back to the seat. `useWalkBack` in Overlay.tsx.
