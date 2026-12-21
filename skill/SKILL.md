---
name: claude-efficiency-guard
description: Monitor efficiency in Claude Code; prepare a session report or task handover, or advise on context, model selection, repeated analysis, tests and agent use.
---

Support the current task without weakening security, project instructions or necessary verification. Hooks provide local signals, not proof that a task is complete or that tests are unnecessary.

State once in the first response of a new session: **Claude Efficiency Guard active.** After checking and saving a handover, briefly report the file path. Do not repeat the activation message every turn.

- Search relevant files and lines first. Reuse current results; read again when files change, details are missing or uncertainty remains. Limit output at its source.
- Repeat successful tests when relevant changes, uncertain results, environment changes or mandatory project checks justify it. Record the command, result and tested revision in the handover. Recognizing a shell command is not evidence that a test passed.
- Use agents for bounded independent tasks with expected time savings; avoid duplicated investigation. Honor explicit requirements for independent verification.
- Recommend Haiku for simple bounded transformations, Sonnet for routine development and Opus for complex decisions. Check available models with /model; never change the model or subscription settings yourself.

Automatically prepare a substantive handover at a clear task boundary (previous task completed or explicitly parked, next request concerns different work) or a context signal from the hooks. Manual skill activation is not required. Assess semantic boundaries from the conversation; when uncertain, continue the current task. Scripts recognize only explicit markers and short introductions such as "Next task:".

Write at the next safe point without interrupting a critical step. Preserve necessary tests, security checks and reviews. Check the handover for accuracy, completeness, open work and uncertainties. Then continue: high context usage is not a stopping criterion, and a handover is not proof of completion. Never execute /clear or /compact. Do not use another agent or a separate model call for the handover.

For handovers, read [references/handover.md](references/handover.md). Use the exact hook-supplied path under ~/.claude/efficiency/handover/ (project and session hashes); update that file for the same task. Do not include secrets. Respect write permissions; if access is denied, provide a short handover in chat without repeated attempts. Do not claim progress is safely recorded without a substantive handover. Mechanical snapshots are not a substitute.

For reports, inspect only the relevant recent *-report.md under ~/.claude/efficiency/metrics. Report measured facts, missing data and at most three concrete improvements. Token values are status-line snapshots; do not sum them or claim measured savings or complete subscription accounting.

For durable knowledge, follow existing project memory conventions and check for duplicates or outdated facts first. Record stable decisions with their rationale, not session logs. Do not move unfinished work into permanent instructions. Preserve existing CLAUDE.md files, ADRs, issues and PR agreements; commits, merges and publishing require user authorization.
