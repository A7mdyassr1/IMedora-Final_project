<#
.SYNOPSIS
    Remove ONLY the disposable `imedora_disposable_test` database and its role, after an explicit typed
    confirmation. Never run automatically; never touches `imedora`, `imedora_test` or anything else.

.DESCRIPTION
    Run it yourself, in your own PowerShell window, from the repository root:
        powershell -ExecutionPolicy Bypass -File backend\scripts\cleanup_test_database.ps1

    1. Validates the fixed target name (exactly `imedora_disposable_test`; `imedora`, `imedora_test`, `postgres`,
       `template0` and `template1` are refused) and asks you to type it exactly.
    2. One psql session as the administrator. Its password is asked for by this script (hidden input,
       Read-Host -AsSecureString) and reaches that one psql process through PGPASSWORD, removed again in
       `finally`; psql runs with -w (never prompts). Before dropping anything it
       stops, changing nothing, if: neither the database nor the role exists; the database is owned by any other
       role; the role has a privilege setup never grants (SUPERUSER, CREATEDB, CREATEROLE, REPLICATION,
       BYPASSRLS); or the role owns or holds privileges on objects in any OTHER database.
    3. DROP DATABASE imedora_disposable_test (fails, changing nothing, while anyone is connected), then
       DROP ROLE imedora_disposable_test. Each only if it exists (a half-finished setup can be removed too).
    4. Asks separately whether to delete the encrypted connection store
       (%LOCALAPPDATA%\imedora\secrets\disposable-test-db.clixml).
#>
[CmdletBinding()]
param(
    [string]$PsqlPath = "",
    [string]$AdminUser = "postgres",
    [ValidateSet("localhost", "127.0.0.1", "::1")][string]$DbHost = "localhost",
    [ValidateRange(1, 65535)][int]$Port = 5432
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

$Name = "imedora_disposable_test"
$Forbidden = @("imedora", "imedora_test", "imedora_integration_test", "imedora_demo", "postgres", "template0", "template1")
if ($Name -cne "imedora_disposable_test" -or ($Forbidden -contains $Name) -or $Name -cnotmatch '^[a-z_][a-z0-9_]*$') {
    throw "Refusing: unexpected target name."
}
$SecretFile = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "imedora\secrets\disposable-test-db.clixml" } else { $null }
if (-not $PsqlPath) {
    $found = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $found) { throw "psql.exe not found. Pass -PsqlPath 'C:\Program Files\PostgreSQL\17\bin\psql.exe'." }
    $PsqlPath = $found.FullName
}

Write-Host "This PERMANENTLY removes the database '$Name' and the role '$Name' on ${DbHost}:$Port,"
Write-Host "with all test data in it. It never touches 'imedora' or 'imedora_test'."
$typed = Read-Host "Type the database name exactly to continue (anything else cancels)"
if ($typed -cne $Name) {
    Write-Host "Not confirmed. Nothing changed."
    exit 1
}

$sql = @"
\set ON_ERROR_STOP on
DO `$`$
DECLARE
  db_oid oid;
  db_owner text;
BEGIN
  SELECT oid, pg_get_userbyid(datdba) INTO db_oid, db_owner FROM pg_database WHERE datname = '$Name';
  IF db_oid IS NULL AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$Name') THEN
    RAISE EXCEPTION 'neither the database nor the role $Name exists - nothing to remove';
  END IF;
  IF db_oid IS NOT NULL AND db_owner <> '$Name' THEN
    RAISE EXCEPTION 'database $Name is owned by %, not by $Name - nothing changed', db_owner;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$Name'
               AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
    RAISE EXCEPTION 'role $Name has a privilege the setup never grants - nothing changed';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_shdepend s JOIN pg_roles r ON r.oid = s.refobjid
              WHERE s.refclassid = 'pg_authid'::regclass AND r.rolname = '$Name'
                AND s.dbid <> 0 AND s.dbid IS DISTINCT FROM db_oid) THEN
    RAISE EXCEPTION 'role $Name owns or holds privileges on objects in another database - nothing changed';
  END IF;
END
`$`$;
\echo MARK:checks-passed
SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname = '$Name') AS has_db \gset
\if :has_db
DROP DATABASE $Name;
\echo MARK:database-dropped
\endif
SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$Name') AS has_role \gset
\if :has_role
DROP ROLE $Name;
\echo MARK:role-dropped
\endif
\echo MARK:done
"@
$AdminPassword = Read-AdminPassword
try {
    $marks = @(Invoke-PsqlAsAdmin $sql $AdminPassword)
    $psqlExit = $LASTEXITCODE
} finally { $AdminPassword.Dispose() }
if ($marks -contains "MARK:database-dropped") { Write-Host "Database '$Name' dropped." }
if ($marks -contains "MARK:role-dropped") { Write-Host "Role '$Name' dropped." }
if ($psqlExit -ne 0 -or -not ($marks -contains "MARK:done")) {
    throw "Cleanup did not complete (psql exit $psqlExit); see the message above. The encrypted store was not touched."
}

if ($SecretFile -and (Test-Path -LiteralPath $SecretFile)) {
    $answer = Read-Host "Also delete the encrypted connection store $SecretFile ? [y/N]"
    if ($answer -cmatch '^[yY]$') {
        Remove-Item -LiteralPath $SecretFile -Force
        Write-Host "Encrypted connection store deleted."
    } else {
        Write-Host "Encrypted connection store kept (it no longer works without the role)."
    }
}
Write-Host "Cleanup finished."
