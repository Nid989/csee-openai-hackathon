# Fast, low-latency UI observation on macOS (Excel + Chrome, any app): capture methods compared

Scope note: researched 2026-12-11. Most hard numbers on the web are old (2019 to 2025) or self-reported. Few primary sources publish per-frame latency for macOS capture APIs, so a lot of the table below is "measure it locally". Rows marked "(doc, not re-fetched)" cite canonical documentation pages I know exist but did not re-open in this session. Everything marked **Estimate** is my own judgment, not a measured or sourced figure.

## Pixel capture: ScreenCaptureKit vs screencapture CLI vs CGWindowListCreateImage vs Electron desktopCapturer vs Python mss

### Takeaway
On macOS 15+ the only supported native pixel path is ScreenCaptureKit (SCStream for continuous frames, SCScreenshotManager for one-off frames, macOS 14+). CGWindowListCreateImage / CGDisplayCreateImage are obsoleted in the macOS 15 SDK and are reported to return gray images on newer betas. Every pixel path needs Screen Recording TCC permission, which since Sequoia comes with periodic "continue to allow" re-prompts. For a 20-hour hackathon: Python `mss` or `screencapture -x -l <windowid>` is the fastest to get working. A long-lived SCStream (via a small Swift helper, or PyObjC) is the fastest at runtime.

