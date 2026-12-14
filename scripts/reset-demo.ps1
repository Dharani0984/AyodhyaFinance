param(
    [Parameter(Mandatory = $true)]
    [string]$ApplicationNumber,
    [switch]$ConfirmReset
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }
$env:PYTHONPATH = (Join-Path $repoRoot "backend") + [IO.Path]::PathSeparator + $env:PYTHONPATH

Push-Location (Join-Path $repoRoot "backend")
try {
    $arguments = @("-m", "ayodhya.reset_cam_demo", $ApplicationNumber)
    if ($ConfirmReset) { $arguments += "--confirm" }
    & $pythonPath @arguments
    if ($LASTEXITCODE -ne 0) { throw "Demo CAM reset command failed (exit code $LASTEXITCODE)" }
} finally { Pop-Location }
