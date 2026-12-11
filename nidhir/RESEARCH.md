# Research behind PLAN v3

This file backs the `[R1]`…`[R13]` tags in [PLAN.md](PLAN.md). Each section gives the decision, the evidence, and what it means for us.

**How it was made.** Five web-research passes on 2026-12-11:
1. detecting repetition from events;
2. recording and SOP writing;
3. harness design and pause/resume APIs;
4. skill libraries and autonomy;
5. when desktop agents should ask.

**How far to trust it.** Numbers are as reported on the linked pages on that date. Spot-check a number before it goes on a slide. Items marked **(design)** are our own choice built from the sources. Items marked **(unverified)** must be tested on the demo laptop.

---

## R1. The trigger is plain code; no LLM runs while watching
- **A non-LLM trigger won at "when to act".** A temporal-graph trigger had the highest AUC of nine trigger designs, at about 11–14 ms per event on a laptop. It also improved the quality of the suggestion that followed by 16.7 F1 points on average. [arXiv 2605.30152](https://arxiv.org/abs/2605.30152)
- **LLMs over-trigger.** On ProactiveBench the best fine-tuned model reached 66% F1 and GPT-4o tended to over-predict help. [arXiv 2410.12361](https://arxiv.org/abs/2410.12361). On ProEvent, agents "overact"; GPT-5.1 was right in 26.7% of scenarios. [arXiv 2607.17701](https://arxiv.org/abs/2607.17701)
- **A cheap always-on watcher is a known pattern.** NightWatch pairs a tiny watcher with the main model and cut wasted time by 53%. [arXiv 2611.28947](https://arxiv.org/abs/2611.28947)
- **Task-mining vendors do it in code too.** Their patents describe clustered events plus repeated-sequence search and sliding signatures, with no LLM:
  - Soroco: [US11816112](https://patents.google.com/patent/US11816112)
  - Kofax: [US12205058B2](https://patents.google.com/patent/US12205058B2/en)
- **Cost of the alternative.** One screenshot is roughly 1.2–1.5k tokens at ~1280–1920 px ([OpenAI images guide](https://developers.openai.com/api/docs/guides/images-vision)). One every 5 seconds is about 1M tokens per hour of watching.
- **For us:** `/detect` is code only. This is both our "timing" answer and the Langfuse cost story (eval 1 in PLAN 14.3).

## R2. Watch events and accessibility labels, not pixels
- **Event-driven capture.** screenpipe captures on app switch, click, typing pause (500 ms) and clipboard, reads the accessibility tree first and falls back to OCR. [spec](https://github.com/screenpipe/screenpipe/blob/main/docs/EVENT_DRIVEN_CAPTURE_SPEC.md)
- **Labels and key logs matter.** In Work2Skill, removing accessibility annotations, indexed images or key logs cost 5–10 points of downstream success. [arXiv 2610.12984](https://arxiv.org/abs/2610.12984)
- **A deterministic macOS detector exists.** Activity Frames (MIT) finds routines from accessibility events with no model. It resolves a click to the smallest containing element, then a ±40 px ring, otherwise leaves it unresolved. [paper](https://arxiv.org/html/2608.05784), [code](https://github.com/nossa-y/activity-frames)
- **Accessibility is not always there.** Only 36% of the top 99 Mac apps have good accessibility metadata and 18% have none. [Screen2AX, arXiv 2507.16704](https://arxiv.org/abs/2507.16704). That is why we keep enrichers (AppleScript for Excel, preload for our tab) and computer use as fallbacks.
- **macOS facts used by `petwatch`:**
  - app switches: `NSWorkspace.didActivateApplicationNotification`;
  - window changes: `AXObserver`;
  - click target: `AXUIElementCopyElementAtPosition`;
  - clipboard: poll `NSPasteboard.changeCount` every 250–500 ms (there is no change notification);
  - secure fields (`AXSecureTextField`) are skipped;
  - Chromium/Electron apps expose web content only after `AXManualAccessibility` / `AXEnhancedUserInterface` is set.
- **Cua cannot be the observer.** Its recorder logs only its own actions, never human input. [RECORDING.md](https://github.com/trycua/cua/blob/main/libs/cua-driver/rust/Skills/cua-driver/RECORDING.md)

## R3. Detector design
- **Split context from data.** The event class is built only from context attributes (action, app, element type, label). Values that contain digits, URLs, emails or names are treated as data. Rebmann & van der Aa, Information Systems 2024: [paper](https://madoc.bib.uni-mannheim.de/67178/1/1-s2.0-S0306437924000620-main.pdf). The same idea is in Leno et al. on data-transfer routines: [arXiv 2001.01007](https://arxiv.org/abs/2001.01007v1).
- **Completion actions mark the end of a round.** Rebmann uses a keyword list (ok, submit, send, save…).
- **Copy→paste flow is the strongest anchor** and does not break when the user does something else in between. [Shen 2009, Oregon State](https://web.engr.oregonstate.edu/~tgd/dissertations/shen-jianqiang-dissertation.pdf)
- **Similarity between rounds:** 1 − edit distance / max length. [DVSM](https://eecs.wsu.edu/~holder/pubs/TKDE2010.pdf)
- **Window-by-window classification gives false alarms; smoothing over ~10 observations fixed it.** [TaskTracer, IJCAI 2007](https://web.engr.oregonstate.edu/~tgd/publications/ijcai07-TaskSwitches.pdf)

| Threshold | Value | Source |
|---|---|---|
| Rounds before offering | 2 | EAGER ([CHI'91](https://acypher.com/Publications/CHI91/EagerCHI.html)) |
| Rounds before acting with no human check | ≥ 3 | Activity Frames; Rebmann |
| Routine length | 3–60 actions, ≥ 2 distinct targets | Activity Frames |
| Round similarity | ≥ 0.75 new, ≥ 0.8 tracking | DVSM **(design value)**; Soroco patent (0.8) |
| Max gap inside a round / session cut | 90 s | Activity Frames |

Useful libraries with permissive licences: `rapidfuzz` (edit distance on token lists), `scikit-sequitur`, `prefixspan`. Avoid pm4py (AGPL) and SPMF (GPL).

## R4. What to show the SOP writer
- **Action log plus key frames beats either alone.**
  - ECLAIR: SOP correctness 0.60 from a text description, 0.90 with key frames, 0.93 with key frames plus the action log. [arXiv 2405.03710](https://arxiv.org/abs/2405.03710)
  - WONDERBREAD: F1 0.49 → 0.71 → 0.82. [arXiv 2406.13264](https://arxiv.org/abs/2406.13264)
- **Models invent steps.** In WONDERBREAD recall was higher than precision. That is why our writer must cite `evidenceEventIds` and code rejects nodes without them.
- **Which frames.** One frame just before each action, with a marker on the click point and a crop of the target ([ShowUI-Aloha](https://arxiv.org/abs/2601.07181)). About 10–24 images per workflow is typical (Work2Skill).
- **OpenAI models do not take video**; send still frames. [openai-node #1778](https://github.com/openai/openai-node/issues/1778)
- **For us:** our event log is already rich (labels, selectors, `rowRef`), so P0 sends events only. Keyframes are P2.

## R5. SOP format
- **Typed nodes.** EXECUTE (deterministic, no model), DECIDE (one bounded choice; the engine routes), GENERATE (free text against a schema). Compiled runs were about 98× cheaper and 76× faster, with break-even after 31–50 runs. [arXiv 2611.36322](https://arxiv.org/abs/2611.36322)
- **Checks on every step.** PreAct stores a check per state and hands control back "the moment something is off". [arXiv 2606.17929](https://arxiv.org/abs/2606.17929). AgentRR uses small check functions as a "trust anchor". [arXiv 2505.17716](https://arxiv.org/abs/2505.17716)
- **Named subgoals help.** On vague tasks, grouping steps into named subgoals raised the pass rate from 76.7% to 90.7%; a flat list gave 86.0%. [arXiv 2606.20978](https://arxiv.org/abs/2606.20978)
- **Human-readable side.** The Agent Skills format (`SKILL.md`: what it does and when to use it, then steps) is what Claude Code and Codex use. Codex Record & Replay drafts skills as *when to use / inputs / steps / verify*. [spec](https://agentskills.io/specification), [Codex](https://learn.chatgpt.com/docs/extend/record-and-replay)
- **Expect drafts to fail.** PreAct's "clean re-run must pass" gate rejected 83–89% of first compiles. Hence our code validation and the *Step* level for a new skill.

## R6. Skill library and matching
- **More skills, worse picks.** Growing a library to 202 skills cut performance by up to 21%, almost all from choosing a similar-but-wrong skill. [arXiv 2605.24050](https://arxiv.org/abs/2605.24050)
- **Tool selection degrades past 30–50 options in context.** [Anthropic tool search docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool)
- **Index the body, not only the description.** Hiding the skill body from the router cost 37–44 points of top-1 accuracy. [SkillRouter, arXiv 2603.22455](https://arxiv.org/abs/2603.22455)
- **Cheap retrieval is enough.** In PreAct a plain embedding retriever matched or beat the LLM selector.
- **Always allow "none".** Models are bad at noticing that the right tool is missing. [MetaTool](https://arxiv.org/abs/2310.03128)
- **Match against a closed set.** Open-ended "guess what the user is doing" is weak: 17% of next-action predictions aligned in LongNAP. [arXiv 2603.05923](https://arxiv.org/abs/2603.05923)
- **Two thresholds: do nothing / ask / act.** [Horvitz, CHI'99](https://www.erichorvitz.com/chi99horvitz.pdf)
- **Progressive disclosure.** Claude Code and Codex keep only names and descriptions in context and load the full skill on selection. [Claude Code](https://code.claude.com/docs/en/skills), [Codex](https://learn.chatgpt.com/docs/build-skills)
- **For us:** code filter (apps, first steps, sheet columns), then one small LLM pick only when several skills fit. 0.5 / 0.85 are **design values**.

## R7. Engine: replay with checks, model only on drift, separate verifier
- **Deterministic replay with fallback.** See R5 (typed workflows, PreAct). DeltaReplay decides per step: follow, re-bind parameters, or hand to the agent. [arXiv 2610.11707](https://arxiv.org/abs/2610.11707)
- **Keep the executor flat.** Agent S3 removed its separate planner ("unnecessary and sometimes counterproductive") and went from 48.8% to 62.6% on OSWorld with 52% fewer model calls. [arXiv 2510.02250](https://arxiv.org/abs/2510.02250)
- **Do not let the agent grade itself.** "Agents reliably skew positive when grading their own work." [Anthropic, harness design](https://anthropic.com/engineering/harness-design-long-running-apps). Our row check is code, and the false-success judge is a separate model.
- **A pre-action critic helps** because GUI actions often cannot be undone. [GUI-Critic-R1](https://arxiv.org/abs/2506.04614v1)
- **One append-only log, stateless harness.** [Anthropic, Managed Agents](https://www.anthropic.com/engineering/managed-agents)

## R8. Lane order, and Cua Driver facts
- **Most precise tool first.** Claude Code tries connectors, then shell, then browser, then computer use. [docs](https://code.claude.com/docs/en/computer-use)
- **APIs plus GUI beat GUI alone.** In UFO2, adding native APIs raised success from 16.3% to 24.5%. [arXiv 2504.14603](https://arxiv.org/abs/2504.14603)
- **Structure beats pixels.** On GUIOpsBench the best screenshot-only result was 13.7%; with page structure it was 50.1%. [arXiv 2611.38462](https://arxiv.org/abs/2611.38462)
- **Cua Driver** ([site](https://cua.ai/cua-driver), [MCP tools](https://cua.ai/docs/cua-driver/reference/mcp-tools), [README](https://raw.githubusercontent.com/trycua/cua/main/libs/cua-driver/README.md)):
  - Drives native macOS apps through the Accessibility API, in the background by default.
  - Three interfaces: MCP server (`cua-driver mcp`), CLI (`cua-driver call <tool> '<json>'`, needs `cua-driver serve`), Python.
  - `get_window_state` returns the accessibility tree and a screenshot of **one window**; it is read-only. `verify_state` checks 1–8 conditions.
  - Actions (`click`, `type_text`, `press_key`, `set_value`) take an `element_token` from the latest snapshot; older tokens fail as `stale_element_token`.
  - The implicit session ends after 5 minutes idle; use `start_session`.
  - Needs Accessibility and Screen Recording permission.
  - Deprecated, do not use: `replay_trajectory`, Computer History, the old `cua-agent` package.
- **(unverified)** Whether a Cua click by x/y inside a window works for the computer-use loop, and whether Cua's actions show up in our event tap.

## R9. Asking: code must trigger it, and how to ask well
- **Agents rarely ask on their own.**
  - BLIND-ACT: nine frontier models pushed on through ambiguous or infeasible desktop tasks 80.8% of the time. [arXiv 2510.01670](https://arxiv.org/abs/2510.01670)
  - MID-Bench: agents given an explicit "ask the user" action used it about 0.1% of the time. [EMNLP 2026](https://aclanthology.org/2026.emnlp-main.1236/)
  - DeskCraft: "persistent failures in proactive clarification". [arXiv 2606.03103](https://arxiv.org/abs/2606.03103)
- **The rule for several matches.** If more than one option survives, ask. [KnowNo, arXiv 2307.01928](https://arxiv.org/abs/2307.01928)
- **Pausing at decision points beats choosing for the user.** [Morae, arXiv 2508.21456](https://arxiv.org/abs/2508.21456)
- **Multiple choice beats open questions.** [Choose, Don't Label, arXiv 2604.08792](https://arxiv.org/abs/2604.08792)
- **Show evidence with each option.** Clarifying questions made users review less and accept more errors. [Is That Clear?, arXiv 2611.01087](https://arxiv.org/abs/2611.01087)
- **Few questions.** A cap of 1–3 kept 86–94% of the reward at 36–73% less attention cost. [arXiv 2610.24411](https://arxiv.org/abs/2610.24411)
- **Timing.** Goal questions lose almost all value after ~10% of the run; input questions stay useful until ~50%; asking after the midpoint was worse than never asking. [arXiv 2605.07937](https://arxiv.org/abs/2605.07937). Hence the preflight.
- **Checkpoints.** 81% of users preferred intermediate confirmations over confirm-at-end. [arXiv 2510.05307](https://arxiv.org/abs/2510.05307)
- **"This one" vs "all like this".** OpenRefine's ✓ / ✓✓ and its "create new" for none-of-these. [docs](https://openrefine.org/docs/manual/reconciling)
- **Desktop agents have ask states.** UFO2 has `PENDING` and `CONFIRM` ([docs](https://microsoft.github.io/UFO/ufo2/app_agent/state)); UI-TARS has `CallUser()`.
- **OpenAI computer-use pitfalls.**
  - The model sometimes asks for confirmation in text with no action, which stalls naive loops. [forum](https://community.openai.com/t/cua-how-to-acknowledge-confirming-action-with-user-when-no-pending-safety-checks-are-present/1267725)
  - Safety checks must be acknowledged by a person.
  - Continuing a response does not restore screen state, so take a new screenshot after every answer. [guide](https://developers.openai.com/api/docs/guides/tools-computer-use)
- **After an interruption, re-plan from a fresh look.** Late mid-task updates dropped performance by up to 60%. [arXiv 2510.11713](https://arxiv.org/abs/2510.11713). OpenClaw never replays an interrupted action. [docs](https://docs.openclaw.ai/nodes/computer-use)
- **(design)** Parked rows with a non-blocking badge; never auto-pick on silence.

## R10. Learning from answers
- **General memory over-applies.** Agents with a memory store violated 57.5% of applicable preferences; scoped, revisable rules cut that by 19–42 points. [TellOnce, arXiv 2606.13174](https://arxiv.org/abs/2606.13174). File-based memory applied preferences where they did not belong. [arXiv 2610.30485](https://arxiv.org/abs/2610.30485)
- **Patch, do not rewrite.** Regenerating a whole playbook causes "context collapse"; small delta updates do not. [ACE, arXiv 2510.04618](https://arxiv.org/abs/2510.04618)
- **Every rule needs a condition for when it applies.** [AutoGuide, arXiv 2403.08978](https://arxiv.org/abs/2403.08978)
- **Count how often a rule was right.** [ExpeL, arXiv 2308.10144](https://arxiv.org/abs/2308.10144)
- **Validate by replay, not by asking a model.** The best model's F1 at judging SOP adherence was 0.27 (WONDERBREAD).
- **Show the change before saving it.** [Augment Memory Review](https://www.augmentcode.com/blog/how-we-built-memory-review)
- **Never build rules from screen text.** Ordinary queries could plant records in agent memory with 98.2% success. [MINJA, arXiv 2503.03704](https://arxiv.org/abs/2503.03704)
- **Workflows with condition checks and fallbacks** raised success on repetitive tasks from 24.2% to 70.1%. [ReUseIt, arXiv 2510.14308](https://arxiv.org/abs/2510.14308)

## R11. Trust ladder and timing of offers
- **EAGER (1991).** Offered after two matching rounds. "All subjects were uncomfortable with giving up control", so it added a step mode. [paper](https://acypher.com/Publications/CHI91/EagerCHI.html)
- **DiLogics / WebRobot.** Two rows shown, the third confirmed, the rest automatic. [DiLogics](https://ar5iv.labs.arxiv.org/html/2308.05828), [WebRobot](https://arxiv.org/abs/2203.09993)
- **Levels of autonomy** (operator → collaborator → consultant → approver → observer); autonomy is designed separately from capability. [arXiv 2506.12469](https://arxiv.org/abs/2506.12469)
- **Trust grows with use.** Full auto-approve rises from ~20% of sessions for new users to over 40% for experienced ones, while interruptions also rise. [Anthropic 2026](https://www.anthropic.com/research/measuring-agent-autonomy)
- **Offer at a break.** Notifications at task breakpoints cut frustration and reaction time. [Iqbal & Bailey, CHI 2008](https://www.interruptions.net/literature/Iqbal-TOCHI10.pdf)
- **Too many suggestions backfire.** With persistent suggestions only 47% preferred the proactive assistant. [arXiv 2410.04596](https://arxiv.org/pdf/2410.04596)
- Promotion numbers in PLAN 6.4 are **design values**.

## R12. Safety
- **Fake pop-ups work.**
  - Realistic deceptive macOS pop-ups fooled the strongest agents about 70% of the time. [macOSWorld, arXiv 2506.04135](https://arxiv.org/abs/2506.04135)
  - Agents clicked adversarial pop-ups 86% of the time, and telling them to ignore pop-ups did not help. [arXiv 2411.02391](https://arxiv.org/abs/2411.02391)
- **Vendor guidance.** Treat screen content as untrusted, confirm sends and purchases, and bound runs by steps, time and cost. [OpenAI](https://developers.openai.com/api/docs/guides/tools-computer-use), [Anthropic](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool)
- **Approval fatigue is real.** Users approve 93% of manual prompts anyway. [Anthropic auto mode](https://anthropic.com/engineering/claude-code-auto-mode). So we ask rarely and with evidence.
- **LinkedIn.** Its user agreement bans automated messaging and scraping. We demo on our own mock page with fictional people.

## R13. Evals
- **Metrics for proactive agents:** precision, recall, false-alarm rate, F1 of "should I speak". [ProactiveBench](https://arxiv.org/abs/2410.12361)
- **SOP quality:** step precision and recall against a hand-written SOP. [WONDERBREAD](https://arxiv.org/abs/2406.13264)
- **Consistency:** report pass^k (all k runs succeed), not only one success. Start with 20–50 cases drawn from real failures, and read the transcripts. [Anthropic, evals for agents](https://anthropic.com/engineering/demystifying-evals-for-ai-agents)
- **Marble's own sample data** (invoice follow-up, purchase routing) gives extra fixtures and seed skills.

---

## Numbers we can say on stage (check each first)
- "A code trigger beat LLM triggers at deciding when to act, at about 12 ms per event." (R1)
- "Agents given an ask-the-user button used it 0.1% of the time. So our asking is code." (R9)
- "Fake pop-ups fool the best agents about 70% of the time. Ours never clicks a dialog it does not know." (R12)
- "Typed SOPs replay about 98× cheaper than letting the model do every step." (R5)
- "With 200 skills, agents get up to 21% worse because they pick the wrong one. Ours filters by app and first steps before any model sees them." (R6)

## Test on the demo laptop first (unverified)
1. Excel exposes the clicked cell and ribbon buttons to accessibility hit-testing (`petwatch`).
2. AppleScript can read the selection and write a cell without bringing Excel to the front.
3. `cua-driver call get_window_state` works on Excel; a Cua click does not move the mouse; its actions are marked non-hardware in our event tap.
4. The Electron app (and its child `petwatch`) gets Accessibility + Input Monitoring; `desktopCapturer` gets Screen Recording.
5. `gpt-6.1-terra` accepts image input (only needed for P2 keyframes).

## Not used, on purpose
- **OpenAI Agents SDK pause/resume** (`needs_approval`, `RunState.to_json()`): our engine owns the run state (`runs/<runId>.jsonl`), so a question is just a parked row. Useful later if the recovery loop becomes a full agent. [docs](https://openai.github.io/openai-agents-python/human_in_the_loop/)
- **MCP elicitation:** our `Question` type follows its shape (options with id + title, accept / decline / cancel), so we could expose it later. [spec](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation)
- **A rolling video buffer:** event-timed screenshots are simpler and enough for SOP writing.
