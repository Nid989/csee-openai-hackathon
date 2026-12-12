---
id: T0035
title: Notch "maybe": marble ×N while unsure, hover list of likely processes, natural-language search
owner: "@diersmann"
status: done
priority: high
paths: [app/src/renderer/components/MaybeList.tsx, brain/search.py]  # + call points marked `T0035` in protocol.ts, state.ts, previews.ts, Overlay.tsx, OfferCard.tsx, styles.css, fake-brain.mjs, brain/workflow_watch.py, brain/workflow_model.py, brain/recipe_live.py, brain/server.py
---

## Goal
Between "quiet" and "definitive" (≥ 90 %) the workflow model already knows several likely processes. Show that on the notch: a marble with ×N in the right ear; hovering opens a short list (thumbnail, name, apps, %), up to 4 rows; a search field on top lets the user describe a process in their own words. A pick opens the normal offer card.

## Needs from others
- none

## For others
- **Wire:** brain → pet `pet:candidates {candidates: Candidate[]}` (empty = clear), `search:result {query, hits: Candidate[]}`. Pet → brain `pet:pick {key, from: 'candidate'|'search'}`, `search:query {query}`. `Candidate = {key, name, p, apps: ('sheet'|'pdf'|'browser')[], thumb?}`.
- **Thresholds:** the marble shows once the stored workflows together are ≥ 69 % (`PARAMS.show_at`), the rows are every workflow ≥ 10 % (`candidate_at`), at most 4. ≥ 90 % still goes straight to `pet:suggest`.
- **Search:** `brain/search.py` `search(query, items)`: `ask_json` (default product model), word-overlap fallback without a key or on error.
- **Pick:** a stored workflow → the same `pet:suggest` as at 90 % (only `PET_RECOGNISER=model`; the default recogniser logs the pick and does nothing). Search covers the stored workflows (`recipes/workflows`), not saved skills yet: a skill offer needs mined entities.
- **Row icon:** a small app icon (24 px: green sheet, blue globe = website, red PDF) of the app the work ends in (last of `apps`). `Candidate.thumb` is unused.
- **Try it:** `npm run fake-brain -- --maybe` + `npm run dev`; or the real model: `PET_RECOGNISER=model demo/start_invoice_demo.sh`. `PET_SEARCH_MODEL=0` = word search only.
- **Previews:** `Maybe`, `Maybe open`, `Maybe search`.

## Log
- 2026-12-12: marble ×N, maybe list + search, brain candidates/pick/search, demo engine + fake brain `--maybe`, previews `Maybe`, `Maybe open`, `Maybe search`. typecheck green, 32 app tests, 6 new pytest green (3 older pytest failures unchanged: test_home, test_mining, test_step_shots). Not tried live on the notch Mac.
