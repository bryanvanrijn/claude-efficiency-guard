# Claude Efficiency Guard 0.9.0

Version 0.9.0 adds independent programming QA, reversible on/off controls and a visual status indicator. The source checkout is the installation source for this version; the older release download below is still 0.8.0 until a release is published.

## On, off and status

Run these commands in PowerShell after installation or upgrade to 0.9.0:

```powershell
$guard = Join-Path $env:USERPROFILE '.claude/efficiency/control.py'
python $guard off
python $guard on
python $guard status
```

Alternatively use `./guard-control.ps1 off`, `on` or `status` from the saved package. Use `--data-dir` on the Python command or `-ClaudeHome` on the wrapper for a custom installation. No uninstall/reinstall is needed. Settings, resource configuration, measurements, QA records and handovers remain intact. Automatic Guard work stops at the next hook dispatch; restart Claude Code to discard already loaded instructions and refresh available skills/reviewers. Existing running tools or agents are not cancelled, and other project QA rules remain binding.

The integrated status line shows **🟢 Guard ON** or **⚪ Guard OFF**, plus **✅ QA passed**, **⏳ QA pending/stale**, or **⚠ QA blocked/unavailable**. Idle is explicitly labeled. A pass is tied to the current reviewed Git snapshot, not inferred from tool counts. When off, only the lightweight OFF indicator runs; no metrics or automatic QA are recorded. Color/emoji appearance depends on the terminal; the ON/OFF words remain readable. An existing user status line is never overwritten; include the Guard status command in it yourself if desired, or select `-EnableStatusLine` during a fresh installation when no line exists.

## Independent QA for programming

The dedicated `efficiency-qa` reviewer checks the original request and all agreed requirements against final code, project architecture, error paths, security and actual test evidence. It must identify omitted scope, placeholders, hidden deferrals, hardcoded mock results and weakened tests. The implementer fixes findings and requests a fresh review. Every requirement needs evidence; unknown/failed checks or unresolved findings prevent approval. This supplements rather than replaces project-specific QA.

Register the full scope with `qa.py begin --project <root> --session <hook-supplied-id> --requirements <JSON-array-file>`. Use `amend` to add requirements and `status` to inspect the result. The skill guides Claude through registration and reviewer invocation. Approval is recorded only from a matching observed reviewer lifecycle, never from a parent-side approval command. Edits and changed Git snapshots invalidate approval. [Complete QA workflow and limits](skill/references/qa-workflow.md).

Missing QA at Stop requests one corrective continuation per change generation. It deliberately avoids an infinite stop loop if permissions or user decisions block progress; stopping after that does not imply approval. The status remains unapproved, and Claude must report incomplete work. This is a workflow guard, not a proof of arbitrary correctness or a tamper-proof boundary. The reviewer consumes normal model usage; it is not a free deterministic test runner.

## In-place upgrade

Close Claude Code sessions, keep the current installation on, and run from the new extracted package or checkout:

```powershell
python .\setup_guard.py upgrade
```

Use `--claude-home <path>` for a custom location. Upgrade preserves configuration and history, backs up affected files, replaces only recognized unchanged package files and Guard-owned hooks/instructions, and refuses modified or colliding user files. Restart Claude Code afterward. The new on/off controls do not require any further installation.

