---
id: T0020
title: Notch as the app: peeking cat to start learning, hover settings panel
owner: "@diersmann"
status: done
priority: high
paths: [app/src/shared/settings.ts, app/src/renderer/components/NotchPanel.tsx, app/src/renderer/components/Peek.tsx, app/src/renderer/notch.css, app/tests/settings.test.mjs]  # + call points marked `T0020` in app/src/main/main.ts, app/src/preload/preload.ts, app/src/renderer/lib/host.ts, app/src/renderer/App.tsx, app/src/renderer/components/Overlay.tsx, app/src/renderer/lib/previews.ts (T0009, @NoFunCode)
---

## Goal
When the cat is hidden, a small part of it peeks out of the notch; pulling it out (or clicking it) starts Learning Mode. While learning is auto-paused (private app in front) it peeks sleepy and cannot be pulled. Hovering the notch expands the island into a settings panel with everything the tray menu has. Tray and panel are both generated from one settings registry (`app/src/shared/settings.ts`), so a new setting shows up in both.

## Context
Plan: tray menu was the only settings UI (`main.ts` buildTray); the hidden cat (T0014/T0016) left no visible way back except tray or Cmd+Shift+.

## Needs from others
- [ ] T0009 @NoFunCode: OK for the T0020 call points in app/ (also: step list hides while a card is up; wide-island ear buttons 18 px in, max 26 px) (main.ts tray from registry, preload/host `settingChanged`/`quit`, Overlay renders Peek + NotchPanel and adds their hit rects, previews)

## For others
- **Adding a setting:** add one entry to `SETTINGS` in `app/src/shared/settings.ts` (kind `toggle` | `choice` | `action`), then handle its id in `main.ts` `buildTray` (tray clicks) and in `App.tsx` `settings` (panel clicks). Tray menu and notch panel both render from the list; `app/tests/settings.test.mjs` checks the tray order.
- **Notch panel:** hover the island ~90 ms (closes 300 ms after leaving) (main's cursor poll, rect index 0) → it grows into `NotchPanel` (`NOTCH_PANEL_H` = 206 px below the menu bar). Cards always win; it stays shut while the pet acts. Preview: stage "Settings" button, `?preview=settings`, `npm run shoot` → `*-settings.png`.
- **Peek:** `Peek.tsx` shows when the cat is hidden (`phase: 'off'` or `learning.paused`). Off: click → `onWatch(true)` in its usual seat; dragged ≥4 px → `onGrab` hands the drag to the real pet (Overlay `summoned`): it appears with the grabbed ear under the pointer, straightens up (`pet-unpeek`), and is from then on an ordinary pet drag (docks near a seat, else stays where dropped). Learning starts on release. The peek slice per pet is `PEEK` in `Peek.tsx` and stays inside the menu bar. Paused: asleep (sulk mood, greyed, zz), not pullable.
- **Dock seats:** left and right of the notch; a pet dropped within 70 px of either docks there (`pet-side` in localStorage). The peek and the hide slide follow that side. The pet never sits on the island: dropped on it, it docks on the side its centre is on; a free pet the growing island (card, settings) would cover is shown docked on its side until the island shrinks again.
- **Rect indices in Overlay:** 0 island (always, also when off), 1 pet or peek (placeholder `NO_RECT` when neither), 2 step list.
- **IPC added:** `settings:detailed` (renderer → main, keeps tray checkbox in sync), `settings:quit`. Tray "Quit Pet" is now `app.quit()` instead of `role: 'quit'`.

## Log
- created, plan approved by @diersmann
- settings registry + tray built from it, NotchPanel on notch hover, Peek (pull/click to learn, asleep when paused); typecheck, 16 app tests and build green; stage screenshots checked for all 3 pets. Not yet tried live in overlay mode on a notch Mac.
- peek fits inside the menu bar (per-pet slice: Felix ear + eye, Pip half face, Clippy eyes), panel opens after 90 ms, pulled-out pet lands at the drop point
- pet docks on the nearer side of the notch (was: always left); peek comes out on the docked side, mirrored on the left
- pet can no longer sit on the notch/panel: dropped on it it docks left or right; a nearby free pet steps aside while the island is open
- peek shows only a hint (Felix one ear, Pip top of its dome, Clippy top of its loop), rises on hover; hit area 8 px wider than the slice
- pulling the peek: whole pet follows the pointer in any direction (was: clipped slice, left side only leftwards), overlay catches the whole screen while it is held so the drag does not die outside the tiny peek
- ear leans out of the island's side edge (pet hidden behind the island, tilted), panel no longer opens while the pet or peek is held, step list hides while a card is up (one dark panel at a time), ear buttons aligned at 18 px with card content and 6 px clear of the menu-bar edges
- island grows with the spring but shrinks without overshoot (it went narrower than the notch for a moment and showed the hidden cat); centred by transform, min size = idle notch (T0020 call point in styles.css `.island-wrap`). Pulling the peek no longer swaps a copy for the pet: the real pet takes over the drag. Typecheck, 16 tests, build, shots green; drag hand-off not yet tried live.
