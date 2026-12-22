# Claude Efficiency Guard 0.2.0

Global efficiency monitoring and automatic task handovers for Claude Code on Windows. The first response in a new session displays **Claude Efficiency Guard active.** After checking and saving a handover, Claude briefly reports its file path.

## Requirements

- Windows 11 with PowerShell.
- Claude Code installed and signed in; integration checked with version 2.1.280.
- Python 3.10 or later, available as `python`.
- Git for Windows, including Git Bash for command hooks.

No additional Python packages, external telemetry or separate model calls for detection are required. Writing a handover uses the normal model turn and may require one additional work round.

## Installation

Close active Claude Code sessions, extract the release ZIP, and open PowerShell in the folder containing `install.ps1`. Keep this package folder for future uninstallation. Choose **one** installation command:

```powershell
# Add context monitoring and a status line if you do not already have one:
.\install.ps1 -EnableStatusLine
```

```powershell
# Preserve an existing status line:
.\install.ps1
```

The installer refuses to overwrite an existing installation or status line. Without the integrated Guard status line, context measurements remain unavailable; automatic guidance at clear task boundaries remains available.

Use `-Python 'C:\path\python.exe'` to select an interpreter that will remain available after installation. Use `-ClaudeHome 'D:\path\to\.claude'` for a custom Claude configuration directory or a trial installation; pass the same directory when uninstalling. A normal installation in your user profile does not require administrator privileges. Permissions and sandbox settings are not changed.

