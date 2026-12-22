param(
    [string]$ClaudeHome = (Join-Path $env:USERPROFILE '.claude'),
    [string]$Python = 'python',
    [switch]$EnableStatusLine,
    [string[]]$ResourceProviders,
    [int]$BuildSlots = 1,
    [int]$StartupSlots = 1,
    [double]$MinFreeMemoryGB = 4,
    [double]$MaxCpuPercent = 85
)
$ErrorActionPreference = 'Stop'
$setupArgs = @((Join-Path $PSScriptRoot 'setup_guard.py'), 'install', '--claude-home', $ClaudeHome)
if ($EnableStatusLine) { $setupArgs += '--status' }
if ($ResourceProviders) {
    $setupArgs += @('--resource-providers') + $ResourceProviders
    $setupArgs += @('--build-slots', "$BuildSlots", '--startup-slots', "$StartupSlots",
                    '--min-free-memory-gb', $MinFreeMemoryGB.ToString([Globalization.CultureInfo]::InvariantCulture),
                    '--max-cpu-percent', $MaxCpuPercent.ToString([Globalization.CultureInfo]::InvariantCulture))
}
& $Python @setupArgs
if ($LASTEXITCODE -ne 0) { throw 'Installation failed; see the error above.' }
