---
id: T0015
title: After-review: breadcrumbs to routines to suggested SOPs (saved as skills)
owner: "@NoFunCode"
status: done
priority: medium
paths: [review/]
---

## Goal
After a watch session, the pet lists the routines it saw ("You messaged 5 leads the same way, ~12 min. Save as SOP?"). One click saves a routine as a skill that the pet can recall later, like the live discovery flow.

## Context
- Reuses [PLAN_Gerrit.md](../PLAN_Gerrit.md) v3: `Observation` → L1 `SemanticAction` → L2 `TaskInstance` (§5, §15) and the `Skill` schema and store (T0008). v3 already has live discovery and "Remember this routine?" after a run. **New here:** (1) one breadcrumb summary per task instance from a cheap model, (2) routines mined across the whole session, including ones the pet did not offer live or that the user answered with "Not now", (3) a review list of SOP suggestions. v3 lists "after-review" as stretch (§12).
- Signals: the v3 table §15.1 covers clicks + element (S2), DOM/committed text (S3), open apps and windows (S1), navigation (S7) and outcomes (S8).
- Security: every LLM step uses T0014 (`wrap_untrusted`, `filter_skill`). SOP text is rendered from structured steps in code.

### Decisions to take in the team chat (by scope freeze, Sat 12:00)
- **D1 Screen recording.** Proposal from @Duysburg: record the screen as an input. v3 §7 forbids screenshots while watching (privacy; on-screen text is also an injection surface; vision tokens cost much more than events). **Recommendation:** no continuous recording. Optional: one screenshot per verified record after an approved run, as an image in the review (v3 §12 stretch).
- **D2 Langfuse as the store.** Proposal: save events and breadcrumbs in Langfuse. **Recommendation:** the local store stays the source of truth (v3 §7: raw values stay on the machine). Langfuse gets the redacted breadcrumb steps as traces, so the review is visible and evaluable there. Reason: Langfuse is cloud storage, and its read API already removed two endpoints tonight (410 on `/traces` and `/v2/scores`). Showcase option for the challenge (angle "let an agent inspect it"): the review step can read the session's breadcrumbs back via `GET /api/public/v2/observations`, with the local store as fallback.
- **D3 Priority.** Recommendation: build WP-1–3 against fixtures in parallel (no dependency on the live sensor). Only build the review UI (WP-4) when M2 is green (Sat 16:00).

### Pipeline (one Langfuse session per watch period)
```
Observations (sensor, redacted)            local events.jsonl = source of truth
  → L1/L2 TaskInstances (T0008, code)
  → digest-instance   (gpt-6-luna, ask_json)   → Breadcrumb per instance       ──► Langfuse trace
  → mine-routines     (code; Luna only names the group) → Routine candidates   ──► Langfuse trace
  → draft-sop         (code renders SOP from steps; guard.filter_skill)         ──► Langfuse trace
  → review list in the pet: Save / Edit / Dismiss  → scores sop_accepted, sop_edited
  → Save → skills/*.json via the T0008 store → recall as in v3 §1
```

```python
class Breadcrumb(BaseModel):  # review/schema.py
    instance_id: str
    summary: str  # ≤ 140 chars, record values as placeholders: "Copied {Name} from Leads, searched it, sent greeting"
    intent: str  # short verb phrase from the shared vocabulary
    apps: list[str]  # app_class values
    step_keys: list[str]  # verb + target_key, from L1, not from the LLM
    duration_s: int
    status: Literal["completed", "abandoned"]


class Routine(BaseModel):
    id: str
    name: str  # name from Luna, ≤ 60 chars
    step_keys: list[str]  # shared sequence
    instance_ids: list[str]  # ≥ 2 distinct record IDs
    total_s: int  # time spent, for "~12 min"
    offered_live: bool
    user_choice: str | None  # from the session's pet:choice events
```

Cost: a digest call is about 2k tokens in and 150 out on Luna ($0.1 / $0.5 per MTok) ≈ $0.0003 per task instance.

## Work packages
- [x] **WP-1 Breadcrumbs (Sat 09:00–11:00, fixtures).** `review/digest.py`: TaskInstance → Breadcrumb with `ask_json` on Luna, input through `guard.wrap_untrusted`, `@observe(name="digest-instance")`.
  *Check:* `two-leads` and `noisy` fixtures give one breadcrumb per instance; no raw lead value in any summary (placeholders only).
