param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateRange(1, 2147483647)]
    [int]$ApplicationId
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }

$backendPath = Join-Path $repoRoot "backend"
$originalPythonPath = $env:PYTHONPATH
try {
    if ($originalPythonPath) {
        $env:PYTHONPATH = "$backendPath$([IO.Path]::PathSeparator)$originalPythonPath"
    } else {
        $env:PYTHONPATH = $backendPath
    }
    Push-Location $repoRoot
    & $pythonPath -m ayodhya.diagnose_case $ApplicationId
    if ($LASTEXITCODE -ne 0) {
        throw "Case diagnostic failed with exit code $LASTEXITCODE. Confirm backend\.env selects development/test and database URLs point to a non-production database."
    }
} finally {
    if ($null -eq $originalPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    else { $env:PYTHONPATH = $originalPythonPath }
    Pop-Location -ErrorAction SilentlyContinue
}
