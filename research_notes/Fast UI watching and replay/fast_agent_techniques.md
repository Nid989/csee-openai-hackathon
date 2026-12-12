# Techniques for Fast, Reliable GUI / Computer-Use Agents (research notes, compiled 2026-12-11)

Context: the executor already drives Chrome through Playwright CDP and Excel through AppleScript, and falls back to vision computer-use. These notes collect sourced evidence on what makes such an agent faster and more reliable. "Measured" means a number from a paper's own experiments. "Claim" means a vendor or abstract statement with no supporting experiment that I could see.

## 1. Accessibility-tree / DOM grounding vs screenshot grounding

### Takeaway
Structured grounding (a11y tree, UIA, DOM) has consistently matched or beaten screenshot-only grounding for success rate. Its weak points are token size and, on desktop, the time it takes to extract the tree. The best published results use a hybrid: structured grounding first, vision only for controls the tree misses. That is the architecture this team already has.

### Cited Findings
- **OSWorld (2024, measured, 15-step cap):** GPT-4 with a11y tree only scored 12.24%, GPT-4o 11.36%. With screenshot only, GPT-4V scored 5.26% and GPT-4o 5.03%. Screenshot plus a11y tree gave GPT-4V 12.17%. Set-of-Mark gave GPT-4V 11.77%, but only 4.59% for GPT-4o. Humans scored 72.36%. — [OSWorld paper, arXiv 2404.07972](https://arxiv.org/html/2404.07972)
- **OSWorld (2024), token cost of a11y trees:** the raw XML tree can reach "millions of tokens", so the authors filtered it to tag/name/text/position/size. Even then, leaf nodes alone can run to tens of thousands of tokens, and about 6,000 tokens of context covered roughly 90% of single observations. Longer inputs were truncated from the beginning. — [OSWorld paper](https://arxiv.org/html/2404.07972)
- **OSWorld-Human (2025/2026), extraction latency:** generating an accessibility tree took 3 to 26 seconds per step in the OSWorld environment. That cost is a reason to query targeted elements rather than dump the full tree each step. — [OSWorld-Human, arXiv 2506.16042](https://arxiv.org/html/2506.16042)
- **UFO2 (Apr 2025, Windows, measured control-detection ablation, Table 3):**
  - GPT-4o on Windows Agent Arena (WAA): UIA-only 23.4%, OmniParser-v2 vision-only 26.6%, hybrid 26.6%.
  - GPT-4o on OSWorld-W: UIA-only 22.4%, vision-only 14.3%, hybrid 22.4%.
  - o1 on WAA: UIA-only 25.3%, vision-only 20.8%, hybrid 27.9%.
  - o1 on OSWorld-W: UIA-only 24.5%, vision-only 14.3%, hybrid 28.6%.
  - The hybrid turned up to 9.86% of otherwise unrecoverable cases into completions. — [UFO2, arXiv 2504.14603](https://arxiv.org/html/2504.14603v2)
- **UFO2 (Apr 2025, overall, Table 1):** UFO2 with GPT-4o scored 27.9% on WAA and 28.6% on OSWorld-W. For comparison:
  - OpenAI Operator: 20.8% and 14.3%
  - Agent S (GPT-4o): 18.2% and 12.2%
  - UFO2 with o1: 30.5% and 32.7%

  The introduction claims a "50% relative improvement" over Operator. Table 1 actually shows about 2x on OSWorld-W, so the paper is internally inconsistent here. — [UFO2](https://arxiv.org/html/2504.14603v2)
- **SkillWeaver (Apr 2025):** the authors say some websites do not parse well into accessibility trees, which hurts a11y-based agents. — [SkillWeaver, arXiv 2504.07079](https://arxiv.org/abs/2504.07079)
- **State of the art in 2026 (aggregators, low confidence, conflicting):**
  - The top OSWorld-Verified entries are reported around 86–90%. One example is "Intelligence-Indeed Agent" at 90.19%, dated 2026-07-25.
  - Snapshots from different aggregators disagree, and the numbers are often self-reported. — [benchlm.ai OSWorld-Verified](https://benchlm.ai/benchmarks/osWorldVerified); [presenc.ai](https://presenc.ai/research/osworld-computer-use-leaderboard-2026); [DEV Community](https://dev.to/gentic_news/inagent-hits-902-on-osworld-first-agent-past-90-1pc5)
  - UI-TARS-2-2509 is listed at 53.1% on OSWorld-Verified with a 100-step budget. — [Yutori leaderboard](https://yutori.com/leaderboards/osworld-verified.md); [UI-TARS-2 report, arXiv 2509.02544](https://arxiv.org/pdf/2509.02544v2.pdf)

### Inferences
- For Chrome, using CDP/DOM with targeted locators (role, text, test-id) is the right primary path. The DOM gives exact targets at zero vision cost. To control tokens, send the LLM a pruned list of interactive elements, not the full tree.
- For Excel, AppleScript (an API) skips grounding entirely, which is better than either a11y or vision grounding. UFO2's GUI+API result in section 2 supports this.
- Keep vision as a narrow fallback only. UFO2's vision-only mode was clearly worse than UIA on OSWorld-W, and the gain from hybrid was in recovery, not the main path.

### Gaps
- I found no study that directly measures per-step token counts and latency for DOM vs screenshot in WebArena-style browser agents.
- I did not verify the WebArena or Windows Agent Arena (WAA) leaderboards for late 2026.
- I did not read the Agent S/S2/S3 papers directly.

## 2. Action caching, record-and-replay, self-healing, skill libraries, API-first

### Takeaway
Replaying recorded or cached actions removes the LLM from the hot path, and the LLM is where 75–96% of latency comes from (section 4). The best measured evidence comes from API/skill approaches: AXIS reports 65–70% less task time, UFO2's GUI+API mode up to 58.5% fewer steps, and AWM and SkillWeaver 25–51% relative success gains. AgentRR and workflow-use are concept or early-stage projects with no published measurements.

### Cited Findings
- **AgentRR, "Get Experience from Practice" (May 2025):**
  - Design: it records traces and summarizes them into multi-level experiences. Low-level experiences are exact UI or API action sequences, which are fast but brittle. High-level experiences are plan summaries that a local model turns into concrete actions.
  - At replay it prefers low-level experience when the context matches and falls back to high-level otherwise.
  - "Check functions" act as a trusted base that verifies flow integrity, preconditions and safety invariants.
  - The paper reports no quantitative results. Its efficiency claims are expected benefits, not measurements, and its only case study gives a number for the baseline alone (OpenAI CUA took about 3 minutes and failed). — [arXiv 2505.17716](https://arxiv.org/html/2505.17716)
- **Stagehand caching (docs, v3, undated):**
  - Local cache: `act()` and `agent()` results are written to `cacheDir` and replayed without LLM calls.
  - Browserbase server cache: keyed on the instruction, page content and options. A hit skips inference, and results expose `cacheStatus` HIT/MISS.
  - On a page change the call becomes a MISS and the LLM runs again. That re-resolution is the self-healing.
  - To keep cache keys stable, the docs recommend scoped selectors, variables for dynamic values, a fixed viewport and consistent wording.
  - The docs give no speed numbers. — [Stagehand caching docs](https://docs.stagehand.dev/v3/best-practices/caching)
- **browser-use/workflow-use (repo, accessed Dec 2026):**
  - It records once and replays deterministic workflows, with variables pulled from forms.
  - Its fallback to the Browser Use agent is described by the README itself as "currently really bad", and self-healing is an unchecked roadmap item.
  - The README says "very early development", not for production, and gives no speed figures. — [GitHub workflow-use](https://github.com/browser-use/workflow-use)
- **Agent Workflow Memory, AWM (Sep 2024, measured):**
  - It induces reusable workflows from past trajectories, offline from training examples or online from test queries.
  - Reported relative success gains: +24.6% on Mind2Web and +51.1% on WebArena. It also needed fewer steps on WebArena (the abstract gives no figure).
  - Online AWM's cross-task/website/domain gain grew from 8.9 to 14.0 absolute points as the train–test gap widened. — [arXiv 2409.07429](https://arxiv.org/abs/2409.07429)
- **SkillWeaver (Apr 2025, measured):**
  - Agents explore sites and distill skills into reusable Python APIs.
  - Reported relative success gains: +31.8% on WebArena and +39.8% on real websites.
  - APIs built by strong agents raised weaker agents by up to 54.3% on WebArena.
  - Synthesized APIs underperform human-written APIs where good APIs exist. Secondary summaries quote different numbers, so cite the abstract. — [arXiv 2504.07079](https://arxiv.org/abs/2504.07079)
- **UFO2 GUI-only vs GUI+API (Apr 2025, measured, 27 OSWorld office tasks, Table 5):**

  | Model | Mode | Success | Avg completion steps |
  |---|---|---|---|
  | GPT-4o | GUI-only | 16.3% | 13.8 |
  | GPT-4o | GUI+API | 22.4% | 12.9 |
  | o1 | GUI-only | 16.3% | 16.0 |
  | o1 | GUI+API | 24.5% | 6.6 |

  The o1 row is a 58.5% step reduction. — [UFO2](https://arxiv.org/html/2504.14603v2)
- **AXIS, API-first agents (Sep 2024, revised May 2025, measured on Microsoft Word):** 65–70% less task completion time and 38–53% less cognitive workload than UI-based agents, with 97–98% accuracy relative to humans. — [arXiv 2409.17140](https://arxiv.org/abs/2409.17140)

### Inferences
- The executor should run a three-tier ladder: API (AppleScript or a direct DOM/CDP call), then cached or recorded selector replay, then an LLM resolving against the DOM, then vision. Escalate one tier only when the tier below fails a check.
- Borrow AgentRR's "check function" idea for safety and speed. Run a cheap deterministic assertion after each replayed step, such as "cell B2 now equals X" or "URL changed", so failures surface immediately without an LLM call.
- Cache keys should be the instruction plus a page signature, such as URL pattern and key landmark selectors, not raw HTML, which changes on every load.

### Gaps
- I found no peer-reviewed measurement of wall-clock or LLM-call reduction from pure record-and-replay caching. Stagehand, workflow-use and AgentRR give no numbers.

## 3. Fast perception models (OmniParser v2, UI-TARS, small VLMs, set-of-marks)

### Takeaway
OmniParser v2 runs at about 0.6 to 0.8 seconds per frame on a GPU. It improves grounding for frontier LLMs, but as a sole detector it lost to native UIA in UFO2. Native agent models like UI-TARS-2 are strong but much slower per task than API/DOM paths. For an executor that already has CDP and AppleScript, these are fallback tools only.

### Cited Findings
- **OmniParser V2 (Feb 2025):**
  - Model card: average latency 0.6 s/frame on an A100 and 0.8 s on a single RTX 4090. — [Hugging Face model card](https://huggingface.co/microsoft/omniparser-v2.0)
  - Microsoft says a smaller icon-caption image size cut latency by 60% vs v1, and that OmniParser + GPT-4o reached 39.6 average on ScreenSpot Pro. — [Microsoft Research blog](https://www.microsoft.com/en-us/research/articles/omniparser-v2-turning-any-llm-into-a-computer-use-agent)
- **OmniParser-v2 as sole detector in UFO2 (measured):** it scored 14.3% on OSWorld-W vs 22.4–24.5% for UIA-only, and only matched or slightly beat UIA on WAA with GPT-4o. — [UFO2](https://arxiv.org/html/2504.14603v2)
- **Grounding share of latency (measured):** a small grounding model takes only 1.8–3.9% of task time in GTA1 and Agent S2, so a faster grounder barely moves end-to-end latency. Planning LLM calls dominate. — [OSWorld-Human](https://arxiv.org/html/2506.16042)
- **Grounding errors are a reliability problem (measured):**
  - 23% of GTA1 failures involved repetitive loops caused by grounding errors.
  - In failed tasks over 50 steps, 66% of steps were wasted in grounding-error loops.
  - After adjusting for those loops, grounding's share of time rose from 2% to 12%. — [OSWorld-Human](https://arxiv.org/html/2506.16042)
- **Set-of-Mark (OSWorld 2024):** it helped GPT-4V (11.77% vs 5.26% with screenshot only) but not GPT-4o (4.59%). The effect depends on the model. — [OSWorld](https://arxiv.org/html/2404.07972)
- **UI-TARS-2 (Sep 2025):** it is reported at 53.1% on OSWorld-Verified with a 100-step budget (aggregator listing). One review gives 47.5% on OSWorld, likely a different variant or budget. I could not verify a UI-TARS-1.5 OSWorld figure. — [arXiv 2509.02544](https://arxiv.org/pdf/2509.02544v2.pdf); [Yutori leaderboard](https://yutori.com/leaderboards/osworld-verified.md)

### Inferences
- A local parser like OmniParser is worth adding only if the vision fallback fires often on a fixed set of non-DOM screens, and only with a local GPU. On a Mac without one, latency will be worse than 0.6 s.
- What makes vision unreliable is grounding loops, more than speed. Add a loop detector (same action plus unchanged screen means stop or escalate) rather than chasing a faster model.

### Gaps
- I found no Apple Silicon latency numbers for OmniParser v2 or small local VLMs.
- I did not obtain UI-TARS per-step inference latency.

## 4. Latency engineering

### Takeaway
LLM planning, reflection and judging calls take 75–96% of computer-use agent time. Screenshots (under 2%) and action execution (under 2%) barely register. To go faster, make fewer, shorter LLM calls: group actions, trim history, plan up front, avoid parse retries, and wait on conditions rather than fixed sleeps.

### Cited Findings
- **OSWorld-Human (Jun 2025, rev. May 2026, measured, Table 1, share of task time):**

  | Component | GTA1 | Agent S2 |
  |---|---|---|
  | Planning (LLM) | 74.6% | 53.5% |
  | Judging (LLM) | 22.5% | n/a |
  | Reflection (LLM) | n/a | 33.6% |
  | Retrieval (once per task) | n/a | 3.1% |
  | Grounding | 1.8% | 3.9% |
  | Screenshot | 0.4% | 1.7% |
  | Action execution | 0.7% | 1.6% |

  — [arXiv 2506.16042](https://arxiv.org/html/2506.16042)
- **OSWorld-Human, absolute times and costs:**
  - Agent S2 took over 40 minutes for a 50-step task.
  - Changing line spacing took an agent 12 minutes, vs under 30 seconds for a human.
  - One Chrome task cost $8.47 and took 27 minutes.
  - The average GTA1 task cost $2.43, 87% of it planning. — [OSWorld-Human](https://arxiv.org/html/2506.16042)
- **OSWorld-Human, step growth:** later steps take up to 3x longer than early ones because prompts carry the full history. The best agents take 2.7–4.3x more steps than humans need.
  - Agent S2 with Gemini 2.5 scored 41.4% on OSWorld but only 15.6% / 9.6% on the paper's efficiency-weighted score (WES).
  - The authors recommend grouping actions, compressing history to a fixed window, prefix caching, speculative decoding, and better grounding with rollback. — [OSWorld-Human](https://arxiv.org/html/2506.16042)
- **UFO2 speculative multi-action (measured, Table 7):** planning several actions per LLM call cut average completion steps with no loss in success.
  - OSWorld-W with o1: 6.80 to 3.30 steps (-51.5%).
  - OSWorld-W with GPT-4o: 13.30 to 7.40.
  - WAA: about 11–12% fewer steps.

  UFO2 reports this as step and inference-cost reduction, not wall-clock latency. — [UFO2](https://arxiv.org/html/2504.14603v2)
- **Fireworks × Notte browser-agent benchmark (May 2026, 720 WebVoyager runs, vendor-run):**
  - Browser operations took about 40–45 s per task, roughly constant across models.
  - Avg task time: Kimi K2.5 60 s (10.2 calls, p50 2.1 s per call); Gemini 2.5 Flash 76 s (14.7 calls, 18.6% parse-retry rate, 22.9% "execution tax" from retries).
  - Call count and retries drove the differences more than per-call latency. The post has some internal table inconsistencies. — [Fireworks blog](https://fireworks.ai/blog/agent-execution-tax-browser-agent-benchmark)
- **Playwright auto-waiting (docs):** before an action, Playwright waits until the element resolves to exactly one node and is visible, stable (same bounding box across animation frames), enabled and receiving events. Web-first assertions auto-retry. This replaces fixed sleeps. — [Playwright actionability docs](https://playwright.dev/docs/actionability)

### Inferences
- Concrete moves for this executor:
  - Use one planning LLM call that emits a full action list with expected postconditions, then execute deterministically.
  - Call the LLM again only when a postcondition fails, which is the UFO2/OSWorld-Human action-grouping lesson.
  - Use structured outputs (JSON schema) to remove parse retries, the Fireworks finding.
  - Keep a fixed short history window.
  - Use Playwright locators and `expect` instead of `sleep`.
  - Prefetch LLM work, such as generating cell values, before touching the UI.
- With a 40–45 s browser-operation floor in Notte's setup, page loads and waits matter once LLM calls are minimized. Block heavy third-party resources and reuse an already-open CDP session.

### Gaps
- I found no measured study of truly parallel or speculative UI actions executed concurrently. UFO2's "speculative" mode means batching several actions per call.
- I found no per-step breakdown for Anthropic or OpenAI hosted CUA models specifically.

## 5. Programming by demonstration / learning from demonstrations

### Takeaway
One demonstration is enough to help a lot. Recent work compiles a single demo into deterministic, locally replayed workflows, with claimed speedups around 10x over frontier CUA agents. The measured evidence is still thin: pilot experiments and offline accuracy.

### Cited Findings
- **GPA: Learning GUI Process Automation from Demonstrations (Apr 2026):** vision-based RPA that replays from a single demo, using Sequential Monte Carlo localization for rescaling and detection uncertainty plus "readiness calibration". It runs fully local. In a pilot it was about 10x faster than Gemini 3 Pro with CUA tools on long-horizon tasks, with higher success (no figures in the abstract). — [arXiv 2604.01676](https://arxiv.org/abs/2604.01676)
- **Instruction Agent (Sep 2025, Microsoft):** extracts step-by-step instructions from one expert demonstration and executes them. It is training-free, and demos can be wrapped as reusable tools. — [arXiv 2509.07098](https://arxiv.org/html/2509.07098v1)
- **Cybernaut (Aug 2025, Amazon):** converts single demonstrations into robust steps for consistent web automation, built on Browser-Use. — [arXiv 2508.16688](https://arxiv.org/html/2508.16688v1)
- **LearnAct (Apr 2025, mobile, measured offline):** one demonstration raised Gemini-1.5-Pro accuracy from 19.3% to 51.7%. — [arXiv 2504.13805](https://arxiv.org/abs/2504.13805v1)
- **AgentRR (May 2025):** lists user-recorded demonstrations as one source of experience, with low-level replay and a high-level fallback. — [arXiv 2505.17716](https://arxiv.org/html/2505.17716)
- **AWM (2024):** turns trajectories into reusable workflows, effectively standard operating procedures (SOPs) with variable slots. — [arXiv 2409.07429](https://arxiv.org/abs/2409.07429)

### Inferences
- A practical hackathon pattern:
  1. Record a demo as CDP events and AppleScript calls.
  2. Have the LLM generalize it once into a parameterized script with semantic selectors and postcondition checks.
  3. Replay deterministically.
  4. On a failed check, ask the LLM to repair only that step against the live DOM, then write the fix back.

  This combines GPA/workflow-use replay, AgentRR checks and Stagehand cache-miss healing.

### Gaps
- I did not read the full papers of Instruction Agent, Cybernaut, GPA or ShowUI-Aloha (arXiv 2601.07181) for detailed success, latency or LLM-call numbers.
- The 10x figure in GPA is a pilot claim from the abstract.
