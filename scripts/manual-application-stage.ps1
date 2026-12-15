param(
    [switch]$SeedDemo
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) { $pythonPath = "python" }

if ($SeedDemo) {
    $securePassword = Read-Host "Set the local demo employee password" -AsSecureString
    $passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    $oldEnvironment = $env:ENVIRONMENT
    $oldPythonPath = $env:PYTHONPATH
    try {
        $env:DEMO_EMPLOYEE_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
        $env:ENVIRONMENT = "development"
        $env:PYTHONPATH = (Join-Path $repoRoot "backend") + [IO.Path]::PathSeparator + $oldPythonPath
        Push-Location (Join-Path $repoRoot "backend")
        & $pythonPath -m ayodhya.seed
        if ($LASTEXITCODE -ne 0) { throw "Development seed failed (exit code $LASTEXITCODE)" }
    } finally {
        if ($passwordPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer) }
        Remove-Item Env:DEMO_EMPLOYEE_PASSWORD -ErrorAction SilentlyContinue
        $env:ENVIRONMENT = $oldEnvironment
        $env:PYTHONPATH = $oldPythonPath
        Pop-Location
    }
}

Write-Host "Application-stage manual check (local development only)"
Write-Host "BM login: demo_bm_hyd@seed.invalid (employee code: DEMO_BM_HYD)"
Write-Host "BM practice case: LD-BM-HYD-DEMO-001 · Hyderabad branch"
Write-Host "Password: the value supplied to the seed command / DEMO_EMPLOYEE_PASSWORD"
Write-Host ""
Write-Host "1. Sign in as DEMO_BM_HYD and choose Hyderabad in the branch selector."
Write-Host "2. Open LD-BM-HYD-DEMO-001 from Leads and convert the lead to an application. Check that the Application and Reports menus fit and are clickable."
Write-Host "3. Open each tab. Required tabs show a green tick only when their registry checks pass; Bureau and Bank Summary show their owning stage and do not block Sales Submission."
Write-Host "4. Save and complete Borrower, Financial, References and Communication. Confirm field errors appear under fields and the first invalid field receives focus."
Write-Host "5. Upload an approved checklist document. Confirm progress, success toast, cleared file control, and that a second upload still works."
Write-Host "6. In PSR, confirm the configured JPG/JPEG/PNG, 5 MB, photo-count, type, GPS and timestamp rules appear before upload. Try a bad file and confirm a photo-specific error."
Write-Host "7. Complete all mandatory tabs. Confirm Application Entry gets a green tick and the next Application step becomes active."
Write-Host "8. Repeat menu check for SM001, PREOPS001, CREDITANALYST001, SANCTION001, POSTOPS001, QC001 and SUPER01."
Write-Host ""
Write-Host "This script is a manual UI checklist; it does not reset or delete demo data. Use -SeedDemo only to add/reconcile the development demo records."
