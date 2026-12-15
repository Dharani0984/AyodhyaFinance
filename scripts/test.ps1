param(
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) {
    $pythonPath = "python"
}

$oldLocation = Get-Location
try {
    Set-Location $repoRoot
    $backendPath = Join-Path $repoRoot "backend"
    if ($env:PYTHONPATH) {
        $env:PYTHONPATH = "$backendPath$([IO.Path]::PathSeparator)$env:PYTHONPATH"
    } else {
        $env:PYTHONPATH = $backendPath
    }

    Write-Host "Checking committed, staged and working-tree text files..."
    & node (Join-Path $PSScriptRoot "check-text-sources.mjs")
    if ($LASTEXITCODE -ne 0) { throw "Text source integrity check failed with exit code $LASTEXITCODE" }

    Write-Host "Compiling all backend Python files..."
    & $pythonPath -m compileall -q backend scripts
    if ($LASTEXITCODE -ne 0) { throw "Backend compileall failed with exit code $LASTEXITCODE" }

    Write-Host "Checking Python undefined names and imports with Ruff..."
    & $pythonPath -m ruff check backend scripts/local_los.py --select F821,F401
    if ($LASTEXITCODE -ne 0) { throw "Python static analysis failed with exit code $LASTEXITCODE" }

    Write-Host "Running backend, API, migration, policy, architecture and security tests..."
    & $pythonPath -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Backend test suite failed with exit code $LASTEXITCODE" }

    Set-Location (Join-Path $repoRoot "frontend")
    Write-Host "Running frontend component tests..."
    npm test
    if ($LASTEXITCODE -ne 0) { throw "Frontend tests failed with exit code $LASTEXITCODE" }

    if (-not $SkipBuild) {
        Write-Host "Building production frontend..."
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Production build failed with exit code $LASTEXITCODE" }
    }
    Write-Host "Test suite completed successfully."
} catch {
    Write-Error $_
    exit 1
} finally {
    Set-Location $oldLocation
}
