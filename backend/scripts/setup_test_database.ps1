<#
.SYNOPSIS
    Create the DISPOSABLE PostgreSQL database `imedora_integration_test`, owned by its own least-privilege role of
    the same name, migrate it, and keep its connection URL DPAPI-encrypted for run_integration_tests.ps1.

.DESCRIPTION
    Run it yourself, in your own PowerShell window, from the repository root:
        powershell -ExecutionPolicy Bypass -File backend\scripts\setup_test_database.ps1

    What it does, in order (it stops at the first error):
      1. Checks that nothing is in the way: no encrypted store yet, psql and the backend Python present.
      2. Generates a random password (32 bytes from the OS CSPRNG, hex) and turns it into a SCRAM-SHA-256
         verifier (scram_verifier.py reads it from stdin). Only the verifier ever reaches PostgreSQL.
      3. Stores the connection URL (user and password URL-encoded) DPAPI-encrypted for the CURRENT WINDOWS USER
         at %LOCALAPPDATA%\imedora\secrets\integration-test-db.clixml, and checks that it decrypts back exactly.
      4. One psql session as the administrator. Its password is asked for once, by this script (hidden input,
         Read-Host -AsSecureString), before anything is generated or stored; it reaches that one psql process
         through PGPASSWORD, which is removed again in `finally`, and psql runs with -w (never prompts). The SQL
         goes through stdin. The session turns statement logging off for itself, stops if the role or the
         database already exists, creates the role (LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT,
         NOREPLICATION, NOBYPASSRLS) and the database (owned by it, from template0), and revokes the PUBLIC
         privileges on the database so no other role can connect.
      5. integration_db_check.py --expect fresh (read-only), `alembic upgrade head` against this database only
         (DATABASE_URL is set in this script's own process only), then integration_db_check.py --expect migrated.

    Never: prints the password or the URL; puts either on a command line, in a repository file or in a plaintext
    file; drops, alters or migrates any other database (`imedora` and `imedora_test` are never touched). If the
    role or the database already exists, nothing is changed. Removal is a separate, manual step:
    backend\scripts\cleanup_test_database.ps1.
#>
[CmdletBinding()]
param(
    [string]$PsqlPath = "",
    [string]$AdminUser = "postgres",
    [ValidateSet("localhost", "127.0.0.1", "::1")][string]$DbHost = "localhost",
    [ValidateRange(1, 65535)][int]$Port = 5432,
    [string]$BackendPython = "D:\imedora\venvs\backend\Scripts\python.exe"
)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
# Text piped to a program is encoded with [Console]::InputEncoding (.NET Framework). A UTF-8 encoding WITH a
# byte-order mark - set by some consoles and profiles - would put the BOM in front of the password or the SQL.
# So, only while piping: UTF-8 without BOM; the previous console encoding is restored right after.
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
function Invoke-WithPlainStdin([scriptblock]$Block) {
    $previous = [Console]::InputEncoding
    try { [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }  # no console: nothing to set
    try { & $Block } finally { try { [Console]::InputEncoding = $previous } catch { } }
}
# The administrator password is read by PowerShell itself (hidden input), never by psql: psql's own console prompt
# reads an empty line on this machine (system-wide UTF-8 code page) and fails with "fe_sendauth: no password
# supplied". It reaches ONE psql process through PGPASSWORD, set just before the call and removed in `finally`
# (every exit path, Ctrl+C included); psql gets -w, so it never prompts or falls back to anything else.
function Read-AdminPassword {
    if ($env:PGPASSWORD) { throw "PGPASSWORD is already set in this window; refusing. Nothing changed." }
    $secure = Read-Host "Password for PostgreSQL user '$AdminUser' (not shown)" -AsSecureString
    if ($null -eq $secure -or $secure.Length -eq 0) { throw "No password entered. Nothing changed." }
    return $secure
}
function Invoke-PsqlAsAdmin([string]$Sql, [System.Security.SecureString]$AdminPassword) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($AdminPassword)
    try {
        $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        Invoke-WithPlainStdin { $Sql | & $PsqlPath -X -q -w -h $DbHost -p $Port -U $AdminUser -d postgres -v ON_ERROR_STOP=1 -f - }
    } finally {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}

$Name = "imedora_integration_test"   # the database AND its role; fixed on purpose (the tests accept only this)
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Backend = Join-Path $RepoRoot "backend"
if (-not $env:LOCALAPPDATA) { throw "LOCALAPPDATA is not set; cannot place the encrypted store." }
$SecretDir = Join-Path $env:LOCALAPPDATA "imedora\secrets"
$SecretFile = Join-Path $SecretDir "integration-test-db.clixml"

# 1. Preconditions - nothing has been changed yet.
if (Test-Path -LiteralPath $SecretFile) {
    throw "$SecretFile already exists. Nothing changed. (If its database was removed, run cleanup_test_database.ps1.)"
}
if (-not $PsqlPath) {
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $found) { throw "psql.exe not found. Pass -PsqlPath 'C:\Program Files\PostgreSQL\17\bin\psql.exe'." }
    $PsqlPath = $found.FullName
}
if (-not (Test-Path -LiteralPath $BackendPython)) { throw "Backend venv python not found: $BackendPython" }
Write-Host "Creating the role and database '$Name' on ${DbHost}:$Port as '$AdminUser' (a superuser)."
$AdminPassword = Read-AdminPassword   # before anything is generated or stored: an empty answer changes nothing

# 2. Password (in memory only) and its SCRAM verifier (the password goes through stdin, never argv).
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$Password = -join ($bytes | ForEach-Object { $_.ToString("x2") })
[Array]::Clear($bytes, 0, $bytes.Length)

$scramOut = @(Invoke-WithPlainStdin { $Password | & $BackendPython -I (Join-Path $PSScriptRoot "scram_verifier.py") })
if ($LASTEXITCODE -ne 0 -or $scramOut.Count -ne 1) { throw "Could not compute the SCRAM verifier. Nothing changed." }
$Verifier = ([string]$scramOut[0]).Trim()
$scramOut = $null
if ($Verifier -cnotmatch '^SCRAM-SHA-256\$4096:[A-Za-z0-9+/]+=*\$[A-Za-z0-9+/]+=*:[A-Za-z0-9+/]+=*$') {
    throw "The SCRAM verifier has an unexpected form. Nothing changed."
}

# 3. Connection URL - user and password URL-encoded (RFC 3986) - stored DPAPI-encrypted (CurrentUser).
$HostPart = if ($DbHost -eq "::1") { "[::1]" } else { $DbHost }
$Url = "postgresql+psycopg2://{0}:{1}@{2}:{3}/{4}" -f [Uri]::EscapeDataString($Name),
    [Uri]::EscapeDataString($Password), $HostPart, $Port, $Name
$Password = $null
New-Item -ItemType Directory -Path $SecretDir -Force | Out-Null
ConvertTo-SecureString -String $Url -AsPlainText -Force | Export-Clixml -LiteralPath $SecretFile
$check = Import-Clixml -LiteralPath $SecretFile
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($check)
try { $roundTrip = ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) -ceq $Url) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
if (-not $roundTrip) {
    Remove-Item -LiteralPath $SecretFile -Force
    throw "The encrypted store did not decrypt to the same value; removed it. Nothing else changed."
}
Write-Host "Encrypted connection store written (DPAPI, current Windows user): $SecretFile"

