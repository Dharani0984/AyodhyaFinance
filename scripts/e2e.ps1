param(
    [string]$DatabaseHost = "127.0.0.1",
    [int]$DatabasePort = $(if ($env:MYSQL_PORT) { [int]$env:MYSQL_PORT } else { 3306 }),
    [string]$DatabaseUser = $(if ($env:MYSQL_USER) { $env:MYSQL_USER } else { "root" }),
    [string]$DatabasePassword = $(if ($env:MYSQL_ROOT_PASSWORD) { $env:MYSQL_ROOT_PASSWORD } else { $env:MYSQL_PASSWORD })
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }
$env:MYSQL_HOST = $DatabaseHost
$env:MYSQL_PORT = "$DatabasePort"
$env:MYSQL_USER = $DatabaseUser
if ($DatabasePassword) { $env:MYSQL_ROOT_PASSWORD = $DatabasePassword }
$env:PYTHONUTF8 = "1"
Push-Location $repoRoot
try {
    & $pythonPath -m scripts.local_los e2e
    if ($LASTEXITCODE -ne 0) { throw "e2e failed ($LASTEXITCODE)" }
} finally { Pop-Location }
