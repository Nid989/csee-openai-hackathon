# What a known workflow should look like (so we can match it early)

Research note, 2026-12-12. Not committed. Companion to `workflow-forecasting.md`. That note says
*how* to score the live stream (profile-HMM keyword spotting with a "none" model). This one says
*what we score against*: the shape of a workflow template for multi-app, repetitive, or long but
deterministic tasks that the partner has already recorded.

## 1. One template, three readers

A workflow template is read by three parts of the system. If they get three different objects, they drift apart.

| Reader | Needs from the template |
|---|---|
| Fast line (matcher) | Step signatures at a few abstraction levels, how much each step tells us (weight), order rules, optional steps, loops, time gaps, data flow between apps |
| Slow line (LLM) | Name, `when_to_use`, `not_for`, a short step list in words |
| CUA agent (executor) | Goal per step, target with fallbacks, verify check, irreversible flag, and *where to resume* |

Our `Sop` already covers the second and third readers (`subgoals` → `SopNode` with `verb`, `target`, `slot`,
`expect`, `risk`). It lacks a proper **match** part: today that is only a fixed 3-token
`trigger_prefix`. The proposal adds that part instead of a new format.

## 2. Anatomy of a template

Seven ideas, each borrowed from a field that already works this way:

1. **Objects and variables (object-centric, as in OCEL 2.0).** A workflow is about *things*: a lead row,
   a profile page, a message. Declare them once (`$lead: Sheet row`, `$profile: page`) and let every
   step read or write their attributes (`$lead.Name`, `$lead.Status`). Multi-app work holds together
   through these objects, not through app order. It also lets us run **one match hypothesis per
   object** (per row), so two rows worked in parallel do not confuse each other.
2. **Control flow as a process tree** (Inductive Miner / pm4py): `SEQ` (in order), `AND` (all, any
   order: e.g. form fields), `XOR` (one of several variants), `LOOP` (repeat the body per record),
   `OPT` (may be skipped). Leaves are steps. A process tree is always well-formed (no deadlocks)
   and converts straight into an automaton for the matcher.
3. **Step signature with back-off levels.** Each step is described from exact to coarse:
   - L1 exact: `browser|click|button:message` + `testid=message-btn`
   - L2 role: `browser|click|button`
   - L3 app and kind: `browser|click`

   The match score uses L1 when it fits, otherwise L2 or L3 at a lower score. A UI change then costs a
   few points instead of breaking the match. This is how n-gram language models back off.
4. **Data-flow edges (value provenance).** `copy($lead.Name) → paste(search box)` is stated as an
   edge that requires the *same value*, linked by `clip_hash`. It is the strongest cross-app evidence
   we have, and it **binds the parameters** (which row) as a side effect. Typed text that equals
   a cell value counts too.
5. **Checkpoints (state, not events).** At phase boundaries, add a predicate on observable state
   from AX, DOM or the sheet: "Excel front, sheet Leads, a row selected", "URL matches `/in/*`",
   "`Status[$lead] == Sent`". Event order can be noisy, but state is checkable at any time. Checkpoints:
   - anchor long workflows,
   - let the matcher **join mid-way** (a checkpoint holds, so earlier phases are done),
   - give the CUA agent its resume point.
6. **Weights computed, not hand-set.** Each step gets a weight = how much more likely its signature is
   under this workflow than under background activity and the *other* workflows (the emission
   log-odds from the forecasting note). "Copy from Name column" is heavy, "focus Chrome" is about 0.
7. **Timing, pauses and negatives.** `max_gap_s` per step counts only *in-context* time. Leaving
   the workflow's apps or objects suspends the hypothesis instead of expiring it. `stale_after`
   (wall clock, e.g. 4 h) drops it. `resume_cues` say what shows the user is back: same row
   selected, profile tab focused again, clipboard still holding the copied value. See
   `workflow-forecasting.md` §3b. `not_for` signatures veto a workflow at once (e.g. clicking *Post* in
   a "message a lead" match).

Example for our demo workflow (YAML for reading; it would live in `sop.json` as a `match` block):

