# macOS Notch Pet — Starters & Electron Reference (2026-12)

All repository metadata and URLs below were verified via `gh api` / HTTP `200` checks on 2026-12-12.

## 1. Open-Source Starters & Pattern References

| Repo | License | Stars / Last Commit | What to Reuse / Copy |
| :--- | :--- | :--- | :--- |
| [TheBoredTeam/boring.notch](https://github.com/TheBoredTeam/boring.notch) | GPL-3.0 | 11,584 ★ / 2026-12-11 | Swift macOS notch reference: `NSScreen` housing math, spring expansion curves, and hover-dwell hysteresis (study UX math only; GPL). |
| [TixXin/Fuyu](https://github.com/TixXin/Fuyu) | AGPL-3.0 | 593 ★ / 2026-12-11 | Tauri 2 + React + TS macOS/Win Dynamic Island with Claude/Codex approval cards: compact pill-to-card state machine (study UX only; AGPL). |
| [TopMyster/Ripple](https://github.com/TopMyster/Ripple) | MIT | 195 ★ / 2026-11-25 | Electron cross-platform Dynamic Island: `display-metrics-changed` tracking and dynamic hit-box transitions (`src/main.js`, `src/Island.jsx`). |
| [goprocker/Islet](https://github.com/goprocker/Islet) | MIT | 16 ★ / 2026-12-10 | Electron Dynamic Island combining coding-agent status with an animated cat pet inside one expanding notch pill. |
| [OpenPetsHQ/openpets](https://github.com/OpenPetsHQ/openpets) | MIT | 1,450 ★ / 2026-12-11 | Electron 42 + React 19 + TS agent pet: copy `apps/desktop/src/mouse-forwarding.ts` cursor-probe watchdog (`screen.getCursorScreenPoint()`). |
| [rullerzhou-afk/clawd-on-desk](https://github.com/rullerzhou-afk/clawd-on-desk) | AGPL-3.0 | 6,907 ★ / 2026-12-11 | Electron agent pixel pet: `'screen-saver'` topmost watchdog, fullscreen detection, and auto-fade when overlapping focused inputs (`src/topmost-runtime.js`; AGPL, reference only). |
| [legeling/awesome-codex-pet](https://github.com/legeling/awesome-codex-pet) | MIT | 1,340 ★ / 2026-12-11 | Agent-pet sprite-sheet action taxonomy (`idle`, `working`, `attention`, `complete`) and frame-timing conventions. |
| [SnosMe/electron-overlay-window](https://github.com/SnosMe/electron-overlay-window) | MIT | 242 ★ / 2026-11-24 | Canonical Electron click-through + `setIgnoreMouseEvents(true, { forward: true })` interactive-region toggling patterns. |
| [DuskBotAI/duskbot](https://github.com/DuskBotAI/duskbot) | PolyForm-NC-1.0 | 841 ★ / 2026-12-11 | Zero-addon AppKit JXA notch probe idea (`electron/notch-probe.mjs`); reimplement clean-room from Apple's `NSScreen` docs (noncommercial license). |
| [vastsa/PI-Desktop](https://github.com/vastsa/PI-Desktop) | LGPL-3.0 | 8,547 ★ / 2026-12-10 | Electron computer-use cursor overlay (`cursor-overlay.ts`): `type: 'panel'`, `'screen-saver'`, `skipTransformProcessType: true`, `showInactive()`, and bounded 32-event IPC queue. |
| [Past-da-king/agent-desktop-app](https://github.com/Past-da-king/agent-desktop-app) | MIT | 0 ★ / 2026-12-11 | MIT Electron `agent-cursor-window.ts`: click-through cursor surface (`focusable: false`) + optional `setContentProtection(true)` to hide cursor from screen-capture sensors. |

## 2. Liquid Glass on macOS 26 from Electron

- **Native `NSGlassEffectView` modules:**
  - [Meridius-Labs/electron-liquid-glass](https://github.com/Meridius-Labs/electron-liquid-glass) (MIT, 595 ★, last commit `2025-12-08`) wraps macOS 26+ `NSGlassEffectView`: set `transparent: true` and `vibrancy: false` on `BrowserWindow`, then call `liquidGlass.addView(win.getNativeWindowHandle(), { cornerRadius, tintColor, opaque })` after `did-finish-load`. [StopBanning/locust-glass](https://github.com/StopBanning/locust-glass) (MIT, 2 ★, `2026-11-04`) wraps macOS 26 native glass with a CSS fallback.
- **Why native glass & `vibrancy` conflict with a full-screen overlay:**
  1. **Whole-window scope:** Both `NSGlassEffectView` and Electron's built-in `vibrancy` (`'hud'`, `'popover'`, `'under-window'` via `NSVisualEffectView`) attach an AppKit view filling the **entire `BrowserWindow` frame**, not individual DOM buttons. On a full-display click-through canvas (needed for the roaming marble cursor), native glass frosts the whole screen unless each glass control lives in its own separate child `BrowserWindow`.
  2. **Electron 45 ABI:** `electron-liquid-glass` prebuilds stop at late-2025 Electron ABIs; Electron 45 requires `electron-rebuild` + Xcode Command Line Tools.
  3. **CSS `backdrop-filter` desktop blindness:** Chromium's `backdrop-filter` **only** blurs/refracts pixels painted inside the *same* `BrowserWindow` compositor—it cannot sample the macOS desktop or apps behind `#00000000` transparent areas. It *does* refract/blur in-window layers (our black notch island, card gradients, and marble glow); over bare desktop, pair smoked translucent fills (`rgba(24,24,28,0.62)`) with specular rims.
- **Best pure-CSS / Chromium SVG liquid-glass recipes (zero native build):**
  - [CharlExMachina/liquid-glass-electron](https://github.com/CharlExMachina/liquid-glass-electron) (MIT, `2026-11-30`): zero-dependency ES module built for Electron/Chromium using GPU `backdrop-filter: url(#svg-displacement)` bevel refraction + chromatic/Fresnel specular rim, no WebGL loop.
  - [xenitV1/liquid-glass-skill](https://github.com/xenitV1/liquid-glass-skill) (MIT, 25 ★, `2026-10-12`): copy-paste `tokens.css` (uneven dual-angle inset rim light) + `refraction.js` SVG displacement filter.
  - [0kzh/glisse](https://github.com/0kzh/glisse) (MIT, 2,479 ★, `2026-12-01`): `npm i glisse` React iOS 26 glass buttons/controls.
  - [Colin Kube's CSS+SVG refraction guide](https://kube.io/blog/liquid-glass-css-svg/) & [shuding/liquid-glass](https://github.com/shuding/liquid-glass) (MIT, 1,250 ★, `2026-03-26`): canonical convex-squircle `feDisplacementMap` + dual `inset` rim recipe:
    ```css
    .glass-cta {
      background: linear-gradient(180deg, rgba(255,255,255,0.20), rgba(255,255,255,0.06));
      backdrop-filter: url(#squircle-refract) blur(10px) saturate(160%);
      box-shadow: inset 0 1px 0.5px rgba(255,255,255,0.65), inset 0 -1px 1px rgba(255,255,255,0.14),
                  inset 1px 0 1px rgba(255,255,255,0.22), 0 6px 18px rgba(0,0,0,0.38);
      border: 0.5px solid rgba(255,255,255,0.24);
    }
    ```

## 3. Drawing Over the Menu Bar & Notch in Electron

- **Required [BrowserWindow](https://www.electronjs.org/docs/latest/api/browser-window) configuration:**
  - Constructor: `frame: false`, `transparent: true`, `backgroundColor: '#00000000'`, `hasShadow: false`, `roundedCorners: false`, `focusable: false`, `skipTaskbar: true`, `enableLargerThanScreen: true`, and `type: 'panel'` (macOS).
  - Why `type: 'panel'` + `enableLargerThanScreen: true` both matter: in Electron's Cocoa layer (`ElectronNSPanel : ElectronNSWindow`), `type: 'panel'` adds `NSWindowStyleMaskNonactivatingPanel` (clicking Stop/Deny/Approve will **not** deactivate Chrome or Excel) plus `CanJoinAllSpaces | FullScreenAuxiliary`. Meanwhile, AppKit's `constrainFrameRect:toScreen:` clamps windows below the menu bar (`workArea.y`) unless **both** `enableLargerThanScreen: true` and `frame: false` are set.
  - Post-create order:
    1. `win.setAlwaysOnTop(true, 'screen-saver')` — `NSScreenSaverWindowLevel` (1000), strictly above `NSMainMenuWindowLevel` (24) and `NSStatusWindowLevel` (25) so menu bar items never draw over the black notch island.
    2. `win.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true, skipTransformProcessType: true })` — pair with `app.dock.hide()` so Electron never calls `TransformProcessType` (avoids Dock flash and focus drop).
    3. `win.setBounds(display.bounds)` and `win.showInactive()`.
- **Measuring notch size ([NSScreen safeAreaInsets](https://developer.apple.com/documentation/appkit/nsscreen/3882821-safeareainsets)):**
  - `display.workArea.y - display.bounds.y` gives menu bar height (~37–38 pt on notched MacBooks vs 24–25 pt on external/unnotched screens) — useful height fallback, **no width**.
  - Electron 45 still omits `safeAreaInsets` and `auxiliaryTopLeftArea`/`auxiliaryTopRightArea`. Query AppKit once at boot and on `display-metrics-changed` via `/usr/bin/osascript -l JavaScript` (`ObjC.import('AppKit')`), matching `NSScreenNumber` to `display.id`:
    - `height = screen.safeAreaInsets.top` (`0` when unnotched); `left = auxiliaryTopLeftArea.origin.x + auxiliaryTopLeftArea.size.width`; `right = auxiliaryTopRightArea.origin.x`; `width = right - left` (~180–205 pt). Fallback to centered `188 × menuBarHeight` on unnotched Macs / `--mode=stage`.
- **Known pitfalls:**
  - **Dead `forward: true` after Space switch or sleep:** macOS WindowServer periodically stops delivering forwarded `mousemove` events to `setIgnoreMouseEvents(true, { forward: true })` windows, leaving buttons permanently unclickable. Fix: poll `screen.getCursorScreenPoint()` every ~50 ms in main against cached interactive rects (island + CTA buttons) to toggle `setIgnoreMouseEvents(false)` vs `(true, { forward: true })`.
  - **Transparent shadow ghosting:** `hasShadow: true` caches alpha silhouettes on macOS when the island collapses or the marble moves; keep `hasShadow: false` and render CSS `box-shadow` / `filter: drop-shadow(...)`.
  - **Focus theft:** Never call `win.show()` or `win.focus()` on an active overlay; use `focusable: false` + `win.showInactive()`.
  - **Sensor self-capture:** If the watcher captures full screens, toggle `win.setContentProtection(true)` during sensing (keep `false` when recording the hackathon demo video).
  - **Multi-monitor / scaling:** Recompute `display.bounds` and re-run the JXA notch probe on `screen.on('display-metrics-changed')` and `display-added`/`display-removed`.

## 4. Hackathon Recommendation (20-Hour Build)

1. **Keep the single full-display `type: 'panel'` + `'screen-saver'` + `enableLargerThanScreen: true` overlay** (already scaffolded in `app/src/main/main.ts`), adding `focusable: false`, `showInactive()`, and `skipTransformProcessType: true` so CTA clicks never steal focus from Chrome/Excel.
2. **Adopt a 20-line `osascript -l JavaScript` `NSScreen` probe** at startup (`safeAreaInsets.top` + `auxiliaryTopLeftArea`/`RightArea`, falling back to `188 × (workArea.y - bounds.y)`) so the black island aligns pixel-flush with any MacBook notch without native C++/Swift addons.
3. **Replace pure renderer hover-forwarding with a 50 ms main-process `screen.getCursorScreenPoint()` hit-box loop** (pattern from `OpenPetsHQ/openpets`) against the current notch-panel/CTA bounding box so Space switches never strand the overlay in click-through mode, while keeping the roaming marble cursor permanently click-through.
4. **Render the glass CTA buttons (`Stop ×`, `Deny ×`, `Approve ✓`) inside/attached to the black notch card using pure CSS + inline SVG `feDisplacementMap` refraction and dual `inset` specular rims** (`CharlExMachina/liquid-glass-electron` / `kube.io` recipe)—zero Electron 45 ABI risk and true Chromium GPU refraction over the card/glow.
5. **Skip `electron-liquid-glass` / `NSGlassEffectView`, native `.node` addons (`koffi`/`node-addon-api`), multi-window button splitting, and WebGL/WebGPU glass engines (`@liquid-dom`, `@glass-sdk`)**—all burn hours on ABI/compositor edge cases with zero visual upside in a 20-hour demo.
