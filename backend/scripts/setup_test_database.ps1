<#
.SYNOPSIS
    Create the DISPOSABLE PostgreSQL test database `imedora_test` for the backend's integration tests.

.DESCRIPTION
    Run it yourself, in your own PowerShell window, from the repository root:
        powershell -ExecutionPolicy Bypass -File backend\scripts\setup_test_database.ps1

    What it does, in order (it stops at the first error):
      1. Generates a random password for a new login role `imedora_test` (never shown, never on a command line).
      2. Asks psql to create the role and the database `imedora_test` owned by it. psql prompts for the
         `postgres` administrator password itself; this script never sees it. The SQL goes through stdin.
      3. Installs alembic into the backend venv if it is missing (asks first).
      4. Runs `alembic upgrade head` against `imedora_test` only (DATABASE_URL is set for that one process).
      5. Asks whether to append `TEST_DATABASE_URL=...` to the repository-root .env (where backend/tests/conftest.py
         reads it). Answer N to keep it out of .env: the script then sets it for this PowerShell window only.

    Safety: the database name is fixed to `imedora_test` (the test setup refuses any other name and refuses the
    development database). Nothing existing is dropped: if the role or database already exists, the script stops.
#>
[CmdletBinding()]
param(
    [string]$PsqlPath = "",
    [string]$AdminUser = "postgres",
    [string]$DbHost = "localhost",
    [int]$Port = 5432,
    [string]$BackendPython = "D:\imedora\venvs\backend\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
$Database = "imedora_test"   # fixed on purpose
$Role = "imedora_test"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

if (-not $PsqlPath) {
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $found) { throw "psql.exe not found. Pass -PsqlPath 'C:\Program Files\PostgreSQL\17\bin\psql.exe'." }
    $PsqlPath = $found.FullName
}
if (-not (Test-Path $BackendPython)) { throw "Backend venv python not found: $BackendPython" }

# 1. A random password: 24 bytes from the OS CSPRNG, hex (no quoting problems in SQL or URLs).
$bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$Password = -join ($bytes | ForEach-Object { $_.ToString("x2") })

Write-Host "This creates the role and database '$Database' on ${DbHost}:$Port as '$AdminUser'."
Write-Host "psql will now ask for the '$AdminUser' password."

# 2. Role + database. Stops if either exists (nothing is dropped or altered).
$sql = @"
\set ON_ERROR_STOP on
DO `$`$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$Role') THEN
    RAISE EXCEPTION 'role $Role already exists - not changed';
  END IF;
END `$`$;
CREATE ROLE $Role LOGIN PASSWORD '$Password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE $Database OWNER $Role;
"@
$sql | & $PsqlPath -h $DbHost -p $Port -U $AdminUser -d postgres -q -v ON_ERROR_STOP=1 -f -
if ($LASTEXITCODE -ne 0) { throw "psql failed (exit $LASTEXITCODE). Nothing else was done." }
Write-Host "Role and database created."

$Url = "postgresql+psycopg2://${Role}:${Password}@${DbHost}:${Port}/${Database}"

# 3. alembic in the backend venv (database/requirements.txt range).
# Windows PowerShell 5.1 turns redirected native stderr into a terminating error under "Stop", so relax it here.
$ErrorActionPreference = "Continue"
& $BackendPython -c "import alembic" 2>$null
$alembicMissing = ($LASTEXITCODE -ne 0)
$ErrorActionPreference = "Stop"
if ($alembicMissing) {
    $answer = Read-Host "alembic is not installed in the backend venv. Install 'alembic>=1.13,<2.0' now? [y/N]"
    if ($answer -notmatch '^[yY]') { throw "alembic is required for the migrations. Stopped (database left empty)." }
    & $BackendPython -m pip install --disable-pip-version-check "alembic>=1.13,<2.0"
    if ($LASTEXITCODE -ne 0) { throw "pip install alembic failed." }
}

# 4. Migrations against imedora_test only.
$previous = $env:DATABASE_URL
try {
    $env:DATABASE_URL = $Url
    Push-Location $RepoRoot
    & $BackendPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed." }
} finally {
    Pop-Location
    if ($null -eq $previous) { Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue } else { $env:DATABASE_URL = $previous }
}
Write-Host "Migrations applied to $Database."

# 5. Where the tests find it. This script runs in its own process (powershell -File), so a plain $env: setting
#    would vanish when it exits, together with the never-shown password. Hence an explicit choice.
$envFile = Join-Path $RepoRoot ".env"
Write-Host ""
Write-Host "Where should TEST_DATABASE_URL (value not shown) be kept?"
Write-Host "  1  append it to $envFile (backend/tests/conftest.py reads it there)"
Write-Host "  2  a user environment variable (seen by NEW PowerShell windows; in no repository file)"
Write-Host "  3  nowhere: run the backend tests once now, then forget it"
$choice = Read-Host "Choose 1, 2 or 3"
switch ($choice) {
    "1" {
        if ((Test-Path $envFile) -and (Select-String -Path $envFile -Pattern '^\s*TEST_DATABASE_URL\s*=' -Quiet)) {
            throw "$envFile already defines TEST_DATABASE_URL - not changed. Replace that line yourself."
        }
        $line = "TEST_DATABASE_URL=$Url`r`n"
        if ((Test-Path $envFile) -and ((Get-Item $envFile).Length -gt 0)) {
            # Start on a new line if the file does not end with one (only the last byte is read).
            $fs = [System.IO.File]::OpenRead($envFile)
            try { $null = $fs.Seek(-1, [System.IO.SeekOrigin]::End); $last = $fs.ReadByte() } finally { $fs.Dispose() }
            if ($last -ne 10) { $line = "`r`n" + $line }
        }
        [System.IO.File]::AppendAllText($envFile, $line, (New-Object System.Text.UTF8Encoding $false))  # no BOM
        Write-Host "Added TEST_DATABASE_URL to .env."
        Write-Host "Next: cd backend; $BackendPython -m pytest"
    }
    "2" {
        [Environment]::SetEnvironmentVariable("TEST_DATABASE_URL", $Url, "User")
        Write-Host "Saved as a user environment variable. Open a NEW PowerShell window, then:"
        Write-Host "  cd backend; $BackendPython -m pytest"
    }
    default {
        Write-Host "Running the backend tests now (about 14 minutes). The URL is not saved anywhere."
        $env:TEST_DATABASE_URL = $Url
        Push-Location (Join-Path $RepoRoot "backend")
        try { & $BackendPython -m pytest } finally { Pop-Location; Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue }
        Write-Host "To run them again later, give the role a new password and use choice 1 or 2 by hand, or drop and recreate."
    }
}