```yaml
id: message-lead
objects:
  lead:    {source: "excel:leads.xlsx!Leads", key: LeadID, filter: "Status empty"}
  profile: {source: "browser:/in/*"}
params:
  name:    {from: lead.Name}
  company: {from: lead.Company}
match:
  tree:
    LOOP:                      # one iteration per lead row; each iteration is its own hypothesis
      over: lead
      body:
        SEQ:
          - phase: pick
            checkpoint: {app: spreadsheet, sheet: Leads, selection: row}
            steps:
              - {sig: ["spreadsheet|selection|cell:<Name>", "spreadsheet|selection"], binds: lead}
              - {id: copy_name, sig: ["spreadsheet|copy|cell:<Name>", "spreadsheet|copy"],
                 reads: lead.Name, max_gap_s: 30}
          - phase: find
            steps:
              - {id: paste_search, sig: ["browser|text_commit|textbox:search", "browser|text_commit"],
                 same_value_as: copy_name, max_gap_s: 20}
              - {sig: ["browser|click|<item>", "browser|click|link"], opt: false}
            checkpoint: {url: "/in/*"}
          - phase: write
            steps:
              - AND:                                  # either order
                  - {sig: ["browser|click|button:message"]}
                  - {sig: ["browser|text_commit|textbox:message"], generated: message}
              - {sig: ["browser|submit|button:send"], risk: irreversible}
          - phase: record
            steps:
              - {sig: ["spreadsheet|text_commit|<Status>"], writes: lead.Status, value: Sent}
            checkpoint: {field: lead.Status, equals: Sent}
  not_for: ["browser|click|button:post"]
  pause:                       # user wandered off: suspend, don't expire
    stale_after_h: 4
    resume_cues:
      - {app: spreadsheet, selection: lead}        # same row selected again
      - {url: "/in/*", same_object: profile}      # profile tab back in front
      - {clipboard_equals: copy_name}              # copied name still on the clipboard
```

## 3. Repetitive tasks (loops)

- The **loop body** is the unit we match. Iteration 1 is recognised from its anchors plus the data
  flow, and the offer can come mid-iteration 1. Iteration 2 makes it close to certain. With a
  verified outcome (Status = Sent) the posterior is high enough to offer "do the remaining N rows".
- What we forecast is **workflow + current row + step reached**. The remaining rows are the
  loop's `over` set minus the rows already done (today's `eligible(...)`).
- One hypothesis per object instance (row). Interleaving or restarting a row stays separate, and a row
  the user abandons expires on `max_gap_s` without blocking the next one.

## 4. Long but deterministic tasks

- Split into **phases with checkpoints**. A 40-step task becomes, say, 6 phases. The matcher scores steps
  inside a phase and uses checkpoints as strong evidence between phases.
- **Entry points**: allow a match to start at any phase whose precondition holds. The user may have
  done the first phase before we started watching.
- **Static distinguishability analysis** (offline, once per workflow set): build the product
  automaton (or a trie of the step signatures) of all templates and compute, for every pair, the
  *earliest step where they diverge*. This gives:
  - the theoretical earliest offer per workflow, an upper bound for the earliness metric;
  - the confusable pairs that share a long prefix. Those need the slow line or an extra anchor (for example a
    data-flow edge or a checkpoint that differs).

  Today's `trigger_prefix` becomes a *derived* value: "the shortest anchor set that singles this
  workflow out", instead of a fixed first 3 tokens.

## 5. Building templates from recordings (they already exist)

Treat it like building a protein profile from a family alignment (HMMER `hmmbuild`), plus robotic
process mining for the UI-specific parts:

1. **Abstract** each recorded event to its signature (our `event_token`, with masking) and keep the
   raw values aside.
2. **Segment and cluster** recordings by workflow, if the partner's recordings are not labelled
   (Leno/Dumas segmentation, UI-log routine-type clustering).
3. **Multiple sequence alignment** of the N recordings of one workflow (progressive alignment,
   costs as in the matcher). A column present in ≥ 50% of recordings becomes a step (hmmbuild's
   `symfrac`); rarer columns become optional or insert. Per-column token frequencies give the L1/L2/L3
   emission probabilities.
