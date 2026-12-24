# Independent programming QA

The Guard installs the `efficiency-qa` custom subagent in `~/.claude/agents/`. It inherits the current model and ordinary permissions. It receives Read/Grep/Glob/Bash tools, not Edit/Write. Bash can still modify files, so this is a role separation, not an OS sandbox. The reviewer must inspect rather than implement. Existing QA roles and project checks remain binding.

## Start and maintain scope

Before programming, translate the original request and all subsequent agreements into complete observable requirements. Include behavior, architecture/integration constraints and appropriate tests; do not silently reduce the scope. Save a JSON array of strings outside the reviewed working tree, for example in the session's Guard data folder. Do not include secrets.

```powershell
$qa = Join-Path $env:USERPROFILE '.claude/efficiency/qa.py'
python $qa begin --project 'C:/Projects/example' --session '<hook-supplied-session-id>' --requirements 'C:/path/requirements.json'
```

The hook supplies the current session ID. Do not guess it. Registration returns a task ID and requirement IDs. An unfinished registered task cannot be overwritten by starting another task; preserve its open work. When the user adds scope, use `amend` with a JSON array of additional requirements. This retains existing requirements and invalidates earlier approval. Scope removal requires resolving the original task with the user; do not discard it merely to obtain a pass.

## Review and repair

1. Implement all agreed behavior, including necessary integration, configuration and error handling. Run meaningful project checks on the final code.
2. Invoke the `efficiency-qa` Agent with the original user request, subsequent agreements, project root, changes and test commands/results. Let the independent reviewer read the actual code and investigate freely. Do not give it a preselected passing verdict.
3. The SubagentStart hook supplies the registered task and captures the worktree snapshot. The reviewer returns the structured report described in its agent instructions as its final response, not a SubagentHandback tool message.
4. The SubagentStop hook accepts only an observed matching reviewer/task, complete per-requirement evidence, successful checks, complete scope and no open findings. A missing, malformed, failed or blocked report is never a pass. Reviewer invocation alone is insufficient.
5. Fix findings and run relevant checks again. New edits, changed requirements or a changed Git snapshot invalidate approval. Invoke a fresh independent reviewer; do not self-certify its fixes.

If the platform cannot invoke the reviewer, permissions prevent checks or a dependency is unavailable, state the specific blocker and report the task incomplete. Never bypass it, invent a test result or narrow requirements. The Stop hook requests one corrective continuation per observed change generation and then avoids a stop loop. This is not permission to claim completion: status remains pending/blocked until review passes. The Guard cannot force an LLM to be truthful or prove arbitrary program correctness.

## State and limits

```powershell
python $qa status --project 'C:/Projects/example' --session '<session-id>'
```

QA records are local to canonical project directory and parent session under `efficiency/qa-gate/`; earlier task records are retained. The status line distinguishes idle, pending, passed, blocked, stale and unavailable. A live snapshot is rechecked before a passed indicator is displayed.

Snapshot coverage: initialized Git repository, HEAD, staged/unstaged diff and non-ignored untracked content. Ignored/generated files, nested submodules and external dependencies are outside that snapshot; the reviewer must verify relevant artifacts separately. Git snapshot failures or oversized diffs/files cannot produce a pass. This is a local workflow check, not a tamper-proof security boundary; anyone with write access to the state/configuration can alter it. The parent cannot approve through a CLI, but local files are not immutable.

Automatic edit/shell observation depends on Claude's hooks. Unsupported tool surfaces and out-of-session changes are only visible if they affect the next Git snapshot. A session started with hooks disabled is outside this guard. The original task scope and runtime correctness remain semantic reviewer judgments. Model-generated evidence is not an independent test runner.

Off disables all Guard hooks, QA reminders and automatic handovers immediately at hook dispatch. Skills, agent definition and the marked instructions are parked/restored by the control command for new sessions. Already loaded instructions require a Claude Code restart. Off does not disable project QA rules, stop existing agents, cancel a build, delete leases or kill processes. Never use off automatically to bypass a resource denial or incomplete review.
