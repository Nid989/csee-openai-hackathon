---
id: T0020
title: Notch as the app: peeking cat to start learning, hover settings panel
owner: "@diersmann"
status: doing
priority: high
paths: [app/src/shared/settings.ts, app/src/renderer/components/NotchPanel.tsx, app/src/renderer/components/Peek.tsx, app/src/renderer/notch.css, app/tests/settings.test.mjs]  # + call points marked `T0020` in app/src/main/main.ts, app/src/preload/preload.ts, app/src/renderer/lib/host.ts, app/src/renderer/App.tsx, app/src/renderer/components/Overlay.tsx, app/src/renderer/lib/previews.ts (T0009, @NoFunCode)
---

## Goal
When the cat is hidden, a small part of it peeks out of the notch; pulling it out (or clicking it) starts Learning Mode. While learning is auto-paused (private app in front) it peeks sleepy and cannot be pulled. Hovering the notch expands the island into a settings panel with everything the tray menu has. Tray and panel are both generated from one settings registry (`app/src/shared/settings.ts`), so a new setting shows up in both.

## Context
Plan: tray menu was the only settings UI (`main.ts` buildTray); the hidden cat (T0014/T0016) left no visible way back except tray or Cmd+Shift+.

## Needs from others
- [ ] T0009 @NoFunCode: OK for the T0020 call points in app/ (main.ts tray from registry, preload/host `settingChanged`/`quit`, Overlay renders Peek + NotchPanel and adds their hit rects, previews)

## For others

## Log
- created, plan approved by @diersmann
