# Evidence-based quality measurement

Use the installed `quality.py` CLI for durable local measurement per canonical project root and delivery/release. There is no automatic GitHub import or inference from tool output. Use evidence from the active task, tracker, QA report or explicit user confirmation. A failed test alone is not necessarily a distinct confirmed bug. Ask for missing release attribution or actual time rather than inventing it; do not block unrelated work on missing metrics.

## Record types

- `finding`: confirmed QA bug discovered before delivery; subject is the stable bug ID.
- `delivery`: actual delivery timestamp for this release. A commit, passing build or handover alone does not establish delivery.
- `escape`: confirmed bug discovered at or after delivery, attributed to that delivered release. Record delivery first. A known pre-delivery bug may also escape; reports flag this overlap.
- `rework`: actual positive minutes spent fixing, retesting or responding to a recorded bug. Record separate work-log entries with unique IDs. Do not estimate time from session duration, tokens or commit timestamps. Rework may occur before or after delivery; reports show the portion linked to escaped bugs separately.
- `coverage`: explicit confirmation that the relevant `qa`, `escapes` or `rework` records have been reviewed and captured through `--at`. Never auto-confirm coverage from an empty tracker, successful tests or a lack of observations.
- `void`: correction retaining the audit trail; subject is the event ID being withdrawn. Supply the correction reference and actual correction time. Void dependent work logs before removing the last observation of a bug; void escaped bugs before their delivery event. Then use a new event ID for corrected data.

Use exact occurrence timestamps with timezones (`2026-01-01T10:00:00Z`). `--at` defaults to now only when recording a current observation. Never invent retrospective times. Event IDs are unique across the project; include release/type/source identity, for example `r1-qa-42`. Exact replays with the same timestamp are idempotent. Conflicting reuse of an ID and repeated bug/category observations are rejected.

## CLI examples

Use the executable/path supplied by the SessionStart hook, or in PowerShell:

```powershell
$qualityTool = Join-Path $env:USERPROFILE '.claude/efficiency/quality.py'
python $qualityTool record --project 'C:/Projects/example' --release 'r1' --id 'r1-qa-42' --kind finding --subject 'BUG-42' --at '2026-01-01T10:00:00Z' --reference 'QA report 42'
python $qualityTool record --project 'C:/Projects/example' --release 'r1' --id 'r1-delivered' --kind delivery --at '2026-01-01T11:00:00Z' --reference 'Confirmed deployment r1'
python $qualityTool record --project 'C:/Projects/example' --release 'r1' --id 'r1-escape-43' --kind escape --subject 'BUG-43' --at '2026-01-01T12:00:00Z' --reference 'Incident 43'
python $qualityTool record --project 'C:/Projects/example' --release 'r1' --id 'r1-worklog-1' --kind rework --subject 'BUG-43' --minutes 45 --at '2026-01-01T13:00:00Z' --reference 'Confirmed work log 1'
python $qualityTool report --project 'C:/Projects/example'
python $qualityTool report --all --format json
```

These are illustrative records, not real project measurements. Do not run them against a user's data without replacing the example facts. Only if a person has reviewed and confirmed completeness through a cutoff:

```powershell
python $qualityTool record --project 'C:/Projects/example' --release 'r1' --id 'r1-coverage-escapes' --kind coverage --subject escapes --at '2026-01-01T14:00:00Z' --reference 'Owner confirmed incident capture through this cutoff'
```

Each area has its own coverage. A zero is confirmed only for the reviewed area and cutoff. Later bugs do not change that historic cutoff; recorded counts include those later observations separately. Unknown coverage is not zero. Without a recorded delivery, QA findings belong to an undelivered or unclassified release and must not be presented as a completed-delivery outcome.

## Interpretation and storage

Reports show recorded QA findings, escaped bug identities/references, actual rework minutes and coverage gaps. A higher QA finding count can reflect better detection or more defects; fewer reports can reflect missing observations. These counts do not prove improvement without comparable scope, observation windows and a baseline. Never turn them into a staff ranking or a reason to reduce QA.

Data lives in `~/.claude/efficiency/quality/quality.sqlite3`, separate from short-lived efficiency metrics. It is not pruned by efficiency retention and is preserved by uninstall. Back it up with Claude sessions and quality commands closed. References may identify confidential work: do not store secrets, source code, tokens or sensitive payloads. Nothing is sent externally by this tool. Old project records are not populated retroactively without verified source data.
