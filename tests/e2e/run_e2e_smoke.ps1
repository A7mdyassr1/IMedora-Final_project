<#
.SYNOPSIS
    Local end-to-end smoke test: real backend (uvicorn, one worker) + real AI service (scripted local mock model)
    + PostgreSQL `imedora_integration_test`, synthetic data only. Nothing leaves the machine.

.DESCRIPTION
        powershell -ExecutionPolicy Bypass -File tests\e2e\run_e2e_smoke.ps1

    1. Same source and checks as backend\scripts\run_integration_tests.ps1: refuses if TEST_DATABASE_URL is already
       set; decrypts the DPAPI store into this process only; integration_db_check.py --expect migrated (read-only).
    2. A throwaway Ed25519 key pair and an empty AI env file in a new temporary folder (the AI service reads no
       ai/.env and no provider keys). Random JWT secret. Ports 18000 (backend) and 18100 (AI) on 127.0.0.1 only.
    3. Starts the AI service (repo .venv; AI_ENVIRONMENT=development, LLM_PROVIDER=mock, DATA_PROVIDER=backend)
       and the backend (backend venv; AI_SERVICE_URL, AI_DATA_CALLBACKS_ENABLED=true, temporary storage folders).
       The AI process never receives a database URL; the backend receives only the integration database's.
    4. Runs tests\e2e\smoke_driver.py, which seeds, checks over HTTP, and removes its synthetic rows.
    5. Always: stops both services, deletes the temporary folder (keys included), clears the variables. The
       backend and AI logs (metadata only, checked for tokens) are kept in D:\imedora\reports\e2e-<UTC time>.
    Exit code: the driver's (0 = every check passed); 1 if a step before it failed.
