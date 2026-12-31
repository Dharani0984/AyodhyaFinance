param(
    [string]$DatabasePrefix = "ayodhya",
    [string]$DatabaseHost = "127.0.0.1",
    [int]$DatabasePort = 3306,
    [string]$DatabaseUser = "root",
    [string]$DatabasePassword = $env:MYSQL_ROOT_PASSWORD,
    [string]$DemoPassword = $env:DEMO_EMPLOYEE_PASSWORD,
    [switch]$SkipDocker,
    [switch]$SkipLoginCheck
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
$env:MYSQL_PREFIX = $DatabasePrefix
if ($DatabasePrefix -notmatch '^[A-Za-z0-9_]{1,40}$') { throw "Invalid local database prefix" }
if (-not $DatabasePassword) { throw "Set MYSQL_ROOT_PASSWORD first." }
$authority = "$([Uri]::EscapeDataString($DatabaseUser)):$([Uri]::EscapeDataString($DatabasePassword))@${DatabaseHost}:${DatabasePort}"
Push-Location $repoRoot
try {
    & $pythonPath -m scripts.local_los setup
    if ($LASTEXITCODE -ne 0) { throw "setup failed ($LASTEXITCODE)" }
} finally { Pop-Location }
foreach ($module in @("identity","customer","los","audit","product_policy","documents","insurance","integration_adapter","lms")) {
    [Environment]::SetEnvironmentVariable("$($module.ToUpperInvariant())_DATABASE_URL", "mysql+pymysql://$authority/${DatabasePrefix}_$module", "Process")
}
$env:MASTERS_DATABASE_URL = $env:LOS_DATABASE_URL
$env:NOTIFICATION_DATABASE_URL = $env:LOS_DATABASE_URL
if ($DemoPassword) { $env:DEMO_EMPLOYEE_PASSWORD = $DemoPassword }
Write-Host "Local databases migrated. Run scripts\seed.ps1 explicitly to add demo data."
