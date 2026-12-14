param(
    [string]$DemoEmployeePassword = $env:DEMO_EMPLOYEE_PASSWORD
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }
$env:ENVIRONMENT = "development"
$env:PYTHONPATH = (Join-Path $repoRoot "backend") + [IO.Path]::PathSeparator + $env:PYTHONPATH
if ($DemoEmployeePassword) { $env:DEMO_EMPLOYEE_PASSWORD = $DemoEmployeePassword }

Push-Location (Join-Path $repoRoot "backend")
try {
    & $pythonPath -m ayodhya.seed
    if ($LASTEXITCODE -ne 0) { throw "Demo seed failed (exit code $LASTEXITCODE)" }
} finally { Pop-Location }