#>
[CmdletBinding()]
param(
    [string]$BackendPython = "D:\imedora\venvs\backend\Scripts\python.exe",
    [string]$AiPython = "",
    [int]$BackendPort = 18000,
    [int]$AiPort = 18100,
    [string]$ReportRoot = "D:\imedora\reports"
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Backend = Join-Path $RepoRoot "backend"
if (-not $AiPython) { $AiPython = Join-Path $RepoRoot ".venv\Scripts\python.exe" }
$SecretFile = Join-Path $env:LOCALAPPDATA "imedora\secrets\integration-test-db.clixml"
foreach ($scope in "Process", "User", "Machine") {
    if ([Environment]::GetEnvironmentVariable("TEST_DATABASE_URL", $scope)) { throw "TEST_DATABASE_URL is already set ($scope). Refusing." }
}
foreach ($p in $BackendPython, $AiPython, $SecretFile) { if (-not (Test-Path -LiteralPath $p)) { throw "Not found: $p" } }

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$reportDir = Join-Path $ReportRoot "e2e-$stamp"
$work = Join-Path ([IO.Path]::GetTempPath()) ("imedora-e2e-" + [guid]::NewGuid().ToString("N"))
$procs = @()
$exitCode = 1
$setVars = @()
function Set-ProcessVar([string]$Name, [string]$Value) {
    Set-Item -Path "Env:$Name" -Value $Value
    if ($script:setVars -notcontains $Name) { $script:setVars += $Name }
}
function Clear-ProcessVar([string]$Name) { Remove-Item -Path "Env:$Name" -ErrorAction SilentlyContinue }
function Wait-Http([string]$Url, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try { if ((Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 2).StatusCode -eq 200) { return $true } } catch { }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

try {
    New-Item -ItemType Directory -Path $work, $reportDir | Out-Null
    foreach ($d in "storage", "imports", "avatars") { New-Item -ItemType Directory -Path (Join-Path $work $d) | Out-Null }

    # 1. URL (process only) + read-only preflight.
    $secure = Import-Clixml -LiteralPath $SecretFile
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { Set-ProcessVar "TEST_DATABASE_URL" ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    Push-Location -LiteralPath $Backend
    try { & $BackendPython -I scripts\integration_db_check.py --env TEST_DATABASE_URL --expect migrated } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "Preflight refused; nothing was started." }

    # 2. Throwaway key pair (deleted with $work) and an empty AI env file.
    $keygen = "import sys; from pathlib import Path; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey as K; " +
              "from cryptography.hazmat.primitives import serialization as s; k=K.generate(); d=Path(sys.argv[1]); " +
              "(d/'private.pem').write_bytes(k.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption())); " +
              "(d/'public.pem').write_bytes(k.public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo))"
    & $BackendPython -I -c $keygen $work
    if ($LASTEXITCODE -ne 0) { throw "Key generation failed." }
    $emptyEnv = Join-Path $work "ai-empty.env"
    New-Item -ItemType File -Path $emptyEnv | Out-Null
    $jwtBytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($jwtBytes) } finally { $rng.Dispose() }
    $jwt = [Convert]::ToBase64String($jwtBytes)

    # 3a. AI service: no database URL in its environment.
    $dbUrl = $env:TEST_DATABASE_URL
    Clear-ProcessVar "TEST_DATABASE_URL"
    $ai = @{ AI_ENVIRONMENT = "development"; AI_ENV_FILE = $emptyEnv; LLM_PROVIDER = "mock"; EMBEDDING_PROVIDER = "mock";
             DATA_PROVIDER = "backend"; BACKEND_API_BASE_URL = "http://127.0.0.1:$BackendPort";
             AI_AUTH_PUBLIC_KEY_FILE = (Join-Path $work "public.pem"); AI_AUTH_ISSUER = "imedora-backend";
             AI_AUTH_AUDIENCE = "imedora-ai"; AI_HTTP_HOST = "127.0.0.1"; AI_HTTP_PORT = "$AiPort"; AI_LOG_FORMAT = "text" }
    foreach ($k in $ai.Keys) { Set-ProcessVar $k $ai[$k] }
    $procs += Start-Process -FilePath $AiPython -ArgumentList "`"$(Join-Path $PSScriptRoot 'ai_service_scripted.py')`"" `
        -WorkingDirectory $RepoRoot -RedirectStandardOutput (Join-Path $reportDir "ai.out.log") `
        -RedirectStandardError (Join-Path $reportDir "ai.err.log") -PassThru -WindowStyle Hidden
    foreach ($k in $ai.Keys) { Clear-ProcessVar $k }

    # 3b. Backend: the integration database only, callbacks on, temporary storage.
    $be = @{ DATABASE_URL = $dbUrl; APP_ENV = "development"; JWT_SECRET_KEY = $jwt; LOG_JSON = "false";
             AI_SERVICE_URL = "http://127.0.0.1:$AiPort"; AI_CONTEXT_PRIVATE_KEY_FILE = (Join-Path $work "private.pem");
             AI_CONTEXT_ISSUER = "imedora-backend"; AI_CONTEXT_AUDIENCE = "imedora-ai"; AI_DATA_CALLBACKS_ENABLED = "true";
             STORAGE_DIR = (Join-Path $work "storage"); IMPORT_DIR = (Join-Path $work "imports"); AVATAR_DIR = (Join-Path $work "avatars") }
    foreach ($k in $be.Keys) { Set-ProcessVar $k $be[$k] }
    $backendLog = Join-Path $reportDir "backend.err.log"
    $procs += Start-Process -FilePath $BackendPython -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
        "--port", "$BackendPort", "--workers", "1" -WorkingDirectory $Backend `
        -RedirectStandardOutput (Join-Path $reportDir "backend.out.log") -RedirectStandardError $backendLog -PassThru -WindowStyle Hidden
    foreach ($k in $be.Keys) { if ($k -notin @("DATABASE_URL", "JWT_SECRET_KEY", "APP_ENV")) { Clear-ProcessVar $k } }

    if (-not (Wait-Http "http://127.0.0.1:$AiPort/health/ready" 90)) { throw "The AI service did not become ready (see $reportDir\ai.err.log)." }
    if (-not (Wait-Http "http://127.0.0.1:$BackendPort/health" 60)) { throw "The backend did not start (see $backendLog)." }
    Write-Host "Both services are up (127.0.0.1:$BackendPort, 127.0.0.1:$AiPort)."

    # 4. The driver (DATABASE_URL is still set in this process for it).
    Set-ProcessVar "E2E_BACKEND_URL" "http://127.0.0.1:$BackendPort"
    Set-ProcessVar "E2E_AI_URL" "http://127.0.0.1:$AiPort"
    Set-ProcessVar "E2E_BACKEND_LOG" $backendLog
    & $BackendPython (Join-Path $PSScriptRoot "smoke_driver.py")
    $exitCode = $LASTEXITCODE
} finally {
    foreach ($p in $procs) { try { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force } } catch { } }
    foreach ($k in $setVars) { Clear-ProcessVar $k }
    $dbUrl = $null; $jwt = $null
    Start-Sleep -Milliseconds 500
    try { if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force } }
    catch { Write-Warning "Could not remove the temporary folder $work (throwaway test keys): remove it by hand." }
    if (Test-Path -LiteralPath $reportDir) {
        $leak = Get-ChildItem -LiteralPath $reportDir -File | Select-String -Pattern 'Bearer |eyJ[A-Za-z0-9_-]{10,}|postgresql\+psycopg2://[^:/@\s]+:(?!\*\*\*@)[^@\s]+@' -List  # a URL is flagged unless its password is masked as *** (the backend logs it that way at startup)
        if ($leak) { Write-Warning "A log in $reportDir matched a token/URL pattern: review before sharing." }
        Write-Host "Logs: $reportDir"
    }
}
exit $exitCode
