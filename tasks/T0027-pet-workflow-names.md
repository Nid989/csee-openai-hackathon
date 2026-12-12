---
id: T0027
title: Pet and notch show which workflow: name on offers and in Routines, field table in the preflight
owner: "@unassigned"
status: next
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
- [ ] T0025: `workflowName` / `workflowKey` on `pet:suggest`.
- [ ] T0026: the preflight `fields` shape.

## For others
_(fill in)_

## Log
- 15:00 created from T0022
