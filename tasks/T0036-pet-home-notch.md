---
id: T0036
title: The pet lives in the notch (grey when off), jumps out only to work, walks back when done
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
- **Out** = `working | paused` or `forecast.status === 'acting'`. Paused stays out (stands still) so it does not hop in and out; done or cancel brings it home.
- **Ear pet:** `is-off` (grey, also hovered), `is-dozing` (muted, grey), else `moodOf(view)`; glasses + book while watching. The "app in front" flash only showed on the seated pet, which no longer sits beside the notch while watching, so it is not shown now.
- **Hover + pet picker** work the same off and watching/muted (not while a card is up or it works). Hovered, the ears already sit at the picker's inset (22 px), so opening the picker does not squeeze the pet and buttons inward.
- **Assist me** is a dark glass pill like Stop (was white).

## Log
- 2026-12-12: pet home in the notch, grey off/muted, hop out to work, walk back; hover/picker while watching; picker no longer squeezes the island; Assist me dark. typecheck green, 32 app tests, shots checked (off, hover, settings, watching, not-now, preflight, working, done). Not tried live on the notch Mac.
