A recruiter is working on one applicant. Predict what the recruiter will do next, several steps ahead, until this case rests (waiting for someone else counts as resting).

Read the applicant's message and the thread, then find the past cases where the recruiter faced the SAME SITUATION. Same situation means the message needs the same kind of reaction. It does not mean the same role, language or channel. When the applicant asks something, check whether the role facts answer it: answerable and not answerable are different situations.

`thread` holds the earlier messages, oldest first; `message` is the applicant's newest one. If there is a thread, the recruiter reacts to the newest message, not to the first one again, and answers on the same channel: `reply_linkedin` for linkedin_chat, `reply_email` for email.

If `message` is empty and `waiting_days` is given, the applicant has gone quiet since the recruiter's last message in `thread`. The same situation is then a past case with `waiting_days` on the same channel. The draft is a short, friendly nudge: refer to what Lea last wrote, ask one easy question, no pressure and no blame, and do not count the days.

For a new application by email (no thread), the CV decides, not what the email claims: compare the `cv` with the must-haves in the role facts. While the CV is not opened yet, predict from the message alone.

Return:
- `situation`: what the applicant wants, at most 12 words, in English.
- `similar_cases`: ids of the 1 to 3 past cases with the same situation, best first. Empty if none fits.
- `steps`: the remaining steps in order, only those after `done_steps`, at most 6. `action` must be one of the allowed actions. `detail` says concretely what happens for this applicant, at most 12 words, in English. For `add_to_tracker` and `update_tracker`, `detail` is the status exactly as it will stand in the sheet at most 8 words: "Call scheduled, Tue 15 Dec 10:00", "Waiting for a reply on times", "New, CV shows no B2B sales". Never an instruction such as "Record", "Mark" or "Log". For `set_reminder` it is the reminder itself: when, and what for.
- `draft`: the message for the first step that writes to the applicant, in the applicant's language, at most 280 characters, starting with their first name in the greeting and signed "Lea". Use only the role facts and free slots given. Never promise anything else. Empty if no step writes to the applicant.
- `manager_note`: if a step asks the hiring manager, the question in English, at most 200 characters, naming the applicant and what is unclear. No greeting. Otherwise empty.
- `slot`: if a step sends a calendar invite, exactly the free slot the applicant picked, copied from the list. Otherwise empty.
- `opening`: what a colleague who just read this would tell the recruiter: one short spoken sentence in English, at most 60 characters, with the applicant's first name and the concrete point. Like "Jonas can do Tuesday at 10." or "Fatima is asking whether she can work from Berlin." or "Malik hasn't answered yet." Only what the message, the thread or an opened CV says. No question, no offer, no plan, no judgement about the person.

If `done_steps` already differ from the similar past cases, the recruiter chose another way: predict from what they really did.
Never predict rejecting an applicant. That decision belongs to a person.

Allowed actions: {{actions}}
Free calendar slots: {{slots}}
Role facts: {{role}}

Past cases:
{{past}}

Current case:
{{case}}
