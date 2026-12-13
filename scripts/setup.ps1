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
if ($DatabasePrefix -notmatch "^[a-z][a-z0-9_]{1,40}$") { throw "DatabasePrefix must be a safe lowercase database prefix." }
if (-not $DatabasePassword) { $DatabasePassword = "local_dev_root_change_me" }
if (-not $DemoPassword) { $DemoPassword = "LocalDevPassword123!" }
if ($DemoPassword.Length -lt 12) { throw "DemoPassword must contain at least 12 characters." }
$env:MYSQL_ROOT_PASSWORD = $DatabasePassword
$env:DEMO_EMPLOYEE_PASSWORD = $DemoPassword
$env:RESET_DEMO_PASSWORDS = "1"
$env:SESSION_SECRET = if ($env:SESSION_SECRET -and $env:SESSION_SECRET.Length -ge 32) { $env:SESSION_SECRET } else { "local-dev-session-secret-change-this-value-2026" }
$env:SESSION_COOKIE_SECURE = "0"
$backendEnvPath = Join-Path $repoRoot "backend\.env"
$existingAdapterKey = $env:INTEGRATION_ADAPTER_ENCRYPTION_KEY
if (-not $existingAdapterKey -and (Test-Path $backendEnvPath)) {
    $keyLine = Get-Content $backendEnvPath | Where-Object { $_ -match '^\s*INTEGRATION_ADAPTER_ENCRYPTION_KEY\s*=' } | Select-Object -Last 1
    if ($keyLine) { $existingAdapterKey = ($keyLine -replace '^\s*INTEGRATION_ADAPTER_ENCRYPTION_KEY\s*=\s*', '').Trim().Trim('"').Trim("'") }
}
if ($existingAdapterKey -eq "GENERATE_A_FERNET_KEY_AND_STORE_IN_SECRET_MANAGER") { $existingAdapterKey = $null }
if (-not $existingAdapterKey) {
    $env:INTEGRATION_ADAPTER_ENCRYPTION_KEY = (& $pythonPath -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())").Trim()
    if ($LASTEXITCODE -ne 0 -or -not $env:INTEGRATION_ADAPTER_ENCRYPTION_KEY) { throw "Could not generate the local adapter encryption key." }
} else {
    $env:INTEGRATION_ADAPTER_ENCRYPTION_KEY = $existingAdapterKey
}
$keyIsValid = & $pythonPath -c "from cryptography.fernet import Fernet; import sys; Fernet(sys.argv[1])" $env:INTEGRATION_ADAPTER_ENCRYPTION_KEY 2>$null
if ($LASTEXITCODE -ne 0) { throw "INTEGRATION_ADAPTER_ENCRYPTION_KEY in backend/.env must be a valid Fernet key. Keep the existing key if encrypted bureau data is already stored." }
$envLines = if (Test-Path $backendEnvPath) { @(Get-Content $backendEnvPath) } else { @() }
$envLines = @($envLines | Where-Object { $_ -notmatch '^\s*INTEGRATION_ADAPTER_ENCRYPTION_KEY\s*=' })
$envLines += "INTEGRATION_ADAPTER_ENCRYPTION_KEY=$($env:INTEGRATION_ADAPTER_ENCRYPTION_KEY)"
Set-Content -Path $backendEnvPath -Value $envLines -Encoding utf8
Write-Host "Saved the local adapter encryption key in backend/.env (git-ignored); keep this key stable."

$composeFile = Join-Path $repoRoot "infra\compose\docker-compose.yml"
if (-not $SkipDocker) {
    Write-Host "Starting MySQL 8 and Redis for local LOS setup..."
    docker compose -f $composeFile up -d mysql redis
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed (exit code $LASTEXITCODE)." }
    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        docker compose -f $composeFile exec -T mysql mysqladmin ping -h 127.0.0.1 -uroot "-p$DatabasePassword" *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) { throw "MySQL did not become ready within 120 seconds." }
}

