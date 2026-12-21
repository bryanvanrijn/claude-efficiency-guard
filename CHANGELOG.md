# Changelog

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
