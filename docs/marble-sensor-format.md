# Marble's sensor data format, and how it maps to ours

Source: two sample chunks Marble gave us (`chunk_0_20261211_*.json`, 1,473 and 77 lines). **The files hold real work data of a Marble employee: they stay out of git and out of Langfuse.** This note describes only the format.

## Format
- **JSON Lines.** Line 1 is metadata: `schemaVersion: 1`, `recordingStartedAtMs`, `heartbeatIntervalMs: 30000`, `monitors[]` (one `videoRecordingId` and bounds per display), `finalization.outcome`.
- **Every event has the same envelope:** `timestampMs`, `offsetMs` (from recording start), `sequenceNumber`, `correlationId` (`<recordingGroupId>:<seq>`), `sessionId`, `recordingId`, `screenshotKey` (`evt<seq>_mon=<n>`: links the event to a frame of the screen video), `displayId`, `monitorIndex`, `suppressed`.
- **Most events carry `activeWindow`:** `app`, `bundleId`, `title`, `windowId`, `processId`, `bounds`, and for browsers `location {kind: browser-document-url, value: <URL>, source: macos-ax-document, confidence}`.
- **Names are pseudonymised in place:** `[PERSON_da2d3001]` in titles and URLs. `piiDetected: true` marks events with PII.

| `type` | `action` / fields | Share (1st chunk) |
|---|---|---|
| `mouse` | `down`, `up`, `double`, `wheel`; `position {absolute, normalized, windowRelative, windowNormalized}` | 61 % (wheel alone 33 %) |
| `keyboard` | `keydown`, `keyup`; `keyName` (`Backspace`, `Enter`, `KeyC`/`KeyV` with `modifiers.meta`), `isPrintable` | 16 % |
| `text` | Typed text aggregated per field: `text`, `originalLength`, `keystrokeCount`, `trigger: enter \| timeout`, `piiDetected` | 4 % |
| `clipboard` | `copy`, `paste`; `hasText`, `hasHtml`, `hasImage`, `text`, `contentRedacted`, `contentRedactionReason` | 1 % |
| `screenshot` | `trigger: interval` (on top of the video) | 3 % |
| `recording-control` | `start`, `stop`, `exclusion-start/-end` with `exclusionCategory` (`keyword`, `automatic`, `website`) and `exclusionSubject` (`passwords`, `entertainment`, `meetings`, `other`) | 4 % |
| `heartbeat`, `capture-degraded`, `power` | Collector health: idle time, hook alive, lock screen | 11 % |

**Key logs are not raw keystrokes.** Printable keys are folded into `text` events; single key events are kept only for Backspace, Enter and shortcuts. That is close to our `text_commit` + `key_command`.

**They use a deny list, not an allowlist.** Exclusions switch recording off by keyword, website or automatically (password managers), and they tag entertainment and meetings: this is how they cut out interruptions.

## Mapping to our `Observation` (`sensor/schema.py`)

| Marble | Ours | Note |
|---|---|---|
| envelope `sessionId`, `timestampMs`, `sequenceNumber` | `session_id`, `ts`, `id` | 1:1 |
| `activeWindow.bundleId` / `app` | `app.bundle_id` / `app.name` | `app_class` from a bundle-id table |
| `activeWindow.windowId` | `context_id` | |
| `activeWindow.location.value` | `url` | browsers only |
| `screenshotKey` | `frame_id` | |
| change of `activeWindow` | `focus` | derived |
| `mouse down` + `up` (+ `double`) | `click` | **no `target`**: no element role or label |
| `text` | `text_commit` | `value_shape` from the text, text itself dropped |
| `keyboard` Meta+C / Meta+V / Enter | `copy` / `paste` / `key_command` | |
| `clipboard copy` / `paste` | `copy` / `paste` | `clip_hash` from `text` |
| `exclusion-start` / `-end` | `recording:paused` / `:resumed` | |
| `mouse wheel`, `heartbeat`, `power`, `capture-degraded` | dropped | noise for the miner |

**The one real gap:** our miner's token is `app|kind|role:label`. Marble clicks have no element, only window title, URL and position. A replay can mine at page level (`app|kind|url-path`), or get the element later from the frame behind `screenshotKey`.
