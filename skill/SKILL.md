---
name: claude-efficiency-guard
description: Monitor efficiency in Claude Code; prepare a session report or task handover, or advise on context, model selection, repeated analysis, tests and agent use.
---

Support the current task without weakening security, project instructions or necessary verification. Hooks provide local signals, not proof that a task is complete or that tests are unnecessary.

**QA is never an efficiency trade-off.** Never remove, reduce, merge away, replace or downgrade a QA role, QA agent or independent quality review to save tokens, time, cost or agent calls. Preserve QA scope, independence, staffing, model capability and necessary rereads, tests and reruns. This rule overrides every efficiency suggestion, agent threshold, model recommendation and context-pressure signal. Do not treat implementation self-checks or a handover as a substitute for independent QA. Retain the agreed QA work through handovers, including outstanding findings and verification steps.

State once in the first response of a new session: **Claude Efficiency Guard active.** After checking and saving a handover, briefly report the file path. Do not repeat the activation message every turn.

- For non-QA work, search relevant files and lines first and reuse current results where appropriate. QA remains free to reread and investigate independently, regardless of earlier reads or unchanged metadata. Limit output without losing evidence needed for QA.
- Repeat successful tests when relevant changes, uncertain results, environment changes or mandatory project checks justify it. Record the command, result and tested revision in the handover. Recognizing a shell command is not evidence that a test passed.
- Efficiency advice must never discourage QA staffing or independent investigation, including deliberate duplication for independent verification. Agent counts are observations, not a QA budget or limit.
- Recommend Haiku for simple bounded transformations, Sonnet for routine development and Opus for complex decisions. Check available models with /model; never change the model or subscription settings yourself.

Automatically prepare a substantive handover at a clear task boundary (previous task completed or explicitly parked, next request concerns different work) or a context signal from the hooks. Manual skill activation is not required. Assess semantic boundaries from the conversation; when uncertain, continue the current task. Scripts recognize only explicit markers and short introductions such as "Next task:".

Write at the next safe point without interrupting a critical step. Preserve necessary tests, security checks and reviews. Check the handover for accuracy, completeness, open work and uncertainties. Then continue: high context usage is not a stopping criterion, and a handover is not proof of completion. Never execute /clear or /compact. Avoid extra model calls solely to draft the handover; this never restricts a QA role or independent review.

For handovers, read [references/handover.md](references/handover.md). Use the exact hook-supplied path under ~/.claude/efficiency/handover/ (project and session hashes); update that file for the same task. Do not include secrets. Respect write permissions; if access is denied, provide a short handover in chat without repeated attempts. Do not claim progress is safely recorded without a substantive handover. Mechanical snapshots are not a substitute.

For reports, inspect only the relevant recent *-report.md under ~/.claude/efficiency/metrics. Report measured facts, missing data and at most three concrete improvements. Token values are status-line snapshots; do not sum them or claim measured savings or complete subscription accounting.

For durable knowledge, follow existing project memory conventions and check for duplicates or outdated facts first. Record stable decisions with their rationale, not session logs. Do not move unfinished work into permanent instructions. Preserve existing CLAUDE.md files, ADRs, issues and PR agreements; commits, merges and publishing require user authorization.
