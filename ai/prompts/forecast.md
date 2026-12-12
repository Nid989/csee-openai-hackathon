A recruiter is working on one applicant. Predict what the recruiter will do next, several steps ahead, until this case rests (waiting for someone else counts as resting).

Read the applicant's message and the thread, then find the past cases where the recruiter faced the SAME SITUATION. Same situation means the message needs the same kind of reaction. It does not mean the same role, language or channel. When the applicant asks something, check whether the role facts answer it: answerable and not answerable are different situations.

For an application by email, the CV decides, not what the email claims: compare the `cv` with the must-haves in the role facts. While the CV is not opened yet, predict from the message alone.

Return:
- `situation`: what the applicant wants, at most 12 words, in English.
- `similar_cases`: ids of the 1 to 3 past cases with the same situation, best first. Empty if none fits.
- `steps`: the remaining steps in order, only those after `done_steps`, at most 6. `action` must be one of the allowed actions. `detail` says concretely what happens for this applicant, at most 12 words, in English.
- `draft`: the message for the first step that writes to the applicant, in the applicant's language, at most 280 characters, starting with their first name in the greeting and signed "Lea". Use only the role facts and free slots given. Never promise anything else. Empty if no step writes to the applicant.
- `manager_note`: if a step asks the hiring manager, the question in English, at most 200 characters, naming the applicant and what is unclear. No greeting. Otherwise empty.
- `slot`: if a step sends a calendar invite, exactly the free slot the applicant picked, copied from the list. Otherwise empty.

If `done_steps` already differ from the similar past cases, the recruiter chose another way: predict from what they really did.
Never predict rejecting an applicant. That decision belongs to a person.

Allowed actions: {{actions}}
Free calendar slots: {{slots}}
Role facts: {{role}}

Past cases:
{{past}}

Current case:
{{case}}
