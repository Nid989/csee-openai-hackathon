---
id: T0017
title: Demo video storyline (Notice, Recall, Ask, Finish, Review)
owner: "@Duysburg"
status: doing
priority: high
paths: [docs/demo-video-storyline.md]
---

## Goal
One storyline the team follows for the demo video: scenes, timing, voice-over, and what is built vs. missing per scene.
Done when: the team agreed on `docs/demo-video-storyline.md`, the open decisions there are ticked, and the video is recorded from it.

## Context
- Storyline from @Duysburg (2026-12-12): the five steps Notice → Recall → Ask → Finish → After/Review are the spine.
  1. Notice: triggers are DOM changes, click events and other patterns.
  2. Recall: Learning Mode toggle records the work; pattern pipeline, observable in Langfuse.
  3. Ask: the pet (cat), the nudge with proposed actions, speech bubbles, the marble cursor that shows where the automation acts.
  4. Finish: explanation and summary of what it did.
  5. Review: refine and save the SOP; other patterns found are offered, an agent turns them into an SOP / skill.
- Use case: apps must be allowlisted. LinkedIn mock: (A) send messages to leads from Excel, (B) post content with a few clicks.
- 2026-12-12 09:20, @Duysburg: Flow B is built as the second test case in T0018 (replaces the 09:10 teaser decision).
- Design question from @Duysburg: a constant runner over Langfuse traces + DB that mines patterns in fixed windows, so token cost is predictable and it does not loop. Answer and recommendation: section "Design note" in the storyline file.
- Live stage script stays `DEMO.md` (T0005). Learning Mode UI: T0016. Langfuse 1-minute video: T0011.

## Needs from others
- [ ] T0005 @NoFunCode: align `DEMO.md` live script with the five steps (scene order in the storyline). The storyline file is the main script for the video and wins where the two differ.
- [ ] @team: decide the window job (build as a new task, or diagram only) and who records/edits the video.

## For others
- Storyline: `docs/demo-video-storyline.md`. Each scene has a status (exists / planned / gap); check the gaps that touch your task.
- Recording: per scene with `LLM_CACHE=on`, edited together after feature freeze.
- **Terms for anything the user sees (video, UI text, pitch):** "User Routine" (not "SOP"), its steps are "Action" or "Review". Definitions: section "Terms" in the storyline.

## Log
- 09:00 created by @Duysburg's agent from the team storyline; scenes, gaps and the window-job design note in `docs/demo-video-storyline.md`
- 09:10 Flow B cut to a teaser (decision @Duysburg); need to T0010 removed
- 09:40 Flow B back in: built as the second test case in T0018; scene 5 shows it as the second routine
- 12:00 storyline file declared the main script for the video (wins over `DEMO.md`, decision @Duysburg); voice notes added: say "sweet" often, intro line "Langfuse was for us SO DOPE!"
- 12:06 terms fixed (decision @Duysburg): "User Routine" replaces "SOP" in the video (generic, not bound to Excel, built by an agent from ingested inputs evaluated in Langfuse); its steps are "Action" (Marble does it) or "Review" (user checks or approves). Section "Terms" in the storyline; scenes 5 and 6 updated
