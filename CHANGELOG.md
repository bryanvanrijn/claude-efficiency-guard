# Changelog

## 0.8.0 - 2026-12-22

- Publish resource adapters and quality measurements in the installation package. Add a shared version identifier, installer manifest version and `--version` to local command-line tools.

- Add opt-in resource adapters, cross-project build/start slots, Windows/Linux host admission checks, shared provider budgets and explicit recovery of retained leases. Include a conservative Docker adapter requiring bounded workloads, and installer parameters for provider/slot/headroom selection. Preserve QA and never automatically stop or resize existing workloads.

- Add local per-project/per-release QA findings, escaped bugs and actual rework measurement with evidence references, stable IDs, delivery chronology, explicit coverage cutoffs and audited corrections. Keep missing coverage unknown and quality history separate from expiring efficiency data. Integrate recording and reporting into the skill without external telemetry or QA reductions.

## 0.2.0 QA policy update - 2026-12-22

- Make QA protection unconditional: never reduce a QA role, QA agent or independent review for efficiency. Exempt QA rereads and verification reruns from reuse advice; replace agent-count restrictions with a QA-preservation reminder. Carry QA roles and outstanding findings into handovers.

## 0.2.0 - 2026-12-21

- Automatic substantive handover instructions at clear task boundaries and high context usage, with semantic assessment in existing model turns.
- Project- and session-specific paths, one request per high-context episode, and bounded Stop continuation with loop protection.
- Preserve necessary tests, open work and uncertainties; never reset context automatically.
- Activation message in the first response of a new session and confirmation after checking and saving a handover.
- No repeated write attempts after a Write/Edit attempt; distinguish source claims from verification performed.
- Additional tests and a backed-up global installation update.
- English-language refresh of the README, skill instructions, handover reference, runtime messages, installer output and release package. Dutch task-boundary aliases remain supported for compatibility.

## 0.1.0 - 2026-12-21

Initial version: personal Claude Code skill, local advisory hooks, optional status line, SQLite session observations, mechanical snapshots and reports, substantive handover instructions, configuration merging with backups and conservative uninstallation. No autonomous context resets or automatic test exclusion.
