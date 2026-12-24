<#
.SYNOPSIS
    Run the backend's PostgreSQL integration tests against `imedora_integration_test`, after a read-only safety check.

.DESCRIPTION
        powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1 -PreflightOnly
        powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1
        powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1 -PytestArgs 'tests/test_schema_compat.py','-q'

    1. Refuses if TEST_DATABASE_URL is already set (process, user or machine): the encrypted store written by
       setup_test_database.ps1 must be the only source.
    2. Decrypts that store (DPAPI, current Windows user) and sets TEST_DATABASE_URL in THIS process only, so only
       the child processes started here see it. The value is never printed.
    3. Runs integration_db_check.py --expect migrated (read-only: one READ ONLY transaction, rolled back): exact
       database and role names, connected database/role/owner, role attributes, migration head. On refusal pytest
       is not run.
    4. Unless -PreflightOnly: runs `python -m pytest` in backend/ with -PytestArgs.
    5. Always (finally): removes TEST_DATABASE_URL from this process and restores the working directory; errors
       there are reported as warnings and never replace the result.

    Exit code: pytest's own exit code; the check's exit code (1 or 2) if it refused; 0 for a passed -PreflightOnly;
    1 if this script stopped on an error. It never cleans up the database: see cleanup_test_database.ps1.
#>
[CmdletBinding()]
param(
    [switch]$PreflightOnly,
    [string[]]$PytestArgs = @(),
    [string]$BackendPython = "D:\imedora\venvs\backend\Scripts\python.exe"
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Backend = Join-Path $RepoRoot "backend"
if (-not $env:LOCALAPPDATA) { throw "LOCALAPPDATA is not set; cannot find the encrypted store." }
$SecretFile = Join-Path $env:LOCALAPPDATA "imedora\secrets\integration-test-db.clixml"

foreach ($scope in "Process", "User", "Machine") {
    if ([Environment]::GetEnvironmentVariable("TEST_DATABASE_URL", $scope)) {
        throw "TEST_DATABASE_URL is already set ($scope). Refusing: the encrypted store must be the only source."
    }
}
if (-not (Test-Path -LiteralPath $SecretFile)) {
    throw "No encrypted connection store at $SecretFile. Run backend\scripts\setup_test_database.ps1 first."
}
if (-not (Test-Path -LiteralPath $BackendPython)) { throw "Backend venv python not found: $BackendPython" }

$secure = Import-Clixml -LiteralPath $SecretFile
if ($secure -isnot [System.Security.SecureString]) { throw "$SecretFile does not hold an encrypted SecureString." }

$exitCode = 1
$pushed = $false
try {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $env:TEST_DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    if (-not $env:TEST_DATABASE_URL) { throw "The encrypted store decrypted to an empty value." }

    Push-Location -LiteralPath $Backend
    $pushed = $true
    & $BackendPython -I scripts\integration_db_check.py --env TEST_DATABASE_URL --expect migrated
    $checkExit = $LASTEXITCODE
    if ($checkExit -ne 0) {
        Write-Host "Preflight REFUSED (exit $checkExit): pytest was not run."
        $exitCode = $checkExit
    } elseif ($PreflightOnly) {
        Write-Host "Preflight passed: pytest not run (-PreflightOnly)."
        $exitCode = 0
    } else {
        & $BackendPython -m pytest @PytestArgs
        $exitCode = $LASTEXITCODE
    }
} finally {
    try { Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue }
    catch { Write-Warning "Could not remove TEST_DATABASE_URL from this process: $($_.Exception.GetType().Name)" }
    if ($pushed) {
        try { Pop-Location } catch { Write-Warning "Could not restore the working directory." }
    }
}
exit $exitCode
