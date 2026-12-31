<#
Gives each of the five demonstration accounts its own random password. The administrator's account is not touched.

    powershell -ExecutionPolicy Bypass -File deploy\separate-demo-passwords.ps1 -Organization CODE
    powershell -ExecutionPolicy Bypass -File deploy\separate-demo-passwords.ps1 -Organization CODE -Undo    # the old shared one

The new passwords are only in deploy\secrets\demo_accounts.txt (git-ignored, closed to other Windows accounts); they are never
printed. Each change signs the account out everywhere and is written to the audit log.
The script finds its files from any folder. -OwnerUrlFile, -SharedFile and -AccountsFile name other ones.
#>
param(
    [Parameter(Mandatory)][string]$Organization,
    [switch]$Undo,
    [string]$EmailDomain = 'imedora.example',
    [string]$DatabaseContainer = 'imedora-database-1',
    [string]$OwnerUrlFile,
    [string]$SharedFile,
    [string]$AccountsFile,
    [string]$Image = 'imedora-backend'
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\secret-files.ps1"

# Not in param(): Windows PowerShell 5.1 leaves $PSScriptRoot empty there for a script with a Mandatory parameter.
function Resolve-SecretPath([string]$Given, [string]$Name) {
    if (-not $Given) { return Join-Path $PSScriptRoot "secrets\$Name" }
    $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Given)    # absolute; the file may not exist yet
}
$OwnerUrlFile = Resolve-SecretPath $OwnerUrlFile 'database_url'
$SharedFile = Resolve-SecretPath $SharedFile 'demo_accounts_password'
$AccountsFile = Resolve-SecretPath $AccountsFile 'demo_accounts.txt'

$emails = 'engineer', 'nurse1', 'nurse2', 'technician1', 'technician2' | ForEach-Object { "$_@$EmailDomain" }
$passwords = @{}
if ($Undo) { $shared = [IO.File]::ReadAllText($SharedFile).Trim(); foreach ($e in $emails) { $passwords[$e] = $shared } }
else {
    # An interrupted run is finished with the passwords that are already in the file.
    if (-not (Test-Path $AccountsFile)) { Write-SecretFile $AccountsFile (($emails | ForEach-Object { "$_  $(New-Secret 14)" }) -join "`r`n") }
    foreach ($line in [IO.File]::ReadAllLines($AccountsFile)) { $e, $p = $line -split '\s+'; $passwords[$e] = $p }
}
foreach ($e in $emails) { if (-not $passwords[$e]) { throw "No password for $e." } }
$env:JWT_SECRET_KEY = New-Secret 64    # the settings need one; it signs nothing here
try {
    foreach ($e in $emails) {
        $env:IMEDORA_USER_PASSWORD = $passwords[$e]
        docker run --rm --network "container:$DatabaseContainer" --read-only --tmpfs /tmp --cap-drop ALL -e APP_ENV=development `
            -e JWT_SECRET_KEY -e IMEDORA_USER_PASSWORD -v "${PSScriptRoot}\..\backend\scripts:/app/scripts:ro" -v "${OwnerUrlFile}:/run/owner_url:ro" $Image `
            sh -c 'export DATABASE_URL=$(cat /run/owner_url); exec python -m scripts.create_user --reset-password --email $0 --organization-code $1' $e $Organization
        if ($LASTEXITCODE -ne 0) { throw "Stopped at $e. Run the same command again to finish." }
    }
}
finally { Remove-Item Env:JWT_SECRET_KEY, Env:IMEDORA_USER_PASSWORD -ErrorAction SilentlyContinue }
