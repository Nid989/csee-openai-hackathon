# Langfuse challenge video, 60 seconds (T0011 WP-6)

Recording is human work (QuickTime / Cmd-Shift-5, window at 1440x900, browser zoom 110 %, Do Not
Disturb on). Deliverable: file in the submission and the link in `DEMO.md` (ask T0005). Judged on
(1) fit to our problem, (2) real improvement of the app or UX. Judge focus: agent failures.

**One sentence of the story:** the pet asks before it acts, so the user's choice and edits are free
eval signals; we found a generic first message through them, fixed the prompt, and the score went up.

## Prepare (do before pressing record, 20 minutes)
1. `uv run python -m evals.run_experiment` once (50 leads x v1 and v2, a few cents on `gpt-6-luna`).
   Open Langfuse -> Datasets -> `leads-50` -> Runs, select both runs, keep this tab.
2. Pick the failure from real data, do not invent it. Candidates, in order of how well they show:
   - a `draft-messages` trace with `message_personalised` low (0.3) and `message_edited = true`
     (Traces -> filter name `draft-messages`, order by score);
   - an `explain-run` trace where `false_success_claim` fired (summary says all done, one row
     was handed back or failed) next to `run_success_rate` < 1;
   - a session where `user_choice = not_now` after a `gate` that said `offer`.
3. Run the fixture flow live once so the session is fresh: `PET_REPLAY=brain/tests/fixtures/two-leads.jsonl PET_FAKE_EXECUTOR=1 uv run python -m brain` plus the pet, click Accept, edit one draft, approve. Keep that session open in a second tab (Sessions -> newest).
4. Fix the prompt (`ai/prompts/plan.md` <- `evals/prompts/draft_v2.md`, or whatever the data says),
   rerun the experiment, confirm the score moved. The fix and the "after" run exist before recording.
5. Hide keys: the tabs must not show Settings -> API Keys. Rehearse once with a stopwatch.

## Shot list
| Time | Screen | Say (about 2.5 words per second) |
|---|---|---|
| 0-8 s | Pet suggestion on the demo Mac: "You did this for 2. Do the other 8?" | "Our pet watches you work and offers to finish the routine. Every suggestion is one Langfuse trace." |
| 8-20 s | Langfuse Sessions -> the watch period: traces `pet-suggestion` (children `detect-pattern`, `gate`), `draft-messages`, `run-skill`, `explain-run` in one session. Scores panel: `user_choice = do_all`, `message_edited = true`, `edit_ratio`, `run_success_rate`. | "One watch period is one session. The user's click and their edit of our draft are scores, for free. Here the user rewrote the message." |
| 20-32 s | The failing `draft-messages` trace: `message_personalised = 0.3`; open the generation, show input row and the generic output; point at the cost of the step. | "The judge agrees: generic, one sentence for everyone. The cause is in the prompt: it copies the template. This step costs a fraction of a cent." |
| 32-45 s | Datasets -> `leads-50` -> Runs: compare `draft-v1` and `draft-v2` side by side, `message_personalised` up, `draft_valid`, `no_injection_follow`, `no_leak` unchanged or better; 50 leads incl. umlauts, same name twice, injection notes. | "We fixed the prompt and ran it on 50 real and hard leads. Personalisation goes from 0.xx to 0.yy, and the security checks hold." |
| 45-55 s | Trace of the new draft, session of the new run: `user_choice = do_all`, `message_edited = false`, `secret_in_prompt` visible on the right traces. | "Same fixture, no edit this time. Secrets in prompts are scored before every call." |
| 55-60 s | Title card or the Scores page. | "Users' reactions are our eval set." |

## Rules of the cut
- Under 60 s; if the Langfuse page loads slowly, cut the 32-45 s block to the comparison table only.
- Show real numbers from your run, say them out loud; do not read the placeholders above.
- Never show the `.env`, the API keys page or the OpenAI connection form.
- Backup: record the Langfuse part from screenshots if the network fails; the story still holds.

## What was verified before this script was written
- Trace shape and score placement: `uv run python -m evals.trace_shape` (also a test).
- Experiment smoke on 5 leads (v1 0.54 vs v2 0.50 on `message_personalised`): the first v2 prompt
  did not beat v1 there, so decide on the 50-lead run, not on the smoke. If v2 does not win, say
  so in the video and show the check that stopped a bad change; that is also "real improvement".