Version 0.8.0 includes pluggable resource admission, shared build slots, per-project quality measurements and unconditional QA protection. [Download the installation package](https://github.com/bryanvanrijn/claude-efficiency-guard/releases/download/v0.8.0/claude-efficiency-guard-0.8.0.zip), extract it completely and run the installer from the extracted folder. Alternatively, use the repository checkout:

```powershell
git clone https://github.com/bryanvanrijn/claude-efficiency-guard.git
cd claude-efficiency-guard
```

Then select the installation parameters below. Resource adapters remain opt-in in the public default configuration.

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

## Optional resource adapters and shared build slots

Resource admission is **opt-in and pluggable**. The public default enables no adapters and changes no container configuration. The core provides host checks and atomic slots shared across Claude projects using the same global installation. Provider modules interpret commands and supply resource reservations. Docker is the first adapter; other adapters can be added without editing the scheduling core.

For a new installation, explicitly enable Docker and pass thresholds:

```powershell
.\install.ps1 -ResourceProviders docker -BuildSlots 1 -StartupSlots 1 `
  -MinFreeMemoryGB 4 -MaxCpuPercent 85
```

Add `-EnableStatusLine` only if you also want a new status line and do not already have one. Use the existing upgrade instructions for installed copies: the installer does not overwrite an existing installation. Threshold arguments take effect when a resource provider is selected.

| Parameter | Default | Meaning |
| --- | --- | --- |
| `-ResourceProviders` | none | Explicit provider module names, for example `docker` |
| `-BuildSlots` | 1 | Maximum simultaneous admitted build invocations across projects |
| `-StartupSlots` | 1 | Maximum simultaneous admitted container-start invocations |
| `-MinFreeMemoryGB` | 4 | Minimum host memory headroom; also respects the percentage below |
| `-MaxCpuPercent` | 85 | Refuse new managed work at or above this sampled host CPU load |

The installed `config.json` supports provider-specific options:

```json
{
  "resource_guard": {
    "enabled": true,
    "providers": [{
      "name": "docker",
      "options": {
        "max_container_memory_gb": 2,
        "max_container_cpus": 2,
        "build_reservation_gb": 2,
        "build_reservation_cpus": 2,
        "engine_headroom_gb": 1.5,
        "engine_reserved_cpus": 1
      }
    }],
    "build_slots": 1,
    "startup_slots": 1,
    "min_free_memory_gb": 4,
    "min_free_memory_percent": 20,
    "max_cpu_percent": 85
  }
}
```

Host memory headroom is the greater of the configured GiB and percentage of total physical memory. Outstanding reservations are also deducted, conservatively. The Docker adapter separately checks the engine's RAM and CPU capacity, committed running-container limits and other active reservations against that engine. A 32 GiB host may still have only an 8 GiB Docker VM; the host total is never substituted for the engine budget.

### Docker admission policy

Recognized direct `docker build`, `docker run` and Compose build/up operations must pass admission before their tool call runs. For example, `docker run --memory 1g --cpus 1 example-image` declares bounded limits. The adapter does not add limits automatically: undersized limits can break a workload and require an explicit configuration decision. Compose services must declare `mem_limit`/`cpus` or matching deployment limits. Existing unbounded containers make aggregate budgeting unknown, so new managed work is refused until their limits are addressed with approval. Nothing automatically stops, resizes or removes an existing container, process, volume or network.

Run one direct managed operation per **foreground tool call**. Detached containers (`docker run -d`, `docker compose up -d --no-build`) remain running after their startup slot is released; subsequent admissions account for their declared limits. Compose up must use `--no-build`, or explicit `--build` with global `--parallel 1`, to prevent implicit builds bypassing slots. Compose builds require `docker compose --parallel 1 build`; combined up/build operations reserve both slot types. Shell chains, substitutions, dynamic scaling, custom Buildx builders, Compose run, unsupported run flags and direct start/restart without target-aware planning require an adapter extension. Legacy `docker-compose`, unsupported platforms and unavailable engine/configuration inspection are refused rather than guessed. Compose requires the Compose v2 plugin; installing Docker CLI alone does not provide it.

If capacity is denied, wait for a meaningful capacity change or arrange approved resources. Do not retry in a tight loop, hide the command in a script, bypass the adapter or omit QA. Slot limits schedule resource work; they never reduce QA scope, staffing, model quality or independent verification.

### Slot status and recovery

```powershell
$resourceTool = Join-Path $env:USERPROFILE '.claude/efficiency/resources.py'
python $resourceTool status
# Only after explicitly confirming the operation AND its child work have ended:
python $resourceTool release --token '<tool-use-id>' --confirmed-idle
```

Completion and ordinary tool failure release the matching session/tool lease. Interrupted or background work may retain a lease; never clear it merely because it looks old. Leases do not auto-expire while a build could still be active. Manual release removes only a reservation, never a container. Local state is retained under `resource-state/` and excluded from Git.

### Extending the adapter system

Add a trusted local module under `resource_providers/` implementing `matches(command)` and `plan(command, cwd, options, runner)`. Return a `resources.Request` describing build/start slots, memory and optional provider-pool memory/CPU budgets; raise `ResourceBusy` when a safe plan cannot be established. Enable it by module name in `providers`. Names cannot be filesystem paths or arbitrary shell commands. Modules are executable trusted code and must be reviewed before enabling; no remote plugins are fetched automatically. [Adapter contract and limitations](skill/references/resource-guard.md).

**Limits of protection:** this is admission control, not continuous host supervision or an OS security boundary. Existing jobs and unrelated programs can consume more resources after a sample. Build reservations are budgeting estimates, not hard BuildKit memory/CPU caps. CPU is sampled briefly. Shell aliases, scripts, direct terminals, another global config directory and unsupported execution surfaces are not fully intercepted. Use hard workload/engine limits alongside the Guard; do not assume it guarantees that the machine cannot run out of resources. Stop/down cleanup commands are not resource-admission operations; existing user permissions still apply.

## Automatic handovers

**QA is never an efficiency trade-off.** The Guard must never remove, reduce, merge away, replace or downgrade a QA role, QA agent or independent quality review to save tokens, time, cost or agent calls. QA scope, independence, staffing, model capability, rereads and verification reruns are protected. Agent counts never impose a QA budget. Read/command reuse suggestions apply only to non-QA work. Handovers preserve agreed QA work and findings; they do not replace independent QA.

At session start and on new prompts, Claude is instructed to assess clear task boundaries: the previous task is completed or explicitly parked, and the next request concerns different work. When uncertain, Claude continues the current task. Scripts recognize explicit `[new-task]` markers and introductions such as `Next task:`; Dutch aliases remain supported for compatibility. Other semantic assessment happens in the existing model turn, without a separate classifier or transcript scan.

A recent context measurement at or above 75% also requests a handover through UserPromptSubmit or PostToolUse. If the signal arrives only at Stop, or a requested handover has not been written, the Stop hook may request one additional work round. It does not repeat during an active Stop continuation. Known background tasks postpone the request. After a Write/Edit attempt on the handover path, there is no Stop retry, including when write access was denied.

Context measurements are valid for 120 seconds and apply only to the measured project. One request is issued per high-context episode; another episode can begin after context drops below 65% with the default threshold. Handover requests are separate from the limit on ordinary efficiency notices. PreCompact saves a mechanical snapshot but does not guarantee a new substantive handover: the earlier context signal is intended to prepare in advance.

Claude writes from current session knowledge to `~/.claude/efficiency/handover/<projecthash>-<sessionhash>.md`, preserving earlier tasks as separate sections. A handover records the goal, changes/files, test commands and results, open work, risks, uncertainties and next step. It distinguishes source claims from verification actually performed. A file's existence is not proof of quality or completion.

Quality remains the priority: write at a safe point, do not interrupt critical steps or skip necessary tests, security checks or reviews, check accuracy and completeness, then continue the user task. Claude never executes `/clear` or `/compact`, changes models, commits or merges on the Guard's initiative. Write permissions still apply; if access is denied, Claude provides the handover in chat without repeated write attempts. Execution and completeness still depend on model behavior and permissions.

For example: `[new-task] The previous change is complete; next I want to work on billing.` After a user-initiated `/clear`, handovers are not loaded blindly: select the correct task and validate the current working tree before continuing.

## Per-project quality measurements

The local `quality.py` CLI records QA findings before delivery, escaped bugs after delivery and actual rework minutes per project and release. Reports include bug identities, evidence references, the portion of rework associated with escaped bugs, and data-coverage gaps. The skill records only facts available in the active task; existing projects are not filled with guessed historical data.

```powershell
$qualityTool = Join-Path $env:USERPROFILE '.claude/efficiency/quality.py'
python $qualityTool report --all
python $qualityTool report --project 'C:/Projects/example' --format json
```

Use the same canonical project root for every entry; symlinks are resolved, while different checkouts remain separate unless you explicitly use the same root. [Recording instructions and examples](skill/references/quality-measurement.md) cover confirmed findings, actual delivery, escaped bugs, work logs, explicit coverage cutoffs and audited corrections.

Recorded observations are not complete totals. Unreviewed coverage is **unknown**, never a confirmed zero. Each confirmed total applies only through its stated cutoff; later observations are still shown. Minutes must be actual, confirmed work, not estimates. Counts alone do not prove better quality without comparable scope, time windows and a baseline. These measurements never justify reducing QA roles or independent review.

Quality data is retained under `~/.claude/efficiency/quality/quality.sqlite3`, separately from temporary efficiency metrics. It is preserved by uninstall and excluded from Git. No network calls or external telemetry are made. Do not include secrets in references. Back up the database while quality commands and Claude sessions are closed.

## Efficiency observations

- PreToolUse advises about repeated Read ranges with unchanged metadata, previously executed shell commands and repeated agent use. All tools remain allowed; existing permission rules still decide access. Metadata does not prove unchanged content, and a repeated command does not prove a successful test.
- PostToolUse records observations. Shell commands, edits and agent results invalidate the read cache as a precaution. Coverage of direct tool calls, subagents and external changes is incomplete.
- Stop, PreCompact and SessionEnd save mechanical snapshots and reports under `~/.claude/efficiency/metrics/<sessionhash>-report.md`. These do not reconstruct substantive progress.
- The optional status line displays only context and rate-limit values supplied by Claude Code. Existing status lines are preserved and are not automatically integrated with Guard measurements.

The optional skill also covers model advice, targeted file reading, test decisions, agent use and durable project knowledge. Project instructions and necessary verification remain binding.

## Configuration and local data

`~/.claude/efficiency/config.json` defaults:

| Setting | Default | Purpose |
| --- | --- | --- |
| `enabled` | true | Master switch, managed with control.py on/off |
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

Prefer the in-place upgrade command above. If an old or customized installation cannot be reconciled, close Claude Code and retain a backup before using the old package's uninstaller. Never restore old program files over a new installation. Use on/off for a temporary pause; uninstall is only for removal.

To uninstall, open PowerShell in the saved package folder:

```powershell
.\uninstall.ps1
```

Only exact Guard hook groups, its unchanged instruction block and unchanged package files are removed. Modified files, later user settings, metrics, handovers and backups are preserved. Restart Claude Code afterwards. Restoring a complete configuration backup can overwrite later changes; use it only for deliberate recovery.

## Verification

```powershell
python -m unittest discover -v
```

Tests cover advisory tool behavior, cache invalidation, concurrent sessions, snapshots without double counting, invalid input, installation conflicts, preservation of user changes, high-context requests, rearming, bounded Stop continuation, background tasks, project isolation, disabled handovers and suppression of repeated write attempts.

Live Claude Code sessions also checked automatic handovers, preservation of task sections and the activation message. High context was simulated using a supplied 80% measurement. Functional tests do not guarantee semantic detection or handover completeness in every session.

## Interface references

Checked on December 21, 2026 against locally installed Claude Code 2.1.280. Online documentation may describe newer optional fields; only available values are displayed.

- [Hooks reference](https://code.claude.com/docs/en/hooks)
- [Status line data](https://code.claude.com/docs/en/statusline)
- [Skills](https://code.claude.com/docs/en/skills)
