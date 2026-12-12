# Detecting repetitive routines from UI logs (Excel + browser), in real time and cheaply

Research date: 2026-12-11/12. Scope: segmenting UI logs into task instances, routine discovery, data-flow/value provenance, streaming detection, when LLMs help or hurt, commercial task-mining capture as design reference. Hours-vs-months feasibility flagged throughout.

## 1. RPA routine discovery / UI-log segmentation research (Leno, Dumas, La Rosa, Bosco, Agostinelli et al.)

### Takeaway
The canonical academic pipeline (Robidium / Leno et al., Information Systems, arXiv 2021) is: normalize events by keeping only "context" attributes (app, sheet, column, field id, button label) and dropping "data" attributes (values, row numbers) → build a directly-follows graph → loops (back-edges) in that graph mark task start/end → frequent-pattern mining over segments → check each step's inputs are copied from earlier steps (data flow) → synthesize a transformation. Its running example is literally "copy Excel cells A–D for a row, paste into web form fields, Submit, New Record", i.e. exactly our use case. It works well on clean, consecutive repetitions and fails on interleaved/noisy real work.

### Cited Findings
**Problem framing**
- A UI log is one long unsegmented stream; segmentation = finding non-overlapping subsequences where each is one task execution with a start and end; the authors say it resembles periodic pattern mining on time series — [Leno et al., arXiv 2106.13446](https://arxiv.org/abs/2106.13446)
- RPM pipeline = (i) preprocessing/normalization, (ii) segmentation, (iii) candidate routine discovery, (iv) automatability assessment + executable specification, (v) aggregation of semantically equivalent routines — [Leno et al. 2021](https://arxiv.org/pdf/2106.13446)
- Earlier conference version: "Identifying candidate routines for RPA from unsegmented UI logs" (ICPM 2020), discovers candidate routines from unsegmented logs with noise — [arXiv 2008.05782](https://arxiv.org/abs/2008.05782v1); [Unimelb record](https://findanexpert.unimelb.edu.au/scholarlywork/1457793-identifying%20candidate%20routines%20for%20robotic%20process%20automation%20from%20unsegmented%20ui%20logs)

**Event abstraction (the key "masking" trick)**
- Each UI event payload is split into *data parameters* (values typed/copied, differ per execution) and *context parameters* (application, location in app; same across executions). Example for "copy cell": workbook, worksheet, column, row are listed as context, value/copied content are data; for a web "click button": URL, label, element ID, type. A "normalized UI" keeps only context parameters; two normalized UIs are equal iff all context params match — [Leno et al. 2021, §3.1](https://arxiv.org/pdf/2106.13446)
- In the paper's normalized log table (Table 3), "Copy cell (Excel) StudentRecords Sheet1 A" keeps workbook/sheet/column but the row is not present, so successive rows map to the same token — [Leno et al. 2021, Table 3](https://arxiv.org/pdf/2106.13446)
- Context parameters per UI type are configurable by the user "to reduce the chance of automated misinterpretations"; the authors list this manual selection as an internal-validity threat — [Leno et al. 2021, §3.1 and §4.4](https://arxiv.org/pdf/2106.13446)
- Preprocessing removes detectable noise, e.g. redundant consecutive navigation/selection events (select cell/field/range are filtered) — [Leno et al. 2021, §3.2](https://arxiv.org/pdf/2106.13446)

**Segmentation algorithm**
- Build a control-flow graph (directly-follows graph) over normalized UIs. Repeated task executions produce a cycle; several different tasks produce disjoint loops; repetitive subtasks produce nested loops — [Leno et al. 2021, §3.2](https://arxiv.org/pdf/2106.13446)
- Compute a dominator tree, find strongly connected components and their back-edges recursively. Back-edge target = eligible segment-start UI, back-edge source = segment-end UI. A linear scan opens a segment at a start UI, closes it at the matching end UI, and discards UIs between segments as noise. In the running example the back-edge is (Click Submit → Click New Record) — [Leno et al. 2021, Algorithms 1–3](https://arxiv.org/pdf/2106.13446)

**Candidate routine discovery**
- Uses the CloFast closed sequential pattern miner over segments (gaps allowed), then ranks patterns by frequency, length, coverage (share of log covered by occurrences) or cohesion (length minus median gaps between elements); picks the best, removes its instances, repeats — [Leno et al. 2021, §3.3](https://arxiv.org/pdf/2106.13446)
- Evaluation settings: cohesion criterion, min support 0.1, min coverage 0.05 — [Leno et al. 2021, §4.2](https://arxiv.org/pdf/2106.13446)

**Automatability via data flow**
- A frequently repeated routine is not automatable if typed data comes from outside (phone call, paper). It is automatable when inputs come from another digital source like a spreadsheet — [Leno et al. 2021, §3.4](https://arxiv.org/pdf/2106.13446)
- Rule set: navigation UIs and read (copy) UIs are always deterministic; edit UIs must have their value derivable. For each edit of target field t, walk backwards in the instance: a paste into t leads back to the preceding copy (source element + copied value); collect (inputs, output) pairs across all instances — [Leno et al. 2021, Algorithm 5](https://arxiv.org/pdf/2106.13446)
- Transformation discovery: try Foofah (program-by-example data transformation synthesis), fall back to TANE (functional-dependency discovery). Foofah is inefficient on many examples and on heterogeneous data, so instances are grouped into equivalence classes by value structure first — [Leno et al. 2021, §3.4](https://arxiv.org/pdf/2106.13446)

**Results and failure modes**
- 13 logs (synthetic CPN logs with 100–1000 traces, ~9–15 actions/trace; plus real logs). Jaccard similarity to ground-truth routines above 0.95 on all logs except CPN5 (36 variants, coverage 0.84) — [Leno et al. 2021, §4](https://arxiv.org/pdf/2106.13446)
- Real log S2 failed completely: the employee switched between multiple worksheets for viewing, corrupting the CFG/dominator tree and producing wrong segments — [Leno et al. 2021, §4.3](https://arxiv.org/pdf/2106.13446)
- Synthetic logs ran in ≤42 s total on a 2015 laptop; automatability (Foofah) took ~99% of runtime on logs with complex regex-like transformations; segmentation dominated on real logs with many loops — [Leno et al. 2021, §4.3](https://arxiv.org/pdf/2106.13446)
- Stated limitations: sensitive to noise/misclicks; assumes consecutive (non-overlapping) routine executions; misses data the user reads visually and retypes without copy (suggests OCR); no conditional transformations (e.g. date format depends on country); assumes every click is effectful — [Leno et al. 2021, §5](https://arxiv.org/pdf/2106.13446)
- Open-source Java CLI at github.com/volodymyrLeno/RPM_Miner, also embedded in Robidium — [Leno et al. 2021, §4](https://arxiv.org/pdf/2106.13446)

**Related lines**
- Bosco, Augusto, Dumas, La Rosa, Fortino (BPM Forum 2019): compress logs into an acyclic automaton, then rule mining + data-transformation discovery to find fully automatable routines; acceptable runtimes especially for copy-paste routines; tool on Apromore — [Springer DOI](https://www.doi.org/10.1007/978-3-030-26643-1_9); [author PDF](https://kodu.ut.ee/~dumas/pubs/rpadiscovery.pdf)
- Agostinelli, Marrella, Mecella (RCIS 2021) map segmentation variants (interleaved routines, shared actions, etc.) against literature — [IRIS postprint](https://iris.uniroma1.it/bitstream/11573/1603521/3/Agostinelli_Exploring_postprint_2021.pdf)
- Agostinelli et al. "Automated segmentation of UI logs" uses trace alignment against interaction models (supervised: needs a model of each routine); the SOC 2021 variant combines frequent-pattern candidate segments + human-in-the-loop filtering + alignment — [IRIS](https://iris.uniroma1.it/bitstream/11573/1603527/1/Agostinelli_postprint_Automated_2021.pdf.pdf); [DIAG publication](https://www.diag.uniroma1.it/publication/24221)
- de Leoni, Khan, Agostinelli (arXiv Oct 2025): clustering-based, noise-tolerant extraction of routine logs from UI logs; tested on 9 literature logs with injected noise; reported more accurate than adapted prior techniques, especially with noise (abstract-level claim; numbers not checked) — [arXiv 2510.08118](https://arxiv.org/abs/2510.08118)

### Inferences
- For our agent, the Leno "context vs data parameter" split is the single most useful trick and takes about 1 hour: token = (app, action_type, sheet, column_letter, url_path, field_id/label). Never put the row number or values into the token. Then row 7 and row 8 of the same routine produce identical token sequences.
- The back-edge idea becomes a streaming rule: when a token that has been seen before as the first token after a "Submit"-like token reappears (e.g. "click New Record" or "select cell in column A" after "click Submit"), close an instance. For a demo this can be a heuristic: an instance ends on a form submit / navigation to the same URL, or on the Excel row index incrementing.
- The S2 failure (sheet switching for viewing) argues for filtering pure navigation/selection events before tokenizing, as Leno does, and for tolerating gaps.
- CloFast/Foofah/TANE are a full stack. Realistic in hours: tokenization, segmentation heuristic, exact-match repeat detection, copy→paste provenance. Months: general noise-tolerant segmentation of interleaved routines, conditional transformation synthesis.

### Gaps
- I did not read the Bosco 2019 or the 2025 de Leoni paper full texts. Their metrics and runtimes are not checked.
- No primary source found for a published "Robidium" accuracy benchmark beyond the Leno 2021 evaluation.

## 2. Repeated-subsequence detection for streaming logs, and event abstraction

### Takeaway
The RPA literature is almost entirely batch (whole log in, routines out). I found no peer-reviewed streaming routine-discovery method for UI logs. For a live demo, the practical option is a tiny online detector over abstracted tokens: keep a buffer of the last N tokens, test whether the latest window repeats an earlier window (exact match or small edit distance). Confirm with row-index progression and copy→paste provenance. Batch sequential pattern miners (CloFast, PrefixSpan) are fine to re-run on a sliding window because the logs are tiny (tens to hundreds of events).

### Cited Findings
- A search for online/streaming routine discovery mostly finds batch RPM. The closest real-time claim is a patent that obtains in real time the log produced while the user performs a task and discovers repetitive tasks without pre-selection — [USPTO 11880793, "Method and apparatus for creating workflow based on log"](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11880793)
- Leno et al. group routine-discovery techniques into exact pattern miners (vulnerable to noise) and approximate ones (noise-resilient). Some need segmented logs, others work on unsegmented logs. They suggest Local Process Mining for overlapping repeated behavior in unsegmented streams — [Leno et al. 2021, §2 and §5](https://arxiv.org/pdf/2106.13446)
- Typical performance: segmentation + CloFast on synthetic logs of 1,400–14,800 actions finished in seconds; full pipeline ≤42 s — [Leno et al. 2021, Table 10](https://arxiv.org/pdf/2106.13446)
- Log2Plan (2025) abstracts raw mouse/keyboard/window events into a fixed vocabulary of about 17–19 high-level GUI events (e.g. Switch Focus, Text Input, Go To) with hand-written pattern rules. It then groups repeated blocks into tasks and task groups that an LLM labels. The paper does not specify a formal mining algorithm ("frequency-based extraction") — [Log2Plan, arXiv 2509.22137](https://arxiv.org/html/2509.22137v1)
- Google CHI 2024 "macro mining": mine action sequences from mobile UI traces, then an LLM labels them with natural-language task descriptions to make executable macros — [arXiv 2310.07023](https://arxiv.org/pdf/2310.07023.pdf) (from search summary; not read in full)
- NICE patent US 12,470,658 B2 (granted Nov 2025): a desktop analytics tool finds repetitive action sequences in agent interactions, stores them as routines, and uses an LLM prompt to label them — [USPTO gazette](https://patentsgazette.uspto.gov/week45/OG/html/1540-2/US12470658-20251111.html)

### Inferences
(Engineering judgment, not sourced claims.)
- Recommended hackathon detector (about 2–4 h to build): tokens as in §1; keep a ring buffer; after each new token, for candidate period k in [3, 30], compare the last k tokens to the k before them. Use exact equality first, then Levenshtein ≤ ~20% of k to tolerate a stray click. Fire "candidate routine" after 2 consecutive matches, "confident" after the 3rd. This is O(N·k) per event, microseconds for our sizes.
- Another simple anchor: the Excel row number. If the same token sequence repeats while the Excel row increments by 1 each time (A7→A8→A9), that is very strong evidence of "one record per iteration". It is also cheaper and more robust than general pattern mining.
- Re-running PrefixSpan/CloFast on the last few hundred events every few seconds is also feasible, but a pip library and its tuning add risk for little gain over the ring-buffer approach on a scripted demo.
- Order variation (the user pastes Date before Name in iteration 2, as in Leno's Table 3) breaks exact matching. Comparing token multisets (bag-of-tokens Jaccard) per segment handles it cheaply.

### Gaps
- No primary benchmark found comparing streaming repeat detectors on UI logs. Tandem-repeat/edit-distance methods are standard string algorithms, but I did not find a UI-log paper that evaluates them.
- Log2Plan's mining step is underspecified, and its text and Table 1 contradict each other (61.7% success / 80 s vs 80% / 61.7 s) — [Log2Plan](https://arxiv.org/html/2509.22137v1)

## 3. Data flow (copy cell → paste field) and "new record each iteration" as routine evidence

### Takeaway
Data provenance is the strongest automatability signal in the literature. If every value typed into the target came from a copy of an earlier source cell, the routine is automatable and the mapping (source column → target field) is the program. Leno's Algorithm 5 is easy to simplify: for each paste/edit, walk back to the last copy and record (source cell column, target field id, value in, value out). The same mapping holding across ≥2 instances means a confirmed routine.

### Cited Findings
- Automatability requires that input data be determinable automatically (copied from a digital source) or supplied as a robot parameter. Repeated form filling with manual data is frequent but not automatable — [Leno et al. 2021, §3.4](https://arxiv.org/pdf/2106.13446)
- Provenance algorithm: for each edit of target t, search backwards for a paste into t and then the preceding copy (source element, copied value), or for an earlier edit of t. Gather input/output pairs across all routine instances, then synthesize the transformation (Foofah, fall back to TANE functional dependencies) — [Leno et al. 2021, Algorithm 5](https://arxiv.org/pdf/2106.13446)
- Limitation: values the user reads and retypes (no clipboard) are invisible to this method; the authors suggest OCR over screenshots — [Leno et al. 2021, §5](https://arxiv.org/pdf/2106.13446)
- Bosco et al. 2019 also uses data-transformation discovery and found runtimes acceptable mainly for copy-paste routines — [Springer](https://www.doi.org/10.1007/978-3-030-26643-1_9)
- The running example's segment boundary is the "Submit → New Record" back-edge, i.e. "new record per iteration" is the natural loop closure — [Leno et al. 2021, §3.2](https://arxiv.org/pdf/2106.13446)

### Inferences
- Cheap retyping detection without OCR: when the user types into a browser field, check whether the typed string equals (or normalizes to) a cell value in the current Excel row. Value matching against the spreadsheet row replaces clipboard tracing and catches manual retyping. This takes about 1 h if both the Excel and browser hooks expose values.
- Transformations: skip Foofah. For a demo, test a handful of normalizers (identity, trim, case, date reformat, split name) or have the LLM propose a transform once per field from 2–3 (in, out) examples. That is a one-time, cheap call.
- Evidence score for "this is a routine" = repeated token sequence + row index increments + ≥1 field whose value provenance maps to the same source column across instances. All three are deterministic and need no LLM.

### Gaps
- No published evaluation of value-matching (non-clipboard) provenance on UI logs found.

## 4. LLM-based routine/workflow discovery and LLMs deciding when to intervene

### Takeaway
LLMs are good at *labeling and describing* an already-segmented routine and at writing SOPs from demonstrations (F1 around 0.8). Published LLM proactive assistants are bad at *deciding when to interrupt*: high recall, about 35–60% precision, so roughly half of proposals are false alarms. Use deterministic detection for the trigger and the LLM once afterwards to name the routine, explain it, and propose the automation.

### Cited Findings
**LLMs for abstraction/discovery**
- WorkflowView (Verma & Counts, Microsoft, arXiv June 2026) uses LLMs to abstract low-level action sequences into high-level activities. Results: zero-shot task-description reconstruction from browser logs (semantic similarity 0.91), few-shot MOOC dropout prediction (weighted F1 0.90 with 5 examples), and privacy-preserving Word-workflow analysis. The authors argue prior deep-learning clustering of actions is noise-sensitive and generalizes poorly across apps — [arXiv 2606.14654](https://arxiv.org/abs/2606.14654)
- WorkflowView reports Phi-4 (14B) comparable to GPT-4o on the browser task-inference task. It recommends offline/periodic deployment on user samples to control cost and *avoid real-time latency constraints* — [arXiv 2606.14654, Discussion](https://arxiv.org/pdf/2606.14654)
- WONDERBREAD (Stanford, NeurIPS 2024 D&B): 2,928 human demonstrations across 598 WebArena workflows. Results: GPT-4 SOP generation F1 0.82, with models tending to hallucinate extra steps (recall > precision). Demo segmentation (split concatenated recordings into workflows) reported at adjusted Rand index ~0.88, errors concentrated at workflow transitions — [arXiv 2406.13264](https://arxiv.org/html/2406.13264v2); segmentation figure via [secondary summary](https://www.emergentmind.com/papers/2406.13264) (not verified in the primary PDF)
- Log2Plan: task mining over ~20 h of logs + GPT-4o planner. Reports 61.7% success on 200 tasks vs 28.0% without task mining and 46.5% for UFO2. The result shows mined repeated routines improve LLM agents — [arXiv 2509.22137](https://arxiv.org/html/2509.22137v1)

**LLMs deciding when to intervene**
- Proactive Agent / ProactiveBench (Lu et al., arXiv 2410.12361): events come from ActivityWatch-style keyboard/mouse/browser monitoring. GPT-4o recall 98.1%, precision 48.2%, false-alarm 51.9%, F1 64.6%; GPT-4o-mini precision 35.3%, false-alarm 64.7%. Fine-tuned 8B models reach F1 ~66%. Stated failure modes: proposing help after meaningless actions (e.g. app switching), vague early suggestions, over-helpfulness — [arXiv 2410.12361v3](https://arxiv.org/html/2410.12361v3)
- In the same paper, reward-model filtering cut false alarms but recall collapsed (GPT-4o F1 fell to 56%). Offering 3 candidates instead of 1 raised GPT-4o F1 to 77.7% — [arXiv 2410.12361v3](https://arxiv.org/html/2410.12361v3)
- ProAgentBench (arXiv 2602.04482): 28,528 real events from a month of student screen recordings (1 Hz screenshots). On binary "should assist now" from the last 5 minutes, best zero-shot accuracy was 64.4% (DeepSeek-V3.2, precision 60.8%), GPT-4o-mini precision 52.7% / recall 96.2%. About 40–50% of triggers are wrong, and the authors warn of alert fatigue. CoT changed trigger rates unpredictably. Longer context (30 s → 10 min) improved timing F1; SFT on 741 real instances reached 74.0% accuracy vs 62.1% with synthetic data — [arXiv 2602.04482](https://arxiv.org/html/2602.04482v1)

### Inferences
- Do not let an LLM watch the raw stream and decide "now". Published precision (35–61%) would produce constant false interruptions, and per-event calls cost money and add latency. Gate with deterministic evidence (§2–3: ≥2–3 matching iterations, row increment, provenance), then make one LLM call (`ask_json` with the cheap tier) on the segmented instances to (a) name the routine, (b) produce the field mapping/SOP, (c) phrase the offer.
- The LLM is also useful for the token vocabulary itself (mapping unfamiliar UI events to labels) as a one-time setup, not per event.
- Offering a concrete, verifiable proposal ("I saw you copy columns A–D into the form 3 times; fill rows 10–50?") matches the paper finding that concrete multi-candidate proposals beat single vague ones.

### Gaps
- No product found that reports precision/recall for an LLM-only repetition trigger on spreadsheet-to-web tasks. "ECHO", "WorkflowLLM", "ProcessGPT" and Marble-like products were not checked in this pass. No primary data on their accuracy or cost was found.
- ProAgentBench latency appendix (F.3) was not read.

## 5. Commercial task mining capture (design references)

### Takeaway
Vendors capture at the OS event level (clicks, keystrokes, hotkeys, window/app titles, URLs) plus screenshots with OCR, mask PII early, then cluster screens/steps into task variants offline. None advertises real-time repetition detection. All are batch analytics for analysts, which leaves room for a real-time, in-context assistant.

### Cited Findings
- UiPath Task Mining: a lightweight desktop recorder captures screenshots and metadata for each action (mouse clicks, keystrokes, hotkeys). Each capture is a ZIP containing a CSV metadata file, the screenshot, and its OCR result; browser captures include URL and domain. PII is masked during processing and original screenshots are not stored. AI clusters screenshots of the same app/screen across traces, merges matching steps, and creates decision points; unassisted mode generates task candidates automatically — [UiPath docs: unassisted task mining](https://docs.uipath.com/task-mining/automation-cloud/latest/user-guide/unassisted-task-minining-introduction); [privacy](https://docs.uipath.com/task-mining/docs/protection-of-personal-data-and-privacy-of-the-users); [recorder](https://docs.uipath.com/task-mining/automation-cloud/latest/user-guide/recorder-client-overview)
- Celonis Task Mining: a desktop client captures clicks, scrolls, text entry and other actions (human or RPA bot) through Windows APIs from any application without a browser extension, plus screenshots. Data is uploaded to the Celonis Platform, capture requires accepted legal terms, and it is a premium-licensed product — [Celonis: task mining data](https://docs.celonis.com/en/working-with-task-mining-data.html); [Celonis task mining](https://docs.celonis.com/en/task-mining.html)
- Microsoft Power Automate Process Advisor / task mining: users record steps with the Power Automate for desktop recorder into a task-mining process; it produces a process map, and recordings can feed Power Automate Process Mining — [Microsoft Learn: task mining overview](https://learn.microsoft.com/en-us/power-automate/task-mining-overview); a 2021 release added auto-grouping of recordings — [release plan](https://learn.microsoft.com/en-us/power-platform-release-plan/2021wave2/power-automate/process-advisor-task-mining-support-auto-grouping-recordings)
- Skan AI: computer vision on user desktops (a desktop "Virtual Assistant" agent) with trained neural nets that recognize applications, screens and tasks, so it works with legacy apps lacking APIs; it builds "visual process logs" instead of event logs — [Skan blog: computer vision](https://www.skan.ai/blogs/computer-vision-drives-the-understanding-of-business-processes-skan); [Skan: process discovery](https://skan.ai/process-discovery-and-analysis)

### Inferences
- For a hackathon, structured events (Office.js / Excel add-in events or COM, plus a browser extension's DOM events with element id/label/URL) beat pixels. They give the context/data parameter split directly, with no OCR or vision cost. Screenshots are only worth it as a fallback for apps you cannot hook.
- Copy the vendors' PII stance: tokenize/mask values at capture time and keep raw values only locally for provenance matching.

### Gaps
- KYP.ai capture method: no primary source found (only listed as a Skan competitor by CB Insights).
- Celonis and Microsoft docs do not describe their step clustering/variant algorithms; no vendor publishes accuracy numbers.