### Cited Findings
- Building against the macOS 15 SDK fails with "'CGWindowListCreateImage' is unavailable: obsoleted in macOS 15.0" — [WebKit Bugzilla 277564](https://bugs.webkit.org/show_bug.cgi?id=277564); [webkit-unassigned list](https://lists.webkit.org/pipermail/webkit-unassigned/2024-August/1177206.html)
- CGDisplayCreateImage was also obsoleted in the macOS 15 SDK and broke builds (wxWidgets, MacPorts) — [MacPorts #70756](https://trac.macports.org/ticket/70756); [wx-dev](https://groups.google.com/g/wx-dev/c/iReuuqxtGyk)
- SCScreenshotManager captures single frames using an SCContentFilter and is available from macOS 14.0 — [Apple docs: SCScreenshotManager](https://developer.apple.com/documentation/screencapturekit/scscreenshotmanager.md)
- Developer forum thread titled "ScreenCaptureKit is NOT a full replacement for CGWindowListCreateImage". Per search summary: on "macOS 27 beta 4 and beyond" CGWindowListCreateImage compiles but returns a gray image. Single thread, page returned HTTP 429 when I tried to fetch it, so unverified — [Apple Dev Forums 849969](https://developer.apple.com/forums/thread/849969)
- Migration complaint: async SCScreenshotManager "lags heavily" when called on mouse movement (one-shot capture per event is slow compared with a running stream) — [Apple Dev Forums 740493](https://developer.apple.com/forums/thread/740493) (via search snippet)
- Calling SCScreenshotManager.captureImage() still triggers the Sequoia "Continue to Allow" Screen Recording warning — [Apple Dev Forums 765103](https://developer.apple.com/forums/thread/765103) (via search snippet)
- WWDC22: ScreenCaptureKit uses GPU-memory-backed capture buffers (fewer memory copies) plus hardware-accelerated scaling and pixel/color conversion for "reduced CPU usage". Frame rate is set per stream in SCStreamConfiguration (`minimumFrameInterval`, e.g. CMTime(1,60) for 60 fps) — [WWDC22 10155 "Take ScreenCaptureKit to the next level"](https://developer.apple.com/videos/play/wwdc2022/10155/); [WWDC22 10156 "Meet ScreenCaptureKit"](https://developer.apple.com/videos/play/wwdc2022/10156)
- Throttling gotcha: a developer capturing a 32x32 `sourceRect` with `minimumFrameInterval=1/30`, `queueDepth=1` and calling `updateConfiguration` at 30 Hz saw about 7 fps (100 to 800 ms gaps). Intel Mac mini, macOS 15.7.3, display filter. No replies — [Apple Dev Forums 811300](https://developer.apple.com/forums/thread/811300)
- `screencapture -l <windowid>` captures a single window. `-x` mutes the shutter sound, `-o` drops the window shadow. `-R` does not combine with `-l`. Getting the CGWindowID is awkward (GetWindowID utility) — [screencapture(1) man page](https://leancrew.com/all-this/man/man1/screencapture.html); [popey blog](https://blog.popey.com/2024/07/application-screenshots-on-macos/); [Pillow #9070](https://github.com/python-pillow/Pillow/issues/9070); [GetWindowID](https://github.com/smokris/GetWindowID). I found no published per-call ms figure.
- Python `mss`: self-reported "30-60 FPS depending on resolution and system" (hardware unspecified) — [screenshotone blog](https://screenshotone.com/blog/mss-python-screen-capture/). The `macss` package README claims mss is about 50 FPS (20 ms/grab over 1000 iterations) on macOS. Author-reported and unverified — [PyPI macss](https://pypi.org/project/macss/). A native Quartz capture gist reports 30 fps on an Air M2 — [gist](https://gist.github.com/S1M0N38/26224b8b750200ce31d1b388da929928)
- mss on Retina historically reported scaled (point) size while grabbing full-resolution pixels (2017 issue, likely outdated). mss ships an FPS benchmark example you can reuse — [lightrun mirror of mss issue](https://lightrun.com/answers/bobotig-python-mss-screen-not-being-captured-correctly); [mss examples](https://python-mss.readthedocs.io/stable/examples.html)
- Screen Recording re-authorization: Sequoia betas prompted weekly. Release moved to monthly, and prompts no longer come back after restart or logout. No developer opt-out was documented. 15.1 reduced popups for regularly used apps — [9to5Mac](https://9to5mac.com/2024/08/14/macos-sequoia-screen-recording-prompt-monthly/); [MacRumors](https://www.macrumors.com/2024/08/15/macos-sequoia-screen-recording-app-permissions/); [TidBITS](https://tidbits.com/2024/08/19/apple-reduces-excessive-sequoia-permission-requests-shifts-to-monthly); [MacRumors 15.1](https://macrumors.com/2024/10/07/apple-screen-recording-popup-update)
- Python access to ScreenCaptureKit exists via PyObjC's `pyobjc-framework-ScreenCaptureKit` wrapper — [PyPI pyobjc-framework-ScreenCaptureKit](https://pypi.org/project/pyobjc-framework-ScreenCaptureKit/) (doc, not re-fetched)

### Inferences
- **Estimate:** the cheapest way to get low latency is to keep one SCStream running on the target window (`SCContentFilter(desktopIndependentWindow:)`) at low fps, for example 2 to 5 fps, and keep the latest frame in memory. Per-event SCScreenshotManager calls carry async setup cost (the "lags heavily" report). A `screencapture` subprocess per frame adds process spawn plus a PNG encode and file write. **Estimate:** 100 to 300 ms per call on Apple Silicon. Not sourced, measure it.
- mss at about 20 ms/grab is good enough for 1 to 10 fps full-screen sampling and is the fastest thing to code. It is full-display or region only, not true occluded-window capture.
- Count only frames whose SCStreamFrameInfo status is `.complete`. SCK emits idle frames when nothing changes, which is free change detection. (Hypothesis from the 811300 analysis. Check against the SCFrameStatus docs.)
- Electron `desktopCapturer` is built on Chromium's capturer. It still needs Screen Recording permission and adds an Electron app to the stack. Not worth it unless the team is already in Electron. (No benchmarks found.)
- Hackathon risk: the Screen Recording prompt goes to whatever binary runs the capture (Terminal, iTerm, VS Code, python). Grant it to the terminal before the demo, and expect a re-prompt if the binary changes.

### Gaps
- No primary-source per-frame latency or CPU numbers for SCStream, SCScreenshotManager, `screencapture`, or mss on Apple Silicon. Run the mss benchmark and a 50-iteration `time screencapture -x -l` loop locally.
- Behavior on macOS 26 "Tahoe" (current shipping) of the periodic prompt and of the CGWindowList shim was not confirmed by a primary source.
- Electron desktopCapturer latency: no data found.

## Chrome-specific: CDP screenshots vs screencast, injected DOM event capture, rrweb, accessibility tree speed

### Takeaway
For Chrome, skip pixels. Inject a recorder with `add_init_script` and send events back through `expose_binding` (CDP `Runtime.addBinding`). That gives sub-frame, semantic events (selector, value, event type) at near-zero cost. Use `Page.startScreencast` (push, JPEG, needs ack) only if you need video. Use `Page.captureScreenshot` for occasional stills. Pull the accessibility tree (`ariaSnapshot` / `getFullAXTree`) on demand, scoped to a root, not continuously. rrweb is fine on normal pages but is costly on big grids and tables.

### Cited Findings
- CDP `Runtime.addBinding` puts a global function in the page, and each call emits `Runtime.bindingCalled` to the client. That is the low-level pipe behind Playwright `exposeBinding` — [CDP knowledge base](https://publish.obsidian.md/manuel/Research/Institute/Wiki/Chrome+DevTools+Protocol+(CDP)+-+Knowledge+Base); [CDP Runtime domain](https://chromedevtools.github.io/devtools-protocol/tot/Runtime/) (doc, not re-fetched)
- Chrome's own recorder design: event listeners injected in the page plus `Runtime.addBinding` to send clicks back, serialized as event type, selector and input value — [Google design doc](https://docs.google.com/document/d/1zGG7-NZMb-aOfFfHf1u4VsP4C-lZettopCvYDC6pkBw/export?format=pdf)
- A recorder injected via `add_init_script` survives navigations — [ferridriver recorder.js](https://docs.rs/crate/ferridriver/0.4.0/source/src/codegen/recorder.js)
- Playwright adds a hop through its Node.js driver, which adds meaningful latency when many CDP calls are made. That is an argument for raw CDP when you make many calls — [browser-use blog](https://browser-use.com/posts/playwright-to-cdp)
- `Page.captureScreenshot` is more expensive than screencast frames (Chromium dev, old thread). The time is render, readback, encode, then base64 transport — [chromium headless-dev](https://groups.google.com/a/chromium.org/g/headless-dev/c/aVZw00nzxTU); [techbloat guide](https://www.techbloat.com/?p=1949699)
- A Rust crate ships a benchmark comparing polling `captureScreenshot` with `startScreencast`, but no published results — [glass-browser screencast_benchmark.rs](https://docs.rs/crate/glass-browser/0.2.6/source/examples/screencast_benchmark.rs)
- Screencast frames are not delivered on every frame. They only come when the compositor produces new frames, and the client must ack each one (`Page.screencastFrameAck`) — [chromium-discuss](https://groups.google.com/a/chromium.org/g/chromium-discuss/c/FtbY6eawWI8); [CDP Page domain](https://chromedevtools.github.io/devtools-protocol/tot/Page/) (doc, not re-fetched)
- rrweb-based replay cost scales with DOM size and mutation rate. Flashduty measured about 757 ms CPU delta on a large-table page against about 11 ms on a typical business page. Sentry disables recording after several thousand mutations at once. A PostHog user profile showed rrweb at about 55% of main-thread time on heavy views — [Sentry overhead docs](https://docs.sentry.io/product/session-replay/web/performance-overhead/); [Flashduty](https://docs.flashcat.cloud/en/rum/sdk/web/performance-impact); [posthog-js #3273](https://github.com/PostHog/posthog-js/issues/3273); [PostHog benchmark](https://posthog.com/blog/session-recording-performance)
- Playwright's old `page.accessibility` API is deprecated. Puppeteer's snapshot calls `Accessibility.getFullAXTree` for the whole frame, and wrappers expose a `depth` limit. Scoping to a root reduces work. One third-party "40-70%" figure is unbenchmarked — [Playwright accessibility (deprecated)](https://playwright.dev/docs/api/class-accessibility); [puppeteer Accessibility.ts](https://app.unpkg.com/puppeteer-core@24.39.1/files/src/cdp/Accessibility.ts); [markaicode](https://markaicode.com/playwright-mcp-2-3-snapshot-optimization/)

### Inferences
- **Estimate:** injected listeners plus a binding give about 1 to 10 ms from user action to Python callback (one IPC hop). That is far faster than any pixel+OCR pipeline. Not measured.
- Recording the user's real Chrome needs Chrome started with `--remote-debugging-port` (Playwright `connect_over_cdp`), or a Playwright-launched persistent context. Plan the demo around a Playwright-launched browser.
- Google Sheets and Excel Online render the grid in canvas, so DOM and rrweb capture of cell contents is weak there. Prefer the AX tree or app-level APIs. (Inference, not sourced.)

### Gaps
- No published ms numbers for `captureScreenshot`, screencast frame latency, `getFullAXTree`, or `ariaSnapshot` on typical pages. Run the glass-browser example or a 20-line timing loop.

## No-pixel event streams: AXObserver, CGEventTap, NSWorkspace, NSPasteboard (latency, coverage in Excel and Chrome, permissions)

### Takeaway
A no-pixel stack is: AXObserver on the frontmost app (focus, value and selection changes), a listen-only CGEventTap (clicks and keys, Input Monitoring), NSWorkspace activation notifications (app switches, no permission) and NSPasteboard `changeCount` polling every 250 to 500 ms (copy/paste). That is event-driven and cheap. Chrome only exposes its web AX tree once a client sets `AXEnhancedUserInterface` (or with `--force-renderer-accessibility`). Excel's grid AX coverage is undocumented and must be checked with Accessibility Inspector.

### Cited Findings
- Chromium on Mac turns on renderer accessibility when a client such as VoiceOver sets `AXEnhancedUserInterface` on the app. It can be forced with `--force-renderer-accessibility` or via chrome://accessibility — [Chromium accessibility design doc](https://chromium.org/developers/design-documents/accessibility)
- Sonoma changed the signals. Chromium now debounces `AXEnhancedUserInterface` updates with a timer and enables basic AX mode when an `accessibilityRole` request arrives without VoiceOver — [Chromium commit 34d5b59](https://chromium.googlesource.com/chromium/src/+/34d5b59a67da7b0ea1a3eb90835467eb63e7262e)
- Electron apps use `AXManualAccessibility` instead, settable with `AXUIElementSetAttributeValue`. Chromium (Chrome) still uses `AXEnhancedUserInterface` — [Electron accessibility docs](https://electronjs.org/docs/latest/tutorial/accessibility); [Apple Dev Forums 659755](https://developer.apple.com/forums/thread/659755)
- AXObserver gotcha: `kAXSelectedTextChangedNotification` registered on the app element stopped arriving after a restart until Accessibility Inspector was launched. It still arrived when registered on the specific text field. Apple says to register on the application element to get children's notifications — [Apple Dev Forums 784150](https://developer.apple.com/forums/thread/784150)
- Spreadsheet AX precedent: Numbers' grid did not expose on-screen coordinates of the selected cell (2013), and the AXTable role has "no real concept of a selected set of cells" (2007). Old, and not about Excel — [accessibility-dev 2013](https://lists.apple.com/archives/accessibility-dev/2013/Mar/msg00018.html); [accessibility-dev 2007](https://lists.apple.com/archives/accessibility-dev/2007/Nov/msg00014.html)
- CGEventTap permissions: a `listenOnly` tap triggers the Input Monitoring request and a `defaultTap` triggers Accessibility. Accessibility appears to cover listening too. Apps may fail to appear in the Input Monitoring list (forum reports, conflicting) — [Apple Dev Forums 828052](https://developer.apple.com/forums/thread/828052); [Apple Dev Forums 122492](https://developer.apple.com/forums/thread/122492)
- Hazard: revoking Accessibility while a CGEventTap is active can freeze system-wide input on Sequoia, Tahoe and later — [Apple Dev Forums 844416](https://developer.apple.com/forums/thread/844416); [Apple Dev Forums 735204](https://developer.apple.com/forums/thread/735204)
- NSPasteboard has no change notification, so polling `changeCount` is standard. Hammerspoon's default interval is 0.25 s. A shipped clipboard manager polled at 0.5 s with negligible idle cost. OpenJDK checks on app-activation instead — [Apple changeCount](https://developer.apple.com/documentation/appkit/nspasteboard/changecount.md); [Hammerspoon pasteboard.watcher](https://www.hammerspoon.org/docs/hs.pasteboard.watcher.html); [dev.to clipboard manager](https://dev.to/eduardo_revillavaquero_0/i-shipped-a-clipboard-manager-inside-the-macos-app-store-sandbox-heres-what-works-and-what-5a30); [PyPI pasteboard](https://pypi.org/project/pasteboard/0.3.3)
- Screenpipe (open-source screen recorder) design: capture is triggered by OS events seen through CGEventTap (app switch, click, typing pause, scroll). It pairs each capture with the AX tree and falls back to Apple Vision OCR only when AX is empty. It claims AX text extraction takes 10 to 50 ms against 100 to 500 ms for OCR (single-source claim). Official docs list default FPS 1.0 (macOS 0.5). Claimed CPU is 5 to 20% — [screenpipe architecture (docs)](https://docs.screenpi.pe/architecture); [mintlify architecture](https://mintlify.com/screenpipe/screenpipe/architecture); [mcpservers listing](https://mcpservers.org/servers/mediar-ai/screenpipe)
- Screenpipe skips OCR on unchanged frames using a cache keyed on (window_id, image_hash) (secondary source) — [scrapbox write-up](https://scrapbox.io/mrsekut-p/2026%2F2%2F26_screenpipe%E3%81%AE%E5%AE%9F%E8%A3%85)
- App activation: `NSWorkspace.didActivateApplicationNotification` on `NSWorkspace.shared.notificationCenter` needs no TCC permission — [Apple docs](https://developer.apple.com/documentation/appkit/nsworkspace/didactivateapplicationnotification) (doc, not re-fetched)

### Inferences
- Copy screenpipe's architecture: event-triggered capture, AX first, OCR fallback, hash dedupe. It is a proven design for "watch any app cheaply".
- **Estimate:** AXObserver callbacks and CGEventTap events arrive within a few ms of the action. They run on a CFRunLoop, so Python needs PyObjC with a running loop (or a Swift helper that prints JSON lines).
- Permissions to grant before the demo: Accessibility (AXObserver, AX reads, and taps), Input Monitoring (listen-only tap), and Screen Recording only if you also take pixels. All go to the host process (Terminal or Python).
- For Chrome, setting `AXEnhancedUserInterface=true` on Chrome's app element from your observer turns on full web AX, at some cost in Chrome performance. Inside a Playwright-controlled browser, CDP is simpler and richer.

### Gaps
- No source confirms which AX notifications Excel for Mac emits on cell selection or edit, or whether it exposes cell values via AX. Test with Accessibility Inspector (`kAXSelectedChildrenChangedNotification`, `kAXValueChangedNotification`, `kAXFocusedUIElementChangedNotification` on the app element).
- No measured latency figures for AXObserver or CGEventTap delivery.

## Excel for Mac: AppleScript/JXA/xlwings read speed, selection polling, event hooks

### Takeaway
I found no published benchmarks. On Mac, xlwings drives Excel through Apple Events (AppleScript bridge), so each call is an inter-process round trip. Read whole ranges in one call and poll `selection` / `active cell` at a modest rate (2 to 5 Hz). There is no documented push event hook from Excel for Mac to an external process. Office.js add-in events (e.g. `onSelectionChanged`) are the main alternative but need an add-in.

### Cited Findings
- xlwings: non-default reader options and `expand()` on big dynamic ranges are "inefficient" and slow reads. Some features are unsupported on macOS. Excel for Mac does not support multiple instances — [xlwings reader docs](https://docs.xlwings.org/en/0.36.6/pro/reader.html); [xlwings API docs](https://docs.xlwings.org/en/0.26.1/api.html)
- Cross-process cell-by-cell access is "extremely slow". Batch whole blocks in one call (Windows COM article, same principle for Apple Events) — [WPS article](https://www.wps.com/office-quick-solution/excel-data-problems/fix-slow-python-and-xlwings-data-exports-to-excel/)

### Inferences
- **Estimate:** one `osascript` call costs tens to roughly 100+ ms (process spawn plus Apple Event). An in-process Apple Event via xlwings or appscript is a few to tens of ms. So polling the selection address plus value at 2 to 5 Hz is affordable. Not measured. Time `osascript -e 'tell application "Microsoft Excel" to get address of selection'` locally.
- Hybrid for Excel: AXObserver or CGEventTap tells you when something happened, then one Apple Event read tells you what (selection address, value, formula). That avoids constant polling.
- Automation (Apple Events) permission prompt: "Terminal wants to control Microsoft Excel" appears once per host app.

### Gaps
- No measured Apple Event latency for Excel for Mac 16.x. No authoritative statement on Excel for Mac AppleScript events (e.g. a selection-change handler). Not found.

## Local OCR speed: Apple Vision VNRecognizeTextRequest and ocrmac

### Takeaway
Apple Vision OCR is local and fast enough for event-triggered use (about 130 to 210 ms per image on an M3 Max via ocrmac) but too slow for continuous video-rate OCR. Use it as a fallback when AX or DOM text is missing, with hash dedupe.

### Cited Findings
- ocrmac timings, MacBook Pro M3 Max, `recognize` on the README sample image, mean of 7 runs: **accurate 207 ms ± 1.5 ms, fast 131 ms ± 0.7 ms, livetext 174 ms ± 4.1 ms**. LiveText needs macOS Sonoma+. `fast` supports fewer languages. Install with `pip install ocrmac`, and it accepts a PIL image — [ocrmac GitHub](https://github.com/straussmaximilian/ocrmac)
- WWDC19: fast path about 0.25 s against accurate about 2 s on a small note image (2019 hardware, old). Fast is a traditional OCR, accurate is a neural net — [WWDC19 234 slides](https://devstreaming-cdn.apple.com/videos/wwdc/2019/234rye7511ohnx5dmvl/234/234_text_recognition_in_vision_framework.pdf?dl=1); [WWDC Notes](https://wwdcnotes.com/documentation/wwdc19-234-text-recognition-in-vision-framework/); [Apple docs](https://developer.apple.com/documentation/vision/recognizing-text-in-images.md)
- Fast can detect more text blocks but misrecognize characters (forum) — [Apple Dev Forums 772505](https://developer.apple.com/forums/thread/772505)
- Newer Swift-only `RecognizeTextRequest` API exists (macOS 15+) — [Apple docs RecognizeTextRequest](https://developer.apple.com/tutorials/data/documentation/vision/recognizetextrequest.md); [Apple Dev Forums 766505](https://developer.apple.com/forums/thread/766505)
- Screenpipe claims OCR is 100 to 500 ms against 10 to 50 ms for AX text (single source) — [mintlify screenpipe architecture](https://mintlify.com/screenpipe/screenpipe/architecture)

### Inferences
- Crop to the active window or the region near the click before OCR. Time scales with pixel count. (**Estimate**, consistent with Vision's design, not measured here.)
- Budget: event → frame (SCStream cached, about 0 ms) → crop → ocrmac fast (about 130 ms) gives about 150 to 250 ms end-to-end on Apple Silicon. **Estimate.**

### Gaps
- No ocrmac numbers on base M1/M2 or for full 5K-Retina screenshots. No comparison of LiveText accuracy against accurate on UI text.
