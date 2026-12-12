# Forecasting which known workflow a user has started (early, rarely wrong)

Research note, 2026-12-12. Not committed. Scope: the partner already has the workflows; we must
recognise, in real time, which one the user has started, offer it as early as possible with very
few false offers, and hand the recognised workflow (with its parameters, e.g. the sheet row) to
the CUA agent (`executor/cua_lane.py`).

## TL;DR

- This is **early classification of an unsegmented event stream against known templates**, not
  discovery. The literature that fits best is (a) online conformance checking with prefix
  alignments from process mining, (b) sequential hypothesis testing (SPRT and its deep variants)
  for "fire now or wait", and (c) conformal or calibrated abstention to cap the false-offer rate.
  LLM/VLM proactive agents (GUM/GUMBO, PIRA-Bench, ProAgentBench) are the right **slow line**,
  not the fast one: they are slow, and the benchmarks show they over-suggest on noise.
- Our current recall rule (`brain/mining.py::match_prefix`, exact match of the last 2-3 tokens,
  tie means quiet) is a zero-tolerance automaton. It is precise but brittle: a single swapped or
  late-stamped event (today's Excel copy bug) breaks it, and it depends on `sessionize` cutting
  sessions in the right place.
- Proposed: a **fast line** that keeps several partial-match hypotheses per known workflow
  (no hard session cuts), scores each with a tolerant alignment cost plus a background ("none")
  model, and fires on a Wald/SPRT threshold set from a target false-offer rate. A **slow line**
  (existing `brain/skills.py::pick_skill`, which already has a "none" option) is called only in the
  grey zone and can confirm or veto. The offer is gated on the parameters being bound (we know
  the row), which is itself a strong precision filter.
- Measure on replayed sessions with jitter/reorder/drop perturbations: earliness vs precision
  curves, false offers per hour of non-workflow activity, slow-line call rate.

## 1. Ranked shortlist

Ranked by fit for us today: no training data, a handful of known workflows, events with
timing noise, hackathon time budget.

| # | Approach | Inputs | Earliness | False-positive control | Latency | Training data | Use with our signals |
|---|---|---|---|---|---|---|---|
| 1 | **Tolerant prefix alignment against known workflow models** (online conformance checking, prefix-alignments; CEP-style partial matches) | Event tokens + the workflow's step list (or a model with optional steps) | Every event; fires as soon as the score clears the threshold | Alignment cost threshold + margin over the second-best workflow; time window (CEP `WITHIN`) expires stale partial matches | Sub-ms per event for a few workflows | None (models from partner definitions or 2-3 demos) | Our `event_token` strings are the alphabet; insert/skip/transposition costs absorb missed polls and swapped stamps; run in `brain/gate.py` each tick |
| 2 | **Sequential probability ratio test (SPRT) with a background model** (Wald; SPRT-TANDEM; FIRMBOUND for deadlines) | Per-event likelihood of each workflow vs "none" | Optimal expected delay for a given error rate | Thresholds set directly from the target false-alarm rate α and miss rate β (A ≈ log((1-β)/α)) | Constant per event | None for a hand-set version (likelihoods from #1's costs); learnable later | Turns #1's alignment costs into log-likelihood ratios; a "none" model of ordinary Excel/Chrome activity is what keeps false offers down |
| 3 | **Calibrated / conformal abstention** (conformal predictive process monitoring; conformal LLM cascades) | Scores from #1/#2 + a labelled calibration set (replayed sessions) | Same as the scorer | Conformal set: one workflow means fire, several means ask the slow line, only "none" means stay quiet; per-prefix-length calibration gives a guaranteed error rate | Negligible | A few dozen labelled replays (we can record them) | Calibrate per workflow on `brain/tests/fixtures/*.jsonl` + new recordings |
| 4 | **Learned prefix classifier** (predictive process monitoring: next-activity / outcome from a prefix; LSTM, Transformer, small LM, SNAP; RAG-LLM) | Labelled traces | Per event | Softmax threshold, best with #3 | ms (small model) to s (LLM) | Hundreds+ of traces; note an argmax-frequency baseline is often competitive | Later, once the partner's logs exist; not for the demo |
| 5 | **Learned halting policy** (EARLIEST, Stop&Hop, PPO "wait or stop", RL "Alert" trigger) | Labelled sequences | Learned earliness/accuracy trade-off (λ) | Penalty term in the reward, not a guarantee | ms | Yes | Later; #2 gives the same "stop or wait" decision without training |
| 6 | **LLM/VLM proactive agent as verifier** (GUM propositions with confidence + GUMBO utility trigger; PIRA-Bench noise rejection; ProAgentBench when/how split; Act2Intention; next-action prediction from HCI) | Screenshot or AX snapshot + recent events + workflow cards | Slow (1-5 s) | Constrained choice that includes "none"; confidence ≥ threshold; utility rule (benefit vs interruption cost) | 1-5 s per call | None (prompted) | The slow line: called only when #1-#3 are unsure; reuses `pick_skill` |
| 7 | **LLM cascades with deferral / early abstention** | Small model confidence | n/a | Deferral thresholds, learned or conformal | Small: fast; large: only on deferral | Calibration set | The control logic for fast→slow escalation (we use rules instead of a small model) |
| 8 | **Task mining / robotic process mining** (Leno, Dumas et al.; segmentation of unsegmented UI logs) | Raw UI logs | Offline | n/a | Offline | Logs | Builds the workflow models and the "none" background from recordings; our `prefixspan` discovery stays for unknown workflows |
| 9 | **UI state representation** (Screen2Vec, Screen2AX for macOS, A11y-Compressor) | AX tree / screenshot | n/a | n/a | ms (AX) to s (vision) | Pretrained | Make tokens from native-app AX (role + label + sheet/column), Screen2AX only where AX is poor |
| 10 | **Plan / goal recognition** (HMMs, cascading HMMs, goal recognition as planning) | Observations + plan library | Per event | Posterior over goals | ms (HMM) | Plan library | Same idea as #1+#2 in a probabilistic form; a profile-HMM per workflow is a clean way to implement both |

A warning from the early-classification literature that matters most for us: Wu, Der and Keogh
show that early classifiers evaluated on pre-segmented data look near perfect and then
produce many false positives on a live stream, because most prefixes in a stream never become
the pattern. **We must model "none" explicitly and evaluate on unsegmented recordings that
include ordinary non-workflow activity.** PIRA-Bench's pure-noise trajectories make the same
point for VLM agents.

### What the last 30 days added (last30days run, Nov 12 to Dec 12, 2026)

The community side (Reddit r/AI_Agents, r/LangChain, HN, dev.to) had nothing on early workflow
recognition. The threads were about agents failing at the last step of multi-step tasks and about
treating tool output as untrusted. Both support keeping the human approval gate and verifying in
code (we already do). The useful recent items were arXiv papers:

- **SERUM** pulls finite-state behavioural models out of raw screen activity. It is the closest
  recent work to "build the workflow automaton" for the fast line: https://arxiv.org/abs/2607.29181
- **PIPA** decides *whether* to help from a compact per-user interaction profile. This fits a
  per-user threshold or mute policy on top of our fire rule: https://arxiv.org/abs/2612.08826
- **FETERS** does few-shot early classification, which is relevant if we later learn thresholds from
  a handful of labelled replays: https://arxiv.org/abs/2608.16385
- **COMPASS** is multimodal early classification that decides when to stop and which modality
  branch to trust at a given prefix. It is the same question as "DOM vs AX vs clipboard evidence":
  https://arxiv.org/abs/2611.27065
- Renault et al. on ECTS under **non-stationary costs and environments**, for when the cost of a
  false offer changes (for example after a "Not now"): https://arxiv.org/abs/2602.00918,
  https://arxiv.org/abs/2608.20044
- PPM in 2026: a foundation-model comparison (https://arxiv.org/abs/2607.27797), online continual
  next-activity prediction under drift (https://arxiv.org/abs/2604.00653), and a conformance-aware
  loss that penalises predictions breaking the process model (https://arxiv.org/abs/2606.14283).
  All of these need training logs, so they come later.

Coverage note: the YouTube, TikTok and Instagram sources failed in this run, so silence there means nothing.

### What industry runs for the same problem

"Spot a known pattern early in a live stream of symbols, with a fixed false-alarm budget" is a
solved problem in several industries. They converge on the same maths: **a model per known
pattern, a background ("filler", "null") model, a log-likelihood ratio between them, and a
threshold tuned to false alarms per hour**.

| Industry | Algorithm | What maps to us |
|---|---|---|
| **Speech: wake words and keyword spotting** (Alexa, Google Assistant; HMM era and today) | Keyword HMM vs a *filler/garbage* HMM trained on non-keyword speech; the log-likelihood ratio decides (Rose & Paul 1990). Metric: **false accepts per hour at a fixed false-reject rate** (often 1 FA/h), on a negative-only stream. Google patents raise or lower the threshold online from the observed false accepts. | Closest analogy. Workflow = keyword, ordinary Excel/Chrome use = filler, "Not now" clicks = observed false accepts, so the threshold can adapt the same way |
| **Bioinformatics: HMMER / BLAST** | **Profile HMM** (match / insert / delete states per position), Forward algorithm, **log-odds bit score vs a null model**, local alignment (= probabilistic Smith-Waterman), E-values; a very cheap prefilter (MSV) before the full score | Each workflow is a profile: steps are match states, unrelated events are inserts, skipped steps are deletes. Local alignment means "the workflow may start at any event", so no session cutting is needed |
| **Stream processing: Flink CEP, Esper, SQL `MATCH_RECOGNIZE`** (Flink, Oracle, Snowflake) | NFA over the stream with **partial matches**, `within(time)` windows, timeout handlers for expired partial matches | The engineering pattern for keeping open hypotheses and expiring them. Matching is exact (no scores), which is why it is brittle like our `match_prefix` |
| **Quality control, fraud, intrusion detection** | **CUSUM** (Page 1954) and **SPRT** (Wald): S_t = max(0, S_{t-1} + llr_t), alarm when S_t > h. Tuned by the average run length to a false alarm | The detector on top of the per-event log-likelihood ratio. Resetting at 0 means "nothing has started yet", so the stream needs no segmentation |
| **Streaming decoders (speech, handwriting)** | Online / fixed-lag Viterbi with latency bounds | How to commit to "this is workflow w at step k" without waiting for the end |
| **Task-mining vendors (UiPath, Power Automate)** | Offline clustering of recorded steps by time and screen, then frequent sequences | Discovery, not live forecasting. Matches our `prefixspan` path, not the recall path |
| **Recommenders / app prediction** (Markov chains, GRU4Rec, SASRec, contextual GRU) | Next-item or next-app prediction from the session | Needs a lot of logged data. Useful later as a learned replacement for the hand-set emission probabilities |

**What this gives us:** a "profile-HMM keyword spotter" for workflows. This is the fast line of §3,
written as the standard algorithm:

1. **Emission score** of event token x for workflow step j: `e_j(x) = log P(x | step j) − log P0(x)`.
   P0 is the background token frequency from non-workflow recordings. Rare, specific tokens (a
   copy from the *Name* column, a paste into the site's search box) score high; common ones
   (focus, scroll) score about 0.
2. **Local alignment recursion** per workflow, updated on each event (Smith-Waterman with
   affine-free costs; the Viterbi version of a local profile HMM):
   `H_t[j] = max(0, H_{t-1}[j-1] + e_j(x_t), H_{t-1}[j] − c_ins, H_t[j-1] − c_del(j))`.
   Here c_ins is the cost of an unrelated event in between, and c_del(j) is the cost of skipping
   step j (small if optional). An adjacent swap inside the jitter window gets one extra case at
   cost c_swap. The workflow score is `S_t(w) = max_j H_t[j]`, and the argmax j is "how far the
   user got". The `max(0, …)` is the CUSUM reset: the workflow may begin at any event.
3. **Posterior across workflows plus none**: `P(w | x) = π_w e^{S(w)} / (π_0 + Σ_v π_v e^{S(v)})`.
   Fire when `S(w) ≥ h_w`, `P(w|x) ≥ p_min`, and the row parameter is bound. Grey zone
   `h_low ≤ S < h_w` goes to the slow line.
4. **Threshold, wake-word style**: replay negative recordings and pick h_w for **≤ 1 false offer
   per hour**, then read the earliness on positive recordings at that h_w. Wald gives a starting
   value `h ≈ log((1−β)/α)`. Online, raise h_w when "Not now" clicks for w exceed the budget
   (as in the hotword threshold-tuning patents).
5. **Cost:** O(steps) per event per workflow. With 5-10 workflows of under 20 steps, that is
   microseconds in plain Python. If the workflow list grows to hundreds, add a cheap prefilter
   (HMMER's MSV idea: only score workflows whose rare tokens appeared recently).

Sources for this subsection:
- Wake-word metrics, streaming evaluation and threshold tuning: https://arxiv.org/abs/2610.01182 , https://arxiv.org/abs/2011.12941 , https://arxiv.org/abs/1703.05390 , Google "Automatic hotword threshold tuning" https://patents.google.com/patent/US12277928 , Amazon "Stochastic modeling of user interactions with a detection system" https://patents.google.com/patent/US9899021
- Keyword HMM vs filler / background model (Rose & Paul lineage): https://patents.google.com/patent/US5199077 , https://www.isca-archive.org/eurospeech_2003/heracleous03b_eurospeech.pdf , utterance verification review https://www.eecs.yorku.ca/course_archive/2007-08/W/6328/Reading/Rahim_UV.pdf
- HMMER profile HMMs, null model, local alignment, MSV filter: https://www.janelia.org/node/44217 , https://academic.oup.com/nar/article/39/suppl_2/W29/2506858 , https://pmc.ncbi.nlm.nih.gov/articles/3197634
- Flink CEP (partial matches, `within`, timeouts): https://nightlies.apache.org/flink/flink-docs-stable/docs/libs/cep , partial-match growth issue https://issues.apache.org/jira/browse/FLINK-33538
- CUSUM and average run length: https://en.wikipedia.org/wiki/CUSUM , https://arxiv.org/abs/2104.02734
- Online Viterbi under latency constraints: https://arxiv.org/abs/1810.07301
- Task-mining vendors: UiPath https://docs.uipath.com/task-mining/docs/unassisted-task-mining-analysis-guide , Power Automate https://learn.microsoft.com/power-automate/task-mining-overview
- Sequential recommenders: SASRec https://arxiv.org/abs/1808.09781 , session-based evaluation https://arxiv.org/abs/1803.09587

## 2. What each of our signals is good for

| Signal | Where now | Role in forecasting |
|---|---|---|
| Hotkeys (Cmd+C/V, Enter, Tab) | `Observation.key`, `key_command` | Strong step anchors, cheap, exact timing (from the event tap, not polling). Cmd+C in Excel is the strongest "workflow starts" cue in our demo |
| Clicks with AX/DOM role + label | `target`, `data-testid` | The token alphabet (`app_class|kind|role:label`); DOM testids are stable, AX labels need masking (already in `_mask_label`) |
| Native-app accessibility tree (Excel) | `sensor/excel.py` polling, ~400 ms | Gives sheet, column header of the selected cell and the row: this binds the workflow's parameters. Polling is the source of the ordering errors seen today |
| Clipboard with source row | `copy` obs + `clip_hash` + `record_ref` | The most discriminative evidence: a copy from column *Name* of row *r* followed by a paste into the site's search box links two apps and binds `row = r`. Treat a matched copy→paste pair as one high-weight step |
| Page DOM | browser enricher (`click`, `text_commit`, `submit`, `outcome`) | Exact, timely; `outcome` events confirm the workflow finished (useful for labels and for "already done" rows) |
| Slow LLM/VLM | `pick_skill` (Decisions API) | Grey-zone verification only; sees workflow cards (`when_to_use`, `not_for`), the last N tokens, and a compact AX/DOM snapshot; may answer "none" |

Timing: the sensor has two clocks in effect, exact (DOM events, key taps) and polled
(Excel ~400 ms, AppleScript reads ~450 ms). Today's fixes re-stamp late Excel copies. The
forecaster should not depend on perfect order at all: treat events within a jitter window
(≈1 s, or the observation's known uncertainty) as unordered, and let alignment allow a
transposition at low cost.

## 3. Design: a fast line and a slow line

```
sensor events ──► tokens (event_token, unchanged)
                     │
            ┌────────▼─────────────────────────────┐
            │ FAST LINE  brain/forecast.py (new)   │  every event, < 1 ms
            │  per workflow w: partial matches      │
            │   (start anywhere, expire after T_w)  │
            │  score = log LR(w vs none)            │
            │   from alignment cost (ins/skip/swap) │
            │  params bound? (row from copy/AX)     │
            └───────┬──────────────┬───────────────┘
        LLR ≥ A_w,  │              │ B < LLR < A_w, or top-2 margin small,
        margin ok,  │              │ or params unbound but strong evidence
        params bound│              ▼
                    │     SLOW LINE  pick_skill (async, cached per key)
                    │      input: workflow cards + last N tokens
                    │             + compact AX/DOM of focused window
                    │      output: workflow id | none, confidence
                    │      confirm (≥0.6) → fire; none → veto (mute key)
                    ▼
         Watcher.tick → Decision("offer", reason="forecast", ...)
                    │  user approves rows in the pet
                    ▼
         RunPlan(sop, records, drafts) + progress of the current row
                    ▼
         CuaRun (executor/cua_lane.py)
```

Fast line details (all deterministic, no training):

1. **Workflow model** (full design in `workflow-templates.md`). Each known workflow is its step-token list from `Sop.subgoals` (or the
   existing `trigger_prefix`), with steps marked optional where the partner says so and with
   parameter slots (`ValueRef`) for row/field. A profile-HMM or weighted automaton is the clean
   form; a small edit-distance aligner with costs is enough for the hackathon.
2. **Partial matches, not sessions.** Keep a set of open hypotheses (workflow, position, bound
   params, start time, cost). A new one may start on any event that matches a workflow's first
   one or two steps; each expires after that workflow's time window (CEP `WITHIN`). This removes
   the dependency on `sessionize` cutting at the right place, which is what broke today.
3. **Score.** For each hypothesis, log-likelihood ratio = Σ over events of (log P(event | next
   expected step) − log P(event | background)). Background = token frequencies of ordinary
   activity (recorded non-workflow minutes). Costs: match ≈ +LLR of the token, skip of an
   optional step small, skip of a required step large, insert of an unrelated token small
   (people interleave), adjacent transposition within the jitter window small.
4. **Fire rule.** Fire when LLR ≥ A_w (Wald threshold from target false-offer rate), the margin
   over the next-best workflow is ≥ m, and the parameters are bound (we know which row). Stay
   quiet when LLR ≤ B. In between, ask the slow line. Tune A_w per workflow on replays (§4) and,
   once we have a calibration set, replace it with a conformal threshold per prefix length.
5. **Utility.** Optional GUMBO-style check: fire only if P(w) · benefit(w) > (1 − P(w)) ·
   interruption cost, where benefit grows with remaining rows (`eligible(...)` count) and steps.

Slow line details:

- Called only in the grey zone, asynchronously (the `background_tiebreak` pool already exists in
  `Watcher`), cached per (candidate set, last k tokens), at most once per hypothesis.
- Constrained output: one of the candidate workflow ids or "none", with confidence; "none" or
  low confidence vetoes and suppresses that hypothesis for a while. It may also return the row it
  thinks is being worked on, which we check against the bound parameter.
- Last resort, not first: a VLM screenshot call only when AX/DOM give too little (e.g. an app
  with a poor AX tree; Screen2AX is the reference for that gap on macOS).

Hand-over to the CUA agent:

- Offer when the fast line fires (or the slow line confirms). The pet's approval remains the
  human gate, so a false forecast costs an interruption, never an unwanted action.
- The `RunPlan` gets the recognised `sop`, the approved `records`, and the bound parameters. New:
  pass how far the user got on the **current** row (the hypothesis position), so the CUA agent can
  finish that row from step k instead of redoing it, then do the remaining rows. `cua_lane.py`
  already verifies each row against the sheet's Status, which also gives us ground-truth labels
  for later calibration.

Mapping onto modules:

| Module | Change (proposal only) |
|---|---|
| `sensor/observer.py` | Optionally emit `seen_ts` next to `ts` (or a ±uncertainty) for polled events, so the matcher knows which events may be out of order |
| `brain/mining.py` | `event_token` unchanged; `match_prefix` stays as the exact fallback |
| `brain/forecast.py` (new) | Hypotheses, alignment scoring, background model, thresholds; pure functions, easy to replay |
| `brain/gate.py` | `Watcher._recall` asks the forecaster instead of exact prefix matching; `_break_tie` becomes the grey-zone slow-line call; discovery (`_discover`) unchanged for unknown workflows |
| `brain/skills.py` | `pick_skill` gets the compact AX/DOM snapshot and returns row too |
| `brain/schema.py` / `executor/cua_lane.py` | `RunPlan` carries the current row's reached step so the agent resumes it |

## 3b. Users who wander off (ADHD, interleaving, long detours)

The user may start a workflow, go explore something else for seconds or half an hour, and come
back, or not. Exact matching with a session gap (today: `SESSION_GAP_MS = 30 s`) loses the thread.
A plain time window does too (CEP `within`). This changes the design in three ways: hypotheses
*pause* instead of expiring, time away is *free*, and leaving and coming back are the **best
moments to be proactive**, not the worst.

**1. Suspend, don't expire.** Each hypothesis (workflow × object, e.g. message-lead × row 5)
has a lifecycle:

| State | Enter when | Scoring |
|---|---|---|
| active | its events arrive | normal recursion |
| suspended | user leaves the workflow's apps or objects (focus to another app or tab, other row) | frozen: no insert costs while away |
| resumed | a resume cue: same row selected again, the profile tab focused again, clipboard still holds the copied value | continues from the step reached; checkpoints re-checked, because the world may have changed |
| stale | wall-clock limit (hours), or the object's state shows it was finished or abandoned (Status changed) | dropped |

- `max_gap_s` counts only **in-context** time.
- Events outside the workflow's context cost 0 (another thread).
- Only events *on the same object* that contradict the workflow are penalised.

The sensor only sees allowlisted apps, so "left scope" shows up as missing events. A privacy-safe
`focus_out_of_scope` event (no app name) would make suspension explicit.

**2. Three proactive moments, all at breakpoints.** Interruptions at coarse task breakpoints cost
far less than mid-task (Iqbal & Bailey; the OASIS framework). A task switch *is* a coarse breakpoint.

| Moment | Trigger | What the pet does |
|---|---|---|
| **Leaving** | a hypothesis above the lower threshold is suspended mid-way | Ambient, non-modal hint: "I can finish row 5 and the 7 other rows while you're away". No focus steal, no sound; fades if ignored. Here the detour becomes the time the work gets done: cua-driver works through background input on the two windows. Irreversible sends wait as drafts for review |
| **Returning** | resume cue for a suspended hypothesis | **Resume card**: "You were at step 3 of 5 for Jan Weber: name copied, profile open", plus "finish the rest?". A cue shown at the moment of resumption shortens the time to get back into the task (Altmann & Trafton's memory-for-goals work). It helps even when the user declines delegation |
| **Stalling** | in context, no progress for N s | gentle nudge with the next step |

Never at fine breakpoints (mid-typing a message).

**3. Two offer tiers, two thresholds.** An *ambient hint* is cheap (glanceable, ignorable), so it
fires at a lower score. An *explicit offer* (card that asks for a decision) keeps the strict
threshold. In the utility rule `P(w)·benefit > (1−P(w))·cost`, the cost depends on tier and moment:
low for an ambient hint at a breakpoint, high for a card mid-flow. This makes the pet *more*
proactive for this user without adding distraction.

**4. Open loops as external memory.** Keep the suspended hypotheses as a short list ("2 unfinished:
message Jan Weber, step 3/5; post idea #4, draft started"), shown in the pet on demand and on
return. For a user whose working memory gets hijacked by detours, this list may be worth as much as
the automation.

**5. Pause vs abandon.** Decide on return, not on leaving:
- signals: time away, whether the clipboard still holds the copied value, whether the object's
  state changed;
- when unsure, ask the slow line once ("is the user resuming message-lead for row 5?").

Evaluation additions:
- Replay with injected detours (off-scope gaps of 10 s to 20 min, another workflow interleaved).
- Measure:
  - hypothesis survival across detours;
  - resume detection accuracy;
  - share of offers at breakpoints vs mid-step;
  - false hints during detours;
  - rows finished while the user was away.

Sources:
- Iqbal & Bailey, interruptions at task breakpoints and OASIS: https://www.microsoft.com/en-us/research/?p=161181 , https://ideals.illinois.edu/items/83111
- Iqbal & Horvitz, *Disruption and Recovery of Computing Tasks* (CHI 2007): https://www.erichorvitz.com/CHI_2007_Iqbal_Horvitz.pdf
- Altmann & Trafton, cues before an interruption reduce the resumption lag: https://escholarship.org/content/qt18b4r661/qt18b4r661.pdf
- Mark et al., *No task left behind* (interrupted work and working spheres): https://www.academia.edu/1000055/No_task_left_behind
- Tracking task context to support resumption: https://www.academia.edu/43753757/Tracking_Task_Context_to_Support_Resumption
- Intelligent notification systems survey: https://arxiv.org/abs/1711.10171

These are general interruption studies, not ADHD-specific trials. The ADHD fit is our inference,
and it should be checked with the target users.

## 3c. What each line senses, and how the two learn from each other

### What each line takes in

Both lines read the same sensor output; they differ in *form* and *cadence*.

| | Fast line | Slow line |
|---|---|---|
| Cadence | every observation (event-driven), plus the brain's 4 Hz `tick` for timeouts and checkpoints | on demand only: grey zone, tie, resume or abandon question; at most one call per hypothesis per question; hourly budget |
| Events | `Observation` stream turned into tokens (`event_token`) at three back-off levels; `key` for hotkeys; `clip_hash` + `record_ref` for copy/paste data flow; `outcome` for verified results | The same events rendered as a short readable step list ("copied Name of row 5 in Excel, pasted into search on the site"), last N steps only |
| State | Checkpoint predicates evaluated in code on `SourceSnapshot` (sheet rows, Status), URL, focused app; `focus` and the proposed `focus_out_of_scope` for suspend and resume | A compact accessibility/DOM summary of the focused window (A11y-Compressor style: roles, labels, the selected cell's column and row), the sheet row with values masked |
| Vision | never | screenshot only as a last resort, when AX/DOM say too little (Screen2AX-style gap) |
| Knowledge | compiled workflow automata, emission tables, background model, thresholds, verdict cache | workflow cards (`name`, `when_to_use`, `not_for`, step list), GUM-style propositions about this user |
| From the other line | verdicts, cache entries, new anchors, priors | the fast line's top-k hypotheses with scores, the step reached, the evidence that drove each score and the exact question to answer |
| Output | per hypothesis: score, posterior, step reached, bound row, state (active, suspended, resumed, stale) | one of the candidate ids or "none", confidence, the row it believes, one-line reason |
| Latency | well under 1 ms per event | 1 to 5 s, asynchronous: never blocks the fast line |

The slow line is asked a **narrow question by the fast line** ("A or B or none, given this
evidence?") rather than "what is the user doing?". That makes it cheaper, faster and more
accurate, and it is how SOFAI's metacognitive module and SwiftSage route between their two
systems.

### Coexisting: one shared memory, two writers

Talker-Reasoner's pattern fits: both lines read and write a **shared memory (blackboard)**, and the
fast line never waits for the slow one. It keeps scoring and uses the slow verdict when it lands
(possibly a little late).

Shared memory holds:
1. **Hypotheses table**: workflow × object, score, step reached, state, bound parameters.
2. **Workflow templates**: trees, signatures, weights, checkpoints.
3. **Background model**: token frequencies of ordinary use.
4. **Verdict cache**: past slow-line answers, keyed by a *structured* context key (candidate set +
   last k L2 signatures + current checkpoint), not by embedding similarity. Plain embedding caches
   confuse "check email" with "send email".
5. **Thresholds per workflow and tier**, and **priors** per workflow by context (time of day, app).
6. **User model**: confidence-weighted propositions (GUM) such as "messages leads in the morning",
   "usually reviews drafts before send".
7. **Open loops**: suspended hypotheses (for the pet's list and resume cards).

### Sharing learning so decisions get faster over time

The goal is that the slow line is needed less every week. This is SOFAI's "S2 solutions improve S1"
and Cache & Distil's "neural caching": the cheap model gradually handles what the expensive one used
to answer.

| Loop | What flows | Effect on speed |
|---|---|---|
| 1. Verdict cache (slow → fast) | Each slow answer stored under its structured key | The same situation next time is decided by the fast line at once, with no LLM call |
| 2. Weight distillation (slow → fast) | Confirmed and vetoed matches become labels; update the emission counts (Dirichlet / count smoothing) and the per-step weights | Discriminative steps gain weight, so the score crosses the threshold **earlier** |
| 3. New anchors and variants (slow → templates) | When the slow line confirms a match that paid high insert or skip costs, propose an optional step or an `XOR` variant; re-run the distinguishability check | Fewer grey-zone cases; confusable pairs get a separating anchor |
| 4. Outcome labels (user and CUA → both) | Accept, "Not now", "Never", CUA verified (`Status = Sent`), user finished it themselves | Ground truth for thresholds (wake-word style: raise on false offers, lower on misses), for conformal calibration, and as new recordings for templates (`hmmbuild` again) |
| 5. Priors and user model (slow → fast) | Propositions turned into priors π_w by context | The right workflow starts with a head start, so it needs fewer events |
| 6. Escalation policy (fast meta-level) | Which grey-zone cases the slow line actually flipped | Call the slow line only where it changes the decision (Cache & Distil: margin sampling works best); the call rate drops |
| 7. Speculative pre-fetch (fast → slow, fast → CUA) | When a hypothesis is rising through the grey zone, ask the slow line early and pre-draft the CUA plan (rows, messages) | The answer and the plan are ready **at the breakpoint**, so the hint or card appears instantly and the hand-over has no wait |

Guardrails:
- Distilled updates are small and reversible (counts with a cap, versioned templates).
- Template changes from the slow line are proposals, applied after a replay check or the user's OK.
- Every learned item is logged to Langfuse, so a bad lesson can be traced and undone.

Metrics to add: slow-line calls per hour over time (should fall), cache hit rate, how many
workflow-steps earlier the offer fires after N days, flip rate of slow verdicts.

Sources:
- SOFAI, *Thinking Fast and Slow in AI: the Role of Metacognition*: https://arxiv.org/abs/2110.01834 ; *Fast, slow, and metacognitive thinking in AI* (npj AI 2025): https://ora.ox.ac.uk/objects/uuid:45d74e0d-e172-4822-abd9-4b9f03adc357 ; IBM summary: https://www.ibm.com/think/news/can-ai-second-guess-itself
- Talker-Reasoner (shared memory, belief state, fast line never waits): https://arxiv.org/abs/2410.08328
- SwiftSage (small fast model, LLM only when needed): https://arxiv.org/abs/2305.17390
- Cache & Distil, neural caching with online distillation: https://arxiv.org/abs/2310.13561 ; OCaTS: https://arxiv.org/abs/2310.13395
- Active distillation on a budget (M-RARU): https://arxiv.org/abs/2511.11574 ; ELAD: https://arxiv.org/abs/2402.13098
- Semantic and plan caching and their failure modes: https://arxiv.org/abs/2411.05276 , https://arxiv.org/abs/2506.14852 , https://arxiv.org/abs/2602.18922 , https://arxiv.org/abs/2403.02694 , https://arxiv.org/abs/2601.16286
- A11y-Compressor (compact accessibility trees for agents): https://aclanthology.org/2026.acl-srw.50.pdf ; Screen2AX: https://arxiv.org/abs/2507.16704
- GUM user propositions: https://arxiv.org/abs/2505.10831

## 4. Evaluation plan

Data:
- Replays: `brain/tests/fixtures/*.jsonl` (two-leads, noisy, fresh-sheet-reordered), plus new
  recordings from the Langfuse `capture-stream` traces (`brain/capture_trace.py`) of the live
  runs, each labelled with workflow id, row, start and end event.
- Negatives: recordings of ordinary use of the same apps with no workflow (browsing the site,
  editing the sheet). Without these, false-offer numbers are meaningless (Keogh's critique).
- Perturbations applied to every replay: shift polled events by 0-2 s, swap events within 1 s,
  drop 5-10% of polled events, interleave another workflow or noise, stamp the copy late (today's
  bug). Report each metric clean vs perturbed.

Metrics (per threshold setting):
- **Precision at fire** (offers that name the right workflow and row) and **false offers per hour**
  of negative recordings. Target: < 1 false offer per hour.
- **Earliness**: fraction of the workflow's steps seen when the offer fires (lower is better), and
  seconds before the user would have finished the first row.
- **Recall**: workflows started and offered before they end.
- **Earliness-precision curve** by sweeping A (and the margin), the standard ECTS trade-off plot;
  pick the operating point at the knee under the false-offer budget. A harmonic mean of
  (1 − earliness) and accuracy is the usual single number.
- **Slow line**: call rate per hour, latency, how often it flips a fast decision, accuracy of its
  vetoes; cost per hour.
- **Hand-over**: fraction of fired offers that CUA completes with Status = Sent (from
  `cua_lane` reports), so we see whether early offers hurt execution.

How: an offline runner that feeds a JSONL replay through `Watcher.ingest/tick` with the event
clock (not wall time) and logs every decision, then a script that computes the metrics and plots
the curve. Score the same replays in Langfuse as dataset runs so the team sees them next to traces.

## 5. The 3 smallest next steps

1. **Replay harness with perturbations, on the current gate** (no product change): feed the
   fixture JSONL files through `Watcher` with event time, add jitter/swap/drop/late-copy
   perturbations, print when it fired and whether it was right. This gives the baseline
   earliness/precision and shows how brittle exact `match_prefix` is.
2. **Tolerant scorer behind the same interface**: `brain/forecast.py` with per-workflow
   alignment cost (insert/skip/transposition) converted to a log-likelihood ratio against a token
   frequency background, fire threshold plus margin plus "row bound". Swap it into
   `Watcher._recall`; keep exact matching as a fallback flag. Tune the threshold on step 1's
   replays.
3. **Grey-zone slow line**: route scores between the two thresholds (and small top-2 margins) to
   the existing async `pick_skill` with "none", add a compact AX/DOM snapshot and the clipboard row
   to its input, treat "none" as a veto. Count its calls and flips in the step 1 harness.

## Sources

Early classification and sequential testing
- Renault, Bondu, Cornuéjols, *Early Classification of Time Series: A Survey and Benchmark* (2024): https://arxiv.org/abs/2406.18332
- Gupta et al., *Approaches and Applications of Early Classification of Time Series: A Review* (2020): https://arxiv.org/abs/2005.02595
- Wu, Der, Keogh, *When is Early Classification of Time Series Meaningful?*: https://arxiv.org/abs/2102.11487
- Hartvigsen et al., EARLIEST, adaptive-halting policy (KDD 2019): https://web.cs.wpi.edu/~xkong/publications/papers/kdd19.pdf
- Stop&Hop, early classification of irregular time series (CIKM 2022): https://arxiv.org/abs/2208.09795
- Cao, Utke, Klabjan, *A Policy for Early Sequence Classification* (2023): https://arxiv.org/abs/2304.03463
- Ebihara et al., SPRT-TANDEM: https://arxiv.org/abs/2006.05587 ; MSPRT-TANDEM: https://arxiv.org/abs/2105.13636 ; FIRMBOUND (ICLR 2025): https://arxiv.org/abs/2501.18059

Predictive process monitoring and online conformance
- van Zelst et al., *Online conformance checking: relating event streams to process models using prefix-alignments*: https://doi.org/10.1007/s41060-017-0078-6
- Schuster, Kolhof, *Scalable Online Conformance Checking Using Incremental Prefix-Alignment Computation*: https://arxiv.org/abs/2101.00958
- Zaman, Hassani, van Dongen, memory-efficient online conformance: https://arxiv.org/abs/2112.13640
- Shoush, Dumas, conformal prescriptive process monitoring: https://arxiv.org/abs/2212.03710
- Distribution-free process monitoring with conformal prediction: https://arxiv.org/abs/2512.23602
- LLM fine-tuning for next activity and remaining time (KU Leuven, 2025): https://arxiv.org/abs/2509.03161
- Padella, de Leoni, Dumas, LLMs for PPM on small logs (2026): https://arxiv.org/abs/2601.11468
- *David vs. Goliath in Next Activity Prediction: Argmax vs. LSTM, Transformer, and LLM*: https://arxiv.org/abs/2606.15868
- SNAP, semantic narratives for next activity prediction (AAAI 2025): https://ojs.aaai.org/index.php/AAAI/article/download/35153/37308
- Casciani et al., RAG LLM for next activity prediction (Information Systems 2026): https://iris.uniroma1.it/handle/11573/1764649

Streaming pattern matching
- SASE: complex event processing over streams: https://arxiv.org/abs/cs/0612128 ; SASE+ (SIGMOD 2008): https://people.cs.umass.edu/%7Eyanlei/publications/sase-sigmod08.pdf
- Kolchinsky, Schuster, lazy chain automata: https://arxiv.org/abs/1612.05110 ; adaptive detection: https://arxiv.org/abs/1801.08588
- Probabilistic complex event recognition survey: https://arxiv.org/abs/1702.06379
- Constant-time partial-match maintenance: https://arxiv.org/abs/2111.04635

Task mining / RPA discovery
- Leno et al., *Identifying candidate routines for RPA from unsegmented UI logs*: https://arxiv.org/abs/2008.05782
- Leno et al., *Discovering executable routine specifications from user interaction logs*: https://arxiv.org/abs/2106.13446
- UI logs to routine logs per routine type (Padua, 2025): https://arxiv.org/abs/2510.08118
- RPA with process mining, systematic review: https://arxiv.org/abs/2204.00751

Proactive / intent-predicting GUI agents
- Shaikh et al., *Creating General User Models from Computer Use* (GUM, UIST 2025): https://arxiv.org/abs/2505.10831 ; GUMBO trigger rule in lecture slides: https://web.stanford.edu/class/cs329z/slides/lecture19.pdf
- *Learning Next Action Predictors from Human-Computer Interaction* (2026): https://arxiv.org/abs/2603.05923
- PIRA-Bench, proactive intent recommendation from screenshot streams, with noise rejection: https://arxiv.org/abs/2603.08013
- ProAgentBench, when-to-assist vs how-to-assist on real desktop logs: https://arxiv.org/abs/2602.04482
- Act2Intention, intentions from raw GUI action streams: https://arxiv.org/pdf/2608.14132
- ProactiveMobile benchmark: https://arxiv.org/abs/2602.21858
- PersonalAlign (ACL 2026): https://arxiv.org/abs/2601.09636
- ContextAgent (NeurIPS 2025): https://arxiv.org/abs/2505.14668
- IntentCUA, intent-level abstraction for desktop automation (AAMAS 2026): https://arxiv.org/abs/2602.17049

Cascades and deferral
- Cost-saving LLM cascades with early abstention: https://arxiv.org/abs/2502.09054
- Cascaded LLMs for human-AI decision-making: https://arxiv.org/abs/2506.11887
- Conformal Cascade: https://arxiv.org/abs/2607.25018
- Bi-directional cascading with proxy confidence: https://arxiv.org/abs/2504.19391

UI state representation
- Screen2Vec: https://arxiv.org/abs/2101.11103
- Screen2AX, accessibility trees from screenshots on macOS: https://arxiv.org/abs/2507.16704
- A11y-Compressor (ACL 2026 SRW): https://aclanthology.org/2026.acl-srw.50.pdf

Plan / goal recognition
- Blaylock, Allen, hierarchical goal schema recognition with cascading HMMs (AAAI 2006): https://www.eecs.ucf.edu/~gitars/cap6938/blaylockaaai06.pdf
- Goal recognition with variable-order Markov models (IJCAI 2009): https://ijcai.org/proceedings/2009/273
- Ramírez, Geffner, goal recognition over POMDPs (IJCAI 2011): https://www-i6.informatik.rwth-aachen.de/~hector.geffner/www.dtic.upf.edu/~hgeffner/miquel-ijcai11.pdf

Papers were read at abstract/snippet level through web search; numbers quoted from them were not
checked against full texts.
