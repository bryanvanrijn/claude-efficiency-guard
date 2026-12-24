param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('on', 'off', 'status')][string]$Action,
    [string]$ClaudeHome = (Join-Path $env:USERPROFILE '.claude'),
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
& $Python (Join-Path $ClaudeHome 'efficiency/control.py') $Action
if ($LASTEXITCODE -ne 0) { throw 'Guard control failed; see the error above.' }
