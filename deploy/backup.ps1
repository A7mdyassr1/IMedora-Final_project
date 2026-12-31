<#
Backs up the running IMedora Docker installation: database, attachments, avatars and the AI document index.

    powershell -ExecutionPolicy Bypass -File deploy\backup.ps1 [-Folder D:\imedora\backups\docker]

It stops ONLY the backend for a few seconds, so that database and files match, and always starts it again. It changes no
data and deletes no volume. deploy\secrets, deploy\*\keys and deploy\ai\.env are NOT included: keep a copy of them in a
safe place of your own. Prove every backup with deploy\check-backup.ps1.
#>
param([string]$Folder = 'D:\imedora\backups\docker')
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)

function Assert-Success([string]$What) { if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE). This backup is not usable." } }

$to = Join-Path $Folder (Get-Date -Format 'yyyyMMdd-HHmmss')
New-Item -ItemType Directory $to | Out-Null
$backend = docker compose ps -q backend; Assert-Success 'Finding the backend'
if (-not $backend) { throw 'The backend is not running. Start the installation first.' }
docker compose stop backend; Assert-Success 'Stopping the backend'
try {
    Get-Content deploy\row-counts.sql | docker compose exec -T database psql -U imedora -d imedora -X -tA -v ON_ERROR_STOP=1 | Set-Content "$to\row-counts.txt" -Encoding ascii
    Assert-Success 'Counting the rows'
    docker compose exec -T database pg_dump -U imedora -Fc -f /tmp/imedora-backup.dump imedora; Assert-Success 'pg_dump'
    docker compose cp database:/tmp/imedora-backup.dump "$to\imedora.dump"; Assert-Success 'Copying the dump'
    docker compose exec -T database rm /tmp/imedora-backup.dump; Assert-Success 'Removing the temporary dump'
    docker run --rm --network none -v imedora_attachments:/data/attachments:ro -v imedora_avatars:/data/avatars:ro -v imedora_ai_index:/data/ai_index:ro `
        -v "${to}:/backup" postgres:17 tar -czf /backup/files.tar.gz -C /data attachments avatars ai_index
    Assert-Success 'Archiving the files'
}
finally {
    # Only this container: 'docker compose start' could also run the migration job again.
    docker start $backend | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Warning "The backend did not start again. Run: docker start $backend" }
}
Get-ChildItem $to -File | Get-FileHash -Algorithm SHA256 | ForEach-Object { "$($_.Hash)  $(Split-Path $_.Path -Leaf)" } | Set-Content "$to\SHA256.txt" -Encoding ascii
Write-Output "Backup written: $to"
Write-Output "Now prove it:   powershell -ExecutionPolicy Bypass -File deploy\check-backup.ps1 -Backup $to"
