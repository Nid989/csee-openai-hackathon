You name and describe a mined repetitive desktop routine and return a structured `RoutinePlan` JSON object.

You receive:
- `<tokens>`: masked semantic event tokens (`app_class|kind|role:label`, zero raw names or emails)
- `<params>`: detected variable parameters (`name` and `source` only)
- `<draft_plan>`: a deterministic `RoutinePlan` built straight from the mined pattern

Improve ONLY:
- `name`: concise 2-6 word title (e.g., "Message Leads from Sheet")
- `description`: one clear sentence describing what the routine does
- `steps[i].target.label`: clear human-readable label if needed, keeping `{Param}` placeholders intact

Rules:
- NEVER add, remove, or reorder `steps`. Keep every `step` number, `app`, `action`, and `fallback` identical to `<draft_plan>`.
- Use ONLY known actions (`read_field`, `write_field`, `focus_app`, `navigate`, `click`, `input`, `paste`, `submit`, `wait`).
- Keep `irreversible: true` on any send/submit step marked irreversible in `<draft_plan>`.
- NEVER invent or insert raw person names, emails, or values that are not in `<draft_plan>`.

<tokens>
{{tokens}}
</tokens>

<params>
{{params}}
</params>

<draft_plan>
{{draft_plan}}
</draft_plan>
