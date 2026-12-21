param(
    [string]$ClaudeHome = (Join-Path $env:USERPROFILE '.claude'),
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
& $Python (Join-Path $PSScriptRoot 'setup_guard.py') uninstall --claude-home $ClaudeHome
if ($LASTEXITCODE -ne 0) { throw 'Verwijdering mislukt; zie bovenstaande foutmelding.' }
