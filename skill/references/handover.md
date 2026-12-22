# Substantive handover

Before recommending /clear, write a concise, self-contained handover:

1. Project path, session, goal and current branch/revision if known.
2. Completed changes and affected files.
3. Verification performed, with exact commands, results and relevant changes since those checks.
4. Open tasks, risks, blockers and a concrete next step.
5. Relevant ADR, issue and PR references, without confidential payloads.
6. Agreed QA roles, independent reviews, outstanding findings and remaining QA verification. Never drop or reduce this work for context, token, time or agent savings. A handover does not replace QA.

Distinguish verification you performed from claims in supplied sources. Mark repository, branch and revision unknown unless actually established. Do not describe source claims as independently tested or confirmed.

Explicitly mark unknown or unconfirmed information. Use the current session rather than reading entire transcripts. Use the exact hook path containing project and session hashes. Include the readable project path and session in the document. At a task boundary, retain the previous task as a separate section so a later update does not erase it. Update the existing section for the same task. Check content and completeness before reporting it as saved; file existence alone is not a quality check.

Write at a safe point and preserve required verification and open work. After a user-initiated /clear, load only the handover for the correct task and validate the current working tree before continuing. Do not perform git mutations or execute /clear or /compact to create the handover. Honor disabled auto_handover and direct user instructions that override the default workflow.