4. **Order variation**: two steps seen in both orders → `AND`. Mutually exclusive variants → `XOR`.
   A repeated body over different record ids → `LOOP`. For loose parts, Declare constraints
   (`response(copy, paste)`, `precedence(open profile, send)`) are a lighter alternative to a strict tree.
5. **Values**: constant across recordings → literal. Varies and equals a source cell → parameter
   bound to that column. Copied value reappears as a paste → data-flow edge.
6. **Checkpoints**: take the AX/DOM state at phase boundaries from the recordings and keep
   predicates that held in all of them.
7. **Weights and thresholds**: compute emission log-odds against background recordings and against
   the other templates. Then run the distinguishability analysis of §4.

If the partner's workflows come as BPMN, process models or RPA scripts (e.g. UiPath workflows), map
them onto the same tree: BPMN gateways become `XOR`/`AND`, activities become steps. Their selectors give the L1
signatures and execution targets, and the recordings supply weights and timing.

## 6. How the matcher uses a template

Compile the tree to a small automaton: SEQ = chain, OPT = skip edge, XOR = branch,
AND = permutation states (fine for small groups), LOOP = back edge with a new object instance. The
scoring recursion from the forecasting note then runs over automaton states instead of a chain:

`H_t[s] = max(0, max_{s'→s} H_{t-1}[s'] + e_s(x_t), H_{t-1}[s] − c_ins)` plus skip edges,

with `e_s` from the step's back-off signature, data-flow bonuses when `same_value_as` holds, and a
checkpoint bonus when the state predicate becomes true. The state reached is the resume point for the CUA agent.

## 7. Mapping onto our code (proposal only)

| Where | Change |
|---|---|
| `brain/schema.py` `Sop` | Optional `match` block (objects, tree, per-step `sig` levels, `reads/writes`, `same_value_as`, `max_gap_s`, `checkpoint`, `not_for`); `trigger_prefix` kept, later derived |
| `brain/mining.py` | `event_token` gives L1; add L2/L3 by dropping label/role; `extract_params` already finds parameters bound to columns |
| new `brain/templates.py` | Build a template from N recordings (alignment, order/loop detection, weights) and run the distinguishability analysis |
| new `brain/forecast.py` | Compile tree → automaton, score live stream per object instance |
| `executor/cua_lane.py` | Receive the reached step and the phase checkpoints as the resume plan |

Smallest first step: hand-write the `match` block for the two demo workflows (message a lead,
post content), run the distinguishability check between them, and replay the fixtures to see where
each would fire.

## Sources

- OCEL 2.0 object-centric event log specification: https://arxiv.org/abs/2403.01975 ; resources: https://arxiv.org/abs/2403.01982 ; OCED core model: https://arxiv.org/abs/2410.14495
- Process trees and Inductive Miner in pm4py: https://pm4py.fit.fraunhofer.de/static/assets/api/2.7.11/api.html ; probabilistic inductive miner (UiPath patent): https://patents.google.com/patent/US11500756
- Declare constraints (response, precedence) and their traces: https://arxiv.org/abs/2311.12218 ; multi-perspective Declare conformance: https://arxiv.org/abs/1503.04957
- HMMER `hmmbuild` (consensus columns from an alignment, `symfrac`): https://manpages.debian.org/testing/hmmer/hmmbuild.1
- Routine discovery from UI logs (action types, copy/paste data transfer, activation conditions): https://kodu.ut.ee/~dumas/pubs/rpadiscovery.pdf ; https://arxiv.org/abs/2106.13446 ; data transfer transformations: https://arxiv.org/abs/2001.01007
- Segmentation by trace alignment and SmartRPA: https://iris.uniroma1.it/bitstream/11573/1603527/1/Agostinelli_postprint_Automated_2021.pdf.pdf ; https://iris.uniroma1.it/bitstream/11573/1733277/1/Agostinelli_SmartRPA-Generating_2025.pdf
- UI logs to one routine log per routine type: https://arxiv.org/abs/2510.08118
- CEP time windows (`within`) for expiring partial matches: https://nightlies.apache.org/flink/flink-docs-stable/docs/libs/cep
