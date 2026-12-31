<#
Creates (or renews the rights of) the database role imedora_app and writes its connection to deploy\secrets\app_database_url.

    powershell -ExecutionPolicy Bypass -File deploy\restrict-database-role.ps1

imedora_app reads and writes rows; it cannot change the schema, and the audit log and stock movements are append-only for it
(backend/scripts/setup_db_roles.py, one transaction, checked before the commit). No table row is changed. The backend uses the
role only when docker-compose.app-role.yml is added. Run it again after every migration: new tables need rights too.
It never prints a password.
#>
param(
    [string]$DatabaseContainer = 'imedora-database-1',
    [string]$OwnerUrlFile = "$PSScriptRoot\secrets\database_url",
    [string]$AppUrlFile = "$PSScriptRoot\secrets\app_database_url",
    [string]$Image = 'imedora-backend'
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\secret-files.ps1"

if (Test-Path $AppUrlFile) {
    if ([IO.File]::ReadAllText($AppUrlFile).Trim() -notmatch '://imedora_app:([^@/]+)@') { throw "$AppUrlFile is not a connection of imedora_app." }
    $password = $Matches[1]
}
else {
    if ([IO.File]::ReadAllText($OwnerUrlFile).Trim() -notmatch '^(postgresql(?:\+psycopg2)?://)[^@/]+@(.+)$') { throw "$OwnerUrlFile is not a PostgreSQL connection." }
    $scheme, $server = $Matches[1], $Matches[2]
    $password = New-Secret 40
    Write-SecretFile $AppUrlFile "${scheme}imedora_app:$password@$server"
}
$env:APP_DB_PASSWORD = $password
try {
    docker run --rm --network "container:$DatabaseContainer" --read-only --tmpfs /tmp --cap-drop ALL -e APP_DB_PASSWORD `
        -v "${PSScriptRoot}\..\backend\scripts:/app/scripts:ro" -v "${OwnerUrlFile}:/run/owner_url:ro" $Image `
        sh -c 'export DATABASE_URL=$(cat /run/owner_url); exec python -m scripts.setup_db_roles'
    if ($LASTEXITCODE -ne 0) { throw 'The role was not set up; the database is unchanged.' }
}
finally { Remove-Item Env:APP_DB_PASSWORD }
# Sign in as the new role, with the file the backend will use.
docker run --rm --network "container:$DatabaseContainer" --read-only --tmpfs /tmp --cap-drop ALL -v "${AppUrlFile}:/run/app_url:ro" $Image `
    python -c "import sqlalchemy as s; print('Signed in as', s.create_engine(open('/run/app_url').read().strip()).connect().execute(s.text('select current_user')).scalar())"
if ($LASTEXITCODE -ne 0) { throw 'The new role cannot sign in. Do not add docker-compose.app-role.yml.' }
