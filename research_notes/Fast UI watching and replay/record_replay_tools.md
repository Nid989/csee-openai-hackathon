# Record & replay tools for a macOS desktop agent (Excel + Chrome): survey, Dec 2026

Researched 2026-12-11. Facts come from primary pages (GitHub READMEs and official docs) fetched today unless marked otherwise. "Vendor claim" means the number is self-reported with no published method. "Measured" means a table or benchmark is published.

## 1. Screen/activity recorders (Screenpipe, OpenAdapt, Recall/Rewind-style): local API, macOS, CPU

### Takeaway
Screenpipe is the only mature, macOS-native, always-on recorder with a local API: REST on localhost:3030, plus MCP and accessibility-tree-first capture. Its license is source-available "Screenpipe Commercial", not OSS, though a hackathon falls under its evaluation/non-commercial terms. OpenAdapt (MIT) fits the "record then compile to replay" idea best, but its macOS builds are not production-admitted. Rewind is dead. Recall is Windows-only. Neither is usable.

### Cited Findings
- **Screenpipe: what it captures.** Screen content via the accessibility tree first, with OCR as fallback. Also system audio and mic (Whisper locally, or Deepgram), keyboard input and app switches. Capture is event-driven: a screenshot on app switch, click or typing pause, plus periodic idle captures. Data is stored in local SQLite with FTS5 search. — [Screenpipe GitHub](https://github.com/mediar-ai/screenpipe)
- **Screenpipe: local API.** REST on `localhost:3030` with endpoints for search, frames, audio, elements, health and pipes. Also raw SQL access, a JS SDK and an MCP server (`claude mcp add` one-liner). — [Screenpipe GitHub](https://github.com/mediar-ai/screenpipe)
- **Screenpipe: macOS.** Native .dmg for Apple Silicon and Intel, listed as "Full support". Per-app exclusion of system audio needs macOS 14.4+. — [Screenpipe GitHub](https://github.com/mediar-ai/screenpipe)
- **Screenpipe: resource use.** Planning estimate (vendor) of about 5–20% CPU and 0.5–3 GB RAM for capture; transcription and AI add more. Storage "varies", so measure a typical day. — [Screenpipe GitHub](https://github.com/mediar-ai/screenpipe)
- **Screenpipe: license and setup.** "Screenpipe Commercial License", source-available. Personal, non-commercial, educational, research and limited organizational evaluation use are allowed; commercial use needs a license. Setup: `npx screenpipe record`, or install the app. The README shows no release version and says `main` moves fast. Paid desktop plans exist (Free/Basic/Business). — [Screenpipe GitHub](https://github.com/mediar-ai/screenpipe)
- **OpenAdapt: workflow and license.** MIT. Workflow is `openadapt record`, then `openadapt compile`, then `openadapt flow replay`. Compiled workflows run as deterministic programs or as HTTP/MCP tools. Replay checks the screen before clicks, reads back after writes and emits an Ed25519-signed receipt per write. — [OpenAdapt GitHub](https://github.com/OpenAdaptAI/OpenAdapt)
- **OpenAdapt: macOS and maturity.** Installs via Homebrew on macOS/Linux. Native Mac DMGs are ad-hoc signed 0.15.0 and "not admitted for production". The latest signed snapshot is September 2026 (launcher 1.16.0, Flow 1.35.1, Desktop 0.16.0). The kernel is labeled alpha. About 1.9k stars. Quick start: `uvx --python 3.12 openadapt@latest quickstart`, no API key needed. — [OpenAdapt GitHub](https://github.com/OpenAdaptAI/OpenAdapt)
- **OpenAdapt: reported numbers.**
  - Warm compiled replays cut model calls from 219 to 10 on a 36-task Gemini 3.1 Pro run, about 95% fewer (measured, self-reported).
  - The tagline "1,000x cheaper & 5x faster" is not broken down (vendor claim).
  - The headline "0% silent errors" is contradicted by the README's own tables, e.g. HealthAdminBench with 11 silent errors and ST-WebAgentBench with 27.
  
  — [OpenAdapt GitHub](https://github.com/OpenAdaptAI/OpenAdapt)
- **Rewind.** Rewind/Limitless was acquired by Meta. The Rewind Mac app stopped screen and audio capture on Dec 19, 2025. — [9to5Mac](https://9to5mac.com/2025/12/05/rewind-limitless-meta-acquisition/); [TechCrunch](https://www.techcrunch.com/2025/12/05/meta-acquires-ai-device-startup-limitless/)
- **Marble starter data.** The Marble hackathon repo ships recordings, click traces and a `workflow.json` workflow map for an invoice follow-up task under `data/invoice-follow-up`. It also lists public SOP/demo datasets: WONDERBREAD, GUIOpsBench, SOP-Bench, PSAI and A11y-CUA. — [marble-company/make-it-hackathon](https://github.com/marble-company/make-it-hackathon)

### Inferences
- For "watch Excel + Chrome", Screenpipe gives you accessibility-tree text, app-switch and keystroke events over HTTP without writing a recorder. It does not give a clean semantic action log ("clicked cell B4", "typed X into field Y"), so you would derive actions from frames, elements and input events. A simpler path for a demo is a custom recorder: Chrome via a CDP/extension event log, plus macOS AX/`CGEventTap` for Excel.
- Marble's `workflow.json` + click-trace format is worth copying as the internal "recorded workflow" schema, since the judges will recognize it.

### Gaps
- Microsoft Recall: no primary source fetched this session. From general knowledge it is Windows 11 Copilot+ only, with no public macOS version and no documented local query API for third parties. Treat this as unverified.
- No independent CPU/latency measurements of Screenpipe on Apple Silicon were found; only the vendor estimate.
- OpenAdapt's exact capture modalities (screenshots / input events / AX) are not stated on the current README.

## 2. Desktop agents (Cua, UFO2, Anthropic & OpenAI computer use, Agent S3, macOS-use)

### Takeaway
On macOS, the practical options are:
- **Cua**: MIT for most parts, 35.5k stars, includes Cua Driver for native macOS app control without a VM. Marble's starter uses it.
- **Agent S3**: Apache-2.0, 72.6% on OSWorld, runs on macOS.
- **A raw OpenAI or Anthropic computer-use loop** written by the team.

UFO2 is Windows-only, but its design is worth borrowing: hybrid UIA + vision control detection, mixing API calls with GUI actions, and speculative multi-action (51% fewer LLM calls). macOS-use is archived.

### Cited Findings
- **Cua: components.**
  - Cua Driver: agents inspect and operate native apps and browsers on macOS/Windows/Linux via CLI, MCP or typed SDKs, with "no VM" needed and "background delivery" without moving the pointer or taking focus.
  - Lume: macOS/Linux VMs on Apple Virtualization.Framework.
  - Cua Spaces: desktop app, needs macOS 26+, version 0.9.4.
  - CUA-S1: small computer-use models.
  - Cua Bench: can export trajectories.
  
  — [trycua/cua](https://github.com/trycua/cua)
- **Cua: license and setup.** Mostly MIT. Cua Spaces and Cua Driver Bench are FSL-1.1-MIT, becoming MIT after 2 years. `cua-som` is AGPL-3.0. 35.5k stars, 8,060 commits. One-line installs. No quantified speed claims. The README shows no replay feature. — [trycua/cua](https://github.com/trycua/cua)
- **Marble hackathon starter.**
  - `starter/openai_first_run.py` uses Cua + the OpenAI Agents SDK with 3 tools: view screen, click, ask user.
  - `starter/first_run.py` is a browser starter against a mock invoice desk (`app/index.html`).
  - Desktop mode needs Docker and a ~4.7 GB image.
  - Marble's own app is Electron + Cua.
  - Challenge: an agent that decides when to offer help and when to stay quiet.
  
  — [make-it-hackathon](https://github.com/marble-company/make-it-hackathon)
- **UFO².** MIT, Windows only (UIA/Win32/WinCOM), v2.0.0 (April 2025, LTS). Features: "Hybrid control detection" (UIA + visual), "Hybrid Actions" (GUI + API calls) and speculative multi-action batching with "51% fewer LLM calls" (self-reported). UFO³ Galaxy (Nov 2025) adds Windows/Linux/Android orchestration, still with no macOS. — [microsoft/UFO](https://github.com/microsoft/UFO)
- **Agent S.** Apache-2.0. Runs on macOS, Windows and Linux; the desktop app targets Apple Silicon on macOS 14+. S3 scores 72.60% on OSWorld, described as surpassing human (TMLR 2026). The latest macOS release noted is v0.3.8 (2026-11-27), though links point to v0.3.18 (inconsistent on the page). No speed numbers. — [simular-ai/Agent-S](https://github.com/simular-ai/Agent-S)
- **OpenAI computer tool (Responses API).**
  - Docs examples use `gpt-6.2-sol`. For `gpt-6-astra` the docs recommend code execution over the computer tool.
  - Actions: click, double_click, drag, move, scroll, keypress, type, wait, screenshot. A single `computer_call` carries an ordered `actions` array (batched).
  - The harness is yours: Playwright for browsers, PyAutoGUI for desktop in the sample.
  - Pinned SDKs: `openai` 3.31.0 (Python), playwright 1.61.
  - No latency guidance beyond "run a short group of actions, then check the screen". The examples use 30 s timeouts and 20-turn limits.
  
  — [OpenAI computer use guide](https://developers.openai.com/api/docs/guides/tools-computer-use)
- **GPT-5.4.** Launched March 2026 with native computer use; 75.0% on OSWorld-Verified (vendor-reported). — [The Next Web](https://thenextweb.com/news/openai-gpt-54-launch-computer-use-benchmarks); [VentureBeat](https://venturebeat.com/technology/openai-launches-gpt-5-4-with-native-computer-use-mode-financial-plugins-for)
- **Anthropic computer use.**
  - Latest is `computer_toolset_20260801` (17 member tools, including `zoom`, no beta header). Older versions: `computer_20251124` and `computer_20250124`.
  - The reference implementation is Docker Linux (Xvfb).
  - Latency levers: multiple `tool_use` blocks per turn (batching), about 1,000–1,800 tokens per screenshot, ~500 ms waits after actions, prompt caching, pruning old screenshots.
  - On Retina displays, scale coordinates for the 2x DPR.
  - Docs recommend the browser tool for web-only tasks.
  
  — [Claude computer use docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool)
- **macOS-use (browser-use).** MIT. Archived and read-only as of 2026-09-25. Early-stage, with variable success. The README warns it will not stop at captchas and can use stored credentials. — [browser-use/macOS-use](https://github.com/browser-use/macOS-use)

### Inferences
- The UFO² hybrid idea maps directly onto macOS:
  - Use the AX tree (AXUIElement), as Screenpipe and Cua Driver do, to resolve controls deterministically.
  - Use vision only when AX is missing.
  - Prefer APIs over clicks: for Excel, AppleScript/`openpyxl`/xlwings; for Chrome, CDP/Playwright. This is the main speed lever.
- Every pure screenshot-loop agent (OpenAI, Anthropic, Agent S3) costs one model round trip per step, or per batch. For a fast "replay the repeated task" demo, use them only as the fallback path.
- macOS 26+ is required for Cua Spaces, but Cua Driver has no stated macOS-version floor in the README. Check this before relying on it.

### Gaps
- No published per-step latency (seconds/step) for OpenAI CUA, Claude computer use, Agent S3 or Cua was found in primary sources.
- Grounding models used by Agent S3 were not listed on the README (they are in models.md, not fetched).

## 3. Browser record & deterministic replay (workflow-use, Stagehand, Skyvern, Playwright codegen, rrweb, Chrome Recorder), plus which implement record → deterministic replay → LLM fallback, and the speedups reported

### Takeaway
Two tools explicitly implement "record/explore once → replay without an LLM → fall back to the LLM on failure":
- **browser-use workflow-use** (AGPL-3.0). Records a demo into a workflow file and replays it deterministically. Falls back to Browser Use on a failed step, but the README itself calls the fallback "really bad" and self-healing is roadmap only.
- **Stagehand** (`cacheDir` auto-caching). Replays cached actions with 0 tokens; on a cache miss it re-runs the LLM, with optional `selfHeal`.

Reported speedups are mostly vendor claims:
- Stagehand: 10–100x; ~20–30 s vs 2–3 s per example workflow.
- OpenAdapt: 219 → 10 model calls.
- UFO²: 51% fewer calls.

Playwright codegen and Chrome DevTools Recorder give pure deterministic scripts with multi-selector fallbacks and no AI. rrweb is session replay for viewing, not automation.

### Cited Findings
- **workflow-use: how it works.** You demonstrate a task in the browser (extension recorder), and it generates a workflow file. Workflows run with variables, as a tool with a prompt, or in the cloud "no AI needed". A failed step falls back to Browser Use, which the README calls "really bad". Self-healing (an agent updates the workflow file) is a roadmap item. A newer mode generates a workflow from a natural-language task by running Browser Use once. — [browser-use/workflow-use](https://github.com/browser-use/workflow-use)
- **workflow-use: license and setup.** AGPL-3.0, about 4.3k stars, no releases. "Very early development… don't recommend using this in production." Setup: build the extension (`npm`), `uv sync`, `playwright install chromium`, set `OPENAI_API_KEY`, then `python cli.py create-workflow` / `run-workflow`. GUI on localhost:5173. No quantified speed numbers. — [browser-use/workflow-use](https://github.com/browser-use/workflow-use)
- **Stagehand: local cache.** `cacheDir` stores `act()` and `agent()` results on the first run and replays them later. The cache key is the instruction + start URL + options + agent config; variables are keyed by name, not value. `act()` returns `cacheStatus` HIT/MISS. If the page changes there is no HIT, so the LLM is called again and later runs use the new entry. Delete the cache after big DOM changes. — [Stagehand caching docs](https://docs.stagehand.dev/v3/best-practices/caching)
- **Stagehand: agent auto-caching claims.** "Cached agent workflows run 10-100x faster… zero LLM tokens". The example comments show a first run of ~20–30 s and ~50,000 tokens versus a cached run of ~2–3 s and 0 tokens. These are illustrative, not a benchmark (vendor claim). Recommended handling on failure: `selfHeal: true`, or catch the error, delete `cacheDir` and re-explore. — [Stagehand deterministic agent docs](https://docs.stagehand.dev/v3/best-practices/deterministic-agent)
- **Stagehand v3.** Launched 2025-10-29 with a claimed 20–40% speedup across act/extract/observe, and "44% faster" than v2 per the launch blog (vendor claim). A v4 exists (npm 4.3.0). A secondhand HN comment cites v4 evals of act "4.3x faster, 97% fewer LLM calls", which is not verified against an official source. — [Browserbase changelog](https://www.browserbase.com/changelog/stagehand-v3); [Stagehand v3 blog](https://browserbase.com/blog/stagehand-v3); [HN](https://news.ycombinator.com/item?id=49756671); [unpkg 4.3.0 README](https://unpkg.com/@browserbasehq/stagehand@4.3.0/README.md)
- **Skyvern.** AGPL-3.0. Uses vision LLMs rather than fixed XPaths. Its SDK can try a CSS/XPath selector first and fall back to AI if that fails. Workflows support loops, extraction and file parsing. 64.4% on WebBench (vendor). Self-host via pip (`skyvern quickstart`) or Docker Compose (UI on :8080). Anti-bot features are cloud-only. — [Skyvern GitHub](https://github.com/Skyvern-AI/skyvern)
- **Playwright codegen.** `npx playwright codegen [url]` records into Node/Python/Java/.NET. It prefers role/text/test-id locators and refines them to be unique. You can record assertions. `--save-storage` / `--load-storage` handle auth. Since Chrome 136, automation cannot use the default Chrome profile, so use `--user-data-dir`. — [Playwright codegen docs](https://playwright.dev/docs/codegen)
- **Chrome DevTools Recorder.** Records named user flows. Replay waits for elements to be visible/clickable. Each step stores multiple selectors, tried in sequence during replay (a built-in fallback). It supports slow replay, breakpoints, assertions and performance measurement. Hover is not auto-captured. — [Chrome DevTools Recorder docs](https://developer.chrome.com/docs/devtools/recorder)
- **rrweb.** MIT, ~20.5k stars. Takes a serialized DOM snapshot plus mutation and interaction events for session replay. Used by PostHog, Sentry, Datadog and New Relic. A "token efficient AI session replay format" is on the roadmap, in progress. — [rrweb GitHub](https://github.com/rrweb-io/rrweb)
- **OpenAdapt.** Compiled warm replay: 219 → 10 model calls (36 tasks). — [OpenAdapt GitHub](https://github.com/OpenAdaptAI/OpenAdapt)
- **UFO².** Speculative multi-action: 51% fewer LLM calls. — [microsoft/UFO](https://github.com/microsoft/UFO)

### Summary table (fit for a ~20 h macOS Excel+Chrome hackathon)

| Tool | Role | macOS | License | Setup | Record→replay→LLM fallback? | Speed evidence | Fit |
|---|---|---|---|---|---|---|---|
| Screenpipe | Always-on watcher, REST :3030/MCP | Yes (dmg) | Source-available commercial | Low | No (observes only) | 5–20% CPU (vendor) | Good "watch" layer if license OK |
| OpenAdapt | Record → compile → replay desktop | Brew; DMG not prod | MIT | Low (quickstart) | Yes (compiled, verified replay) | 219→10 calls (self-reported) | Borrow ideas; risky to depend on |
| Cua (Driver/SDK) | Desktop control, VMs | Yes (Spaces needs macOS 26) | MIT (+FSL/AGPL parts) | Low–med | No replay | None | Executor; Marble-aligned |
| Agent S3 | Vision GUI agent | Yes | Apache-2.0 | Med | No | 72.6% OSWorld | Fallback agent |
| UFO² | Hybrid UIA+vision agent | No (Windows) | MIT | n/a | Partial (batching) | 51% fewer calls | Design inspiration only |
| OpenAI / Claude computer use | Screenshot-loop model tool | Harness is yours | API | Med | No (you build caching) | None per-step | LLM fallback path |
| workflow-use | Browser record → deterministic replay | Yes (Chromium) | AGPL-3.0 | Med | Yes (fallback weak) | No numbers | Closest match for Chrome half |
| Stagehand | act/observe/agent with cache | Yes (Node, local Chrome) | MIT (not verified this session) | Low | Yes (cache + selfHeal) | 10–100x, 2–3 s vs 20–30 s (vendor) | Strong for Chrome half |
| Skyvern | Vision browser workflows | Docker/pip | AGPL-3.0 | Med | Selector-first, AI fallback (SDK) | 64.4% WebBench | Heavier than needed |
| Playwright codegen | Deterministic script recorder | Yes | Apache-2.0 (not verified this session) | Very low | Deterministic only | n/a | Replay target format |
| Chrome Recorder | Deterministic flow recorder | Yes (Chrome) | Built into Chrome | Very low | Multi-selector fallback, no AI | n/a | Selector-fallback idea |
| rrweb | DOM session recording | Browser | MIT | Low | No (viewing only) | n/a | Chrome "watch" capture |

### Inferences
- The pattern to build: record events into a step list with multiple selectors per step (Chrome Recorder / Playwright style, plus an AX path for Excel). Replay deterministically. On a selector miss or a failed post-condition, call the LLM/CUA for that step only, then write the healed selector back into the cache (Stagehand-style).
- This matches the only measured evidence (OpenAdapt's ~95% fewer model calls) and the vendor claims (Stagehand 10x).
- workflow-use and Skyvern are AGPL. That is fine for a hackathon demo, but note it if the team ships the code.
- For the Excel half, no off-the-shelf record/replay tool for macOS Excel was found. Teams would need AX events (via Screenpipe or a custom `AXObserver`) plus AppleScript/xlwings replay.

### Gaps
- Chrome Recorder JSON export and `@puppeteer/replay` replay, plus export to Puppeteer/Playwright: the fetched page defers to a separate "Recorder features reference" (not fetched). These are well known but unverified this session.
- Stagehand and Playwright licenses were not re-verified this session (historically MIT and Apache-2.0 respectively).
- No independent (non-vendor) benchmark of cached-replay speedups for Stagehand or workflow-use was found.
- Skyvern "code generation / cached Playwright scripts" features were not mentioned on the current README.
