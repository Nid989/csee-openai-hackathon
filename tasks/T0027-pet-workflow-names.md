---
id: T0027
title: Pet and notch show which workflow: name on offers and in Routines, field table in the preflight
owner: "@diersmann"
status: doing
priority: medium
paths: [app/tests/workflow-names.test.mjs]  # + lines marked T0027 in app/src/renderer/components/Overlay.tsx, NotchPanel.tsx, app/src/renderer/lib/state.ts, app/src/shared/protocol.ts, app/src/renderer/styles.css
---

## Goal
The user always sees which workflow the pet means. The offer card says "Leads → CRM" (with source and destination icons), the Routines tab groups saved routines by workflow, and the preflight shows a field table for form-fill runs.
Done when: M7 in `docs/multi-workflow.md` §4 passes, and outreach offers and preflights look unchanged.

## Context
- Spec: `docs/multi-workflow.md` §3.1, §3.6. Suggested lead: @diersmann (owns the notch, T0020/T0021).
- `pet:suggest` gets `workflowName` and `workflowKey` (optional, so old brains still work).
- Preflight drafts may carry `fields: {name: value}` instead of `text` (shape agreed with T0026). Show it as a compact two-column table; the values can be edited like a message draft.

## Needs from others
- [x] T0025: `workflowName` / `workflowKey` on `pet:suggest`.
- [ ] T0026: the preflight `fields` shape.
- [x] T0025 @diersmann: `brain/home.py` sends `workflowKey` and `workflowName` on each `home:state` routine (from the saved SOP), so the Routines tab can group them. Without them the tab shows one plain list, as today.

## For others
The pet renders all of this today (built against the spec, every field optional; old brains render as before).

- **Offer** (`pet:suggest`): add `workflowName` and `workflowKey` (both optional strings).
  `{"type":"pet:suggest", ..., "workflowName":"Leads → CRM", "workflowKey":"sheet|crm|click:save-contact"}`
  The card shows a row above the chips: source icon → destination icon, then the name. The source icon is a PDF page when the name's source part contains "invoice" or "pdf", else a sheet; the destination is always a site (globe). So keep names as `"<Source> → <Destination>"` (§3.1).
- **Preflight** (`run:preflight`): a form-fill draft is `{"rowId":"r3","name":"Mia Schulz","text":"","fields":{"Name":"Mia Schulz","Email":"mia.schulz@northwind.example","Company":"Northwind"}}`. Send `text: ""` (it is still required in the type). Field order = key order. The card shows one record at a time (‹ 1/7 ›) as a field → value table; flagged rows are left out. Title says "N entries ready" instead of "N messages ready". Drafts without `fields` look exactly as before.
- **Approve** (`run:approve`): `drafts` comes back with the user's edits applied inside `fields` (only the edited keys change; nothing else in the draft changes). T0026: treat the approved `fields` as binding, like the approved `text` today.
- **Routines** (`home:state.routines[]`): add `workflowKey` and `workflowName` per routine. The tab groups by `workflowKey` under the `workflowName` header; routines without a key are listed first as a plain list.
- **Fake brain**: `npm run fake-brain -- --flow crm` plays a Leads → CRM run (offer with workflowName/workflowKey, field drafts, a parked "already in the CRM" question). Default `--flow outreach` is unchanged. `CRM_SCENARIO` / `SCENARIOS` are exported from `app/src/shared/scenario.js`.
- **Previews** (stage buttons and `npm run shoot`): "Offer CRM", "Preflight CRM", "Settings grouped".
- Pure helpers in `app/src/renderer/lib/workflows.ts`: `groupRoutines`, `withFieldEdits`, `workflowEnds` (tests: `app/tests/workflow-names.test.mjs`).

## Log
- 15:00 created from T0022
- 2026-12-12 workflow row on the offer card, field table in the preflight (editable, edits go back in `run:approve`), Routines grouped by workflowKey, fake brain `--flow crm`, previews; npm test 31/31, typecheck clean. Not yet checked live in the Electron overlay with the real brain.
- 2026-12-12 brain now sends `workflowName`/`workflowKey` on `pet:suggest` and on each `home:state` routine (T0025). Still open: field drafts from T0026, then M7 live.
