param(
    [string]$ClaudeHome = (Join-Path $env:USERPROFILE '.claude'),
    [string]$Python = 'python',
    [switch]$EnableStatusLine
)
$ErrorActionPreference = 'Stop'
$setupArgs = @((Join-Path $PSScriptRoot 'setup_guard.py'), 'install', '--claude-home', $ClaudeHome)
if ($EnableStatusLine) { $setupArgs += '--status' }
& $Python @setupArgs
if ($LASTEXITCODE -ne 0) { throw 'Installatie mislukt; zie bovenstaande foutmelding.' }