$databases = @("identity", "customer", "los", "audit", "product_policy", "documents", "insurance", "integration_adapter")
foreach ($module in $databases) {
    $schema = "${DatabasePrefix}_${module}"
    if (-not $SkipDocker) {
        docker compose -f $composeFile exec -T mysql mysql -uroot "-p$DatabasePassword" -e "CREATE DATABASE IF NOT EXISTS ``$schema`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
        if ($LASTEXITCODE -ne 0) { throw "Could not create database $schema." }
    }
}
if ($SkipDocker) {
    Write-Host "Creating fresh module databases on the configured local MySQL server..."
    & $pythonPath (Join-Path $PSScriptRoot "create_databases.py") --host $DatabaseHost --port $DatabasePort --user $DatabaseUser --password $DatabasePassword --prefix $DatabasePrefix
    if ($LASTEXITCODE -ne 0) { throw "Could not create module databases on local MySQL." }
}

Write-Host "Applying module migrations..."
& (Join-Path $PSScriptRoot "migrate.ps1") -DatabaseHost $DatabaseHost -DatabasePort $DatabasePort -DatabaseUser $DatabaseUser -DatabasePassword $DatabasePassword -DatabasePrefix $DatabasePrefix
if ($LASTEXITCODE -ne 0) { throw "Module migrations failed." }

$encodedPassword = [Uri]::EscapeDataString($DatabasePassword)
$dbMap = @{ IDENTITY="identity"; CUSTOMER="customer"; LOS="los"; AUDIT="audit"; PRODUCT_POLICY="product_policy"; DOCUMENTS="documents"; INSURANCE="insurance"; INTEGRATION_ADAPTER="integration_adapter" }
foreach ($entry in $dbMap.GetEnumerator()) {
    $envName = "$($entry.Key)_DATABASE_URL"
    $envValue = "mysql+pymysql://${DatabaseUser}:$encodedPassword@${DatabaseHost}:${DatabasePort}/${DatabasePrefix}_$($entry.Value)"
    [Environment]::SetEnvironmentVariable($envName, $envValue, "Process")
}
$env:MASTERS_DATABASE_URL = $env:LOS_DATABASE_URL
$env:NOTIFICATION_DATABASE_URL = $env:LOS_DATABASE_URL
$env:PYTHONPATH = (Join-Path $repoRoot "backend") + [IO.Path]::PathSeparator + $env:PYTHONPATH

Write-Host "Seeding deterministic development employees, roles, branches, products and workflow..."
Push-Location $repoRoot
try {
    & $pythonPath -m ayodhya.seed
    if ($LASTEXITCODE -ne 0) { throw "Seed failed (exit code $LASTEXITCODE)." }
} finally { Pop-Location }

if (-not $SkipLoginCheck) {
    $port = 8017
    $logPath = Join-Path $env:TEMP "ayodhya-setup-uvicorn.log"
    $server = Start-Process -FilePath $pythonPath -ArgumentList @("-m", "uvicorn", "ayodhya.api:app", "--host", "127.0.0.1", "--port", "$port") -WorkingDirectory (Join-Path $repoRoot "backend") -PassThru -WindowStyle Hidden -RedirectStandardOutput $logPath -RedirectStandardError $logPath
    try {
        $apiReady = $false
        for ($attempt = 0; $attempt -lt 45; $attempt++) {
            try { Invoke-RestMethod -Uri "http://127.0.0.1:$port/openapi.json" -TimeoutSec 2 | Out-Null; $apiReady = $true; break } catch { Start-Sleep -Seconds 2 }
        }
        if (-not $apiReady) { throw "API did not start. Review $logPath" }
        $login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$port/api/login" -ContentType "application/json" -Body (@{identifier="SUPER01";password=$DemoPassword}|ConvertTo-Json)
        if (-not $login.employee_code) { throw "SUPER01 login response did not include employee_code." }
        Write-Host "Seed and login verified: $($login.employee_code) · $($login.full_name)"
    } finally {
        if ($server -and -not $server.HasExited) { Stop-Process -Id $server.Id -Force }
    }
}
Write-Host "Setup completed for database prefix '$DatabasePrefix'."