# 4. Role and database, in one administrator session.
$sql = @"
\set ON_ERROR_STOP on
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_min_duration_statement = -1;
DO `$`$
BEGIN
  IF current_setting('server_version_num')::int < 130000 THEN
    RAISE EXCEPTION 'PostgreSQL 13 or newer is required (gen_random_uuid) - nothing changed';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$Name') THEN
    RAISE EXCEPTION 'role $Name already exists - nothing changed';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname = '$Name') THEN
    RAISE EXCEPTION 'database $Name already exists - nothing changed';
  END IF;
END
`$`$;
\echo MARK:checks-passed
CREATE ROLE $Name WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD '$Verifier';
\echo MARK:role-created
CREATE DATABASE $Name WITH OWNER $Name TEMPLATE template0 ENCODING 'UTF8';
\echo MARK:database-created
REVOKE ALL ON DATABASE $Name FROM PUBLIC;
\echo MARK:done
"@
try {
    $marks = @(Invoke-PsqlAsAdmin $sql $AdminPassword)
    $psqlExit = $LASTEXITCODE
} finally { $AdminPassword.Dispose() }
$sql = $null
$Verifier = $null
if ($psqlExit -ne 0 -or -not ($marks -contains "MARK:done")) {
    if ($marks -contains "MARK:role-created") {
        Write-Host "psql failed AFTER creating the role '$Name' (exit $psqlExit). The encrypted store is kept."
        Write-Host "Remove what was created with: powershell -ExecutionPolicy Bypass -File backend\scripts\cleanup_test_database.ps1"
    } else {
        Remove-Item -LiteralPath $SecretFile -Force
        Write-Host "psql failed before creating anything (exit $psqlExit). The encrypted store was removed again."
    }
    throw "Role/database creation did not complete. Nothing was migrated."
}
Write-Host "Role and database '$Name' created."

# 5. Read-only check, migrations, read-only check - DATABASE_URL only in this script's own process.
$previousDatabaseUrl = $env:DATABASE_URL
$migrated = $false
try {
    $env:DATABASE_URL = $Url
    Push-Location -LiteralPath $Backend
    try {
        & $BackendPython -I scripts\integration_db_check.py --env DATABASE_URL --expect fresh
        if ($LASTEXITCODE -ne 0) { throw "The safety check refused the new database. Nothing was migrated." }
    } finally { Pop-Location }

    Push-Location -LiteralPath $RepoRoot   # alembic.ini lives here
    try {
        & $BackendPython -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed." }
    } finally { Pop-Location }

    Push-Location -LiteralPath $Backend
    try {
        & $BackendPython -I scripts\integration_db_check.py --env DATABASE_URL --expect migrated
        if ($LASTEXITCODE -ne 0) { throw "The post-migration safety check failed." }
    } finally { Pop-Location }
    $migrated = $true
} catch {
    Write-Host "Stopped after creating '$Name': $($_.Exception.Message)"
    Write-Host "The role, the database and the encrypted store are kept. Remove them with:"
    Write-Host "  powershell -ExecutionPolicy Bypass -File backend\scripts\cleanup_test_database.ps1"
    throw
} finally {
    if ($null -eq $previousDatabaseUrl) { Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue }
    else { $env:DATABASE_URL = $previousDatabaseUrl }
    $Url = $null
}
if ($migrated) {
    Write-Host ""
    Write-Host "Done: '$Name' is created and migrated. Nothing was written to .env or to any environment variable."
    Write-Host "Run the tests with:  powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1 -PreflightOnly"
}