If PowerShell blocks the local installer solely because of its execution policy, run it once without changing the permanent policy:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -EnableStatusLine
```

Omit `-EnableStatusLine` when preserving an existing status line. Restart Claude Code, check `/hooks`, and look for the activation message in the first response of a new session. `/claude-efficiency-guard` remains available for optional guidance and reports; automatic monitoring does not require manual skill activation.

## Existing settings and backups

Before changing anything, the installer backs up existing `settings.json` and `CLAUDE.md` files under `~/.claude/efficiency-backups/`. It merges its hook groups and adds one marked instruction block. Existing project files, permissions and model settings are preserved. JSON with comments is rejected rather than rewritten. Do not edit the configuration concurrently with installation.

## Automatic handovers

**QA is never an efficiency trade-off.** The Guard must never remove, reduce, merge away, replace or downgrade a QA role, QA agent or independent quality review to save tokens, time, cost or agent calls. QA scope, independence, staffing, model capability, rereads and verification reruns are protected. Agent counts never impose a QA budget. Read/command reuse suggestions apply only to non-QA work. Handovers preserve agreed QA work and findings; they do not replace independent QA.

At session start and on new prompts, Claude is instructed to assess clear task boundaries: the previous task is completed or explicitly parked, and the next request concerns different work. When uncertain, Claude continues the current task. Scripts recognize explicit `[new-task]` markers and introductions such as `Next task:`; Dutch aliases remain supported for compatibility. Other semantic assessment happens in the existing model turn, without a separate classifier or transcript scan.

A recent context measurement at or above 75% also requests a handover through UserPromptSubmit or PostToolUse. If the signal arrives only at Stop, or a requested handover has not been written, the Stop hook may request one additional work round. It does not repeat during an active Stop continuation. Known background tasks postpone the request. After a Write/Edit attempt on the handover path, there is no Stop retry, including when write access was denied.

Context measurements are valid for 120 seconds and apply only to the measured project. One request is issued per high-context episode; another episode can begin after context drops below 65% with the default threshold. Handover requests are separate from the limit on ordinary efficiency notices. PreCompact saves a mechanical snapshot but does not guarantee a new substantive handover: the earlier context signal is intended to prepare in advance.

Claude writes from current session knowledge to `~/.claude/efficiency/handover/<projecthash>-<sessionhash>.md`, preserving earlier tasks as separate sections. A handover records the goal, changes/files, test commands and results, open work, risks, uncertainties and next step. It distinguishes source claims from verification actually performed. A file's existence is not proof of quality or completion.

Quality remains the priority: write at a safe point, do not interrupt critical steps or skip necessary tests, security checks or reviews, check accuracy and completeness, then continue the user task. Claude never executes `/clear` or `/compact`, changes models, commits or merges on the Guard's initiative. Write permissions still apply; if access is denied, Claude provides the handover in chat without repeated write attempts. Execution and completeness still depend on model behavior and permissions.

For example: `[new-task] The previous change is complete; next I want to work on billing.` After a user-initiated `/clear`, handovers are not loaded blindly: select the correct task and validate the current working tree before continuing.

## Other monitoring

- PreToolUse advises about repeated Read ranges with unchanged metadata, previously executed shell commands and repeated agent use. All tools remain allowed; existing permission rules still decide access. Metadata does not prove unchanged content, and a repeated command does not prove a successful test.
- PostToolUse records observations. Shell commands, edits and agent results invalidate the read cache as a precaution. Coverage of direct tool calls, subagents and external changes is incomplete.
- Stop, PreCompact and SessionEnd save mechanical snapshots and reports under `~/.claude/efficiency/metrics/<sessionhash>-report.md`. These do not reconstruct substantive progress.
- The optional status line displays only context and rate-limit values supplied by Claude Code. Existing status lines are preserved and are not automatically integrated with Guard measurements.

The optional skill also covers model advice, targeted file reading, test decisions, agent use and durable project knowledge. Project instructions and necessary verification remain binding.

## Configuration and local data

`~/.claude/efficiency/config.json` defaults:

| Setting | Default | Purpose |
| --- | --- | --- |
| `context_warning_percent` | 75 | High-context threshold |
| `agent_warning_count` | 4 | Threshold for a QA-preservation reminder; never an agent limit |
| `max_notices_per_session` | 6 | Limit on ordinary notices |
| `retention_days` | 30 | Metrics and report retention |
| `auto_handover` | true | Automatic handover requests |

Restart sessions after changing persistent instructions or disabling automatic behavior.

SQLite stores observations separately by project and session. The database does not store prompts, source code, command contents or transcripts; file and command identities are hashes. Model and usage metadata are stored. Substantive handovers contain project knowledge and must not include secrets. Local OS access permissions apply.

Expired metric records and reports are removed during subsequent hook activity. Handovers and configuration backups are retained until manually removed. Hooks read at most 1 MiB of input and do not scan entire repositories or transcripts. Failures do not block work; a short message is written to stderr.

Token values are supplied snapshots, not independently measured savings or complete usage accounting. They are never summed. Costs are Claude Code estimates rather than invoices. Rate-limit values appear only when supplied; remaining prompt or token counts are not estimated.

## Upgrading and uninstalling

There is no automatic upgrade command. For an older installation, close Claude Code, save custom configuration and handovers, and run `uninstall.ps1` from the **old** package. Move any remaining `~/.claude/efficiency` and `~/.claude/skills/claude-efficiency-guard` directories to a safe backup location outside their original paths before reinstalling. The installer refuses to overwrite them. Restore only desired configuration values and handovers, without replacing new program files with old copies.

To uninstall, open PowerShell in the saved package folder:

```powershell
.\uninstall.ps1
```

Only exact Guard hook groups, its unchanged instruction block and unchanged package files are removed. Modified files, later user settings, metrics, handovers and backups are preserved. Restart Claude Code afterwards. Restoring a complete configuration backup can overwrite later changes; use it only for deliberate recovery.

## Verification

```powershell
python -m unittest -v test_guard.py
```

Tests cover advisory tool behavior, cache invalidation, concurrent sessions, snapshots without double counting, invalid input, installation conflicts, preservation of user changes, high-context requests, rearming, bounded Stop continuation, background tasks, project isolation, disabled handovers and suppression of repeated write attempts.

Live Claude Code sessions also checked automatic handovers, preservation of task sections and the activation message. High context was simulated using a supplied 80% measurement. Functional tests do not guarantee semantic detection or handover completeness in every session.

## Interface references

Checked on December 21, 2026 against locally installed Claude Code 2.1.280. Online documentation may describe newer optional fields; only available values are displayed.

- [Hooks reference](https://code.claude.com/docs/en/hooks)
- [Status line data](https://code.claude.com/docs/en/statusline)
- [Skills](https://code.claude.com/docs/en/skills)