- [x] **WP-2 Routines (Sat 11:00–13:00).** `review/mine.py`: group by `step_keys` (exact, then ≥ 80 % aligned with v3 §15.4 similarity), keep groups with ≥ 2 distinct records, completed only. Luna names the group.
  *Check:* `two-leads` → 1 routine; `noisy` → 0 routines.
- [x] **WP-3 SOP candidate (Sat 13:00–15:00).** `review/sop.py`: Routine → `Skill` candidate (v3 schema), `sop_markdown` rendered in code, `guard.filter_skill` (T0014) removes poisoned parts or refuses.
  *Check:* poisoned fixture (T0014) → poisoned part removed and listed, or candidate refused if the send step is poisoned; clean fixture → valid `Skill` that T0008's recall accepts.
- [x] **WP-4 Review list (after M2, needs T0009).** WebSocket `review:list` → list of Routines with summary, count, time; `review:decision {routineId, save|edit|dismiss}` → T0008 store. Scores `sop_accepted` (BOOLEAN), `sop_edited` (BOOLEAN) on the `draft-sop` trace.
  *Check:* save a routine, restart, the pet recalls it on a fresh sheet (same check as v3 M2).
- [ ] **WP-5 Showcase (optional, D2).** The review reads breadcrumbs from Langfuse (v2 observations API) instead of local memory.
  *Check:* same review list with Langfuse as the source; falls back to local when the API fails.

## Needs from others
- [x] T0008 @unassigned: `TaskInstance` list per session (completed + abandoned) and a `save_skill(skill)` function in the store, so `review/` reuses them and does not copy them. By Sat 11:00 as a fixture dump is enough. (Resolved: `review/` reuses `brain.mining.sessionize`/`prefixspan`/`rank`, `brain.plan.name_routine`, `brain.writer.template_sop`/`skill_md`, and `brain.skills.SkillStore.save`.)
- [ ] T0009 @unassigned: "Suggested SOPs" list in the skills drawer (WP-4), only after M2.
- [ ] T0014 @Duysburg: `wrap_untrusted`, `filter_skill`. (`review/_guard.py` imports them from `ai.guard` when present and falls back locally until T0014 lands.)

## For others
- Langfuse names: `digest-instance`, `mine-routines`, `draft-sop`; scores `sop_accepted`, `sop_edited` (BOOLEAN).
- WebSocket message shapes (`brain/server.py` ↔ `app/`):
  - Client → Brain: `{"type": "review:list"}`
  - Brain → Client: `{"type": "review:list", "routines": [{"id": str, "name": str, "summary": str, "count": int, "totalS": int, "offeredLive": bool}]}`
  - Client → Brain: `{"type": "review:decision", "routineId": str, "decision": "save" | "edit" | "dismiss", "name"?: str, "whenToUse"?: str, "messageTemplate"?: str}`
  - Brain → Client: `{"type": "review:saved", "routineId": str, "saved": bool, "decision": str, "skillId"?: str, "removed"?: list[str], "refused"?: bool, "reason"?: str}`
- Security guard fallback: `review/_guard.py` imports `wrap_untrusted` and `filter_skill` from `ai.guard` when present, with a local C1 (`<untrusted>` JSON) / C4 (step & template filter) fallback otherwise.
- Tests: `uv run pytest -q tests/test_review*.py` (all offline).

## Log
- 23:45 created from @Duysburg's capture → summarize → patterns → SOP idea, aligned with PLAN_Gerrit.md v3; D1–D3 open
- 02:45 @Duysburg released ownership: owner @unassigned, open for anyone to claim (e.g. @NoFunCode)
- 12.12 @NoFunCode claimed (agents act for @NoFunCode)
- 12.12 @NoFunCode: implemented WP-1..WP-4 in `review/` (`schema.py`, `digest.py`, `mine.py`, `sop.py`, `_guard.py`, `_llm.py`), wired `review:list` and `review:decision` in `brain/server.py`, and added offline tests in `tests/test_review*.py` (WP-5 optional not implemented; `ai/guard.py` fallback active until T0014 merges).
