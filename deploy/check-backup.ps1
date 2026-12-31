<#
Proves a backup by restoring it into a throwaway PostgreSQL container, never into the running installation.

    powershell -ExecutionPolicy Bypass -File deploy\check-backup.ps1 -Backup D:\imedora\backups\docker\<time>

The container 'imedora-restore-check' has no network and no volume (its data is in memory) and is removed at the end. The
running containers and their volumes are not used. Exit code 0: file hashes, the row count of every table and every
attachment file agree with the backup.
#>
param([Parameter(Mandatory = $true)][string]$Backup)
$ErrorActionPreference = 'Stop'
$name = 'imedora-restore-check'
$Backup = (Resolve-Path $Backup).Path

function Assert-Success([string]$What) { if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." } }

foreach ($line in Get-Content "$Backup\SHA256.txt") {
    $hash, $file = $line -split '  ', 2
    if ((Get-FileHash "$Backup\$file" -Algorithm SHA256).Hash -ne $hash) { throw "$file has changed since the backup." }
}
if (docker ps -a --filter "name=^/$name$" --format '{{.Names}}') { throw "A container named $name already exists. Look at it before removing it." }
docker run -d --name $name --network none --memory 512m --tmpfs /var/lib/postgresql/data:rw,size=512m -v "${Backup}:/backup:ro" `
    -e POSTGRES_USER=imedora -e POSTGRES_DB=imedora -e "POSTGRES_PASSWORD=$([guid]::NewGuid())" postgres:17 | Out-Null
Assert-Success 'Starting the throwaway container'
try {
    foreach ($try in 1..60) {
        docker exec $name pg_isready -q -h 127.0.0.1 -U imedora -d imedora
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    Assert-Success 'Waiting for the throwaway server'
    docker exec $name psql -U imedora -d imedora -X -q -c 'CREATE ROLE imedora_app NOLOGIN'
    Assert-Success 'Creating the role that the backup refers to'
    docker exec $name pg_restore -U imedora -d imedora --no-owner --exit-on-error --single-transaction /backup/imedora.dump
    Assert-Success 'pg_restore'
    $found = @(Get-Content "$PSScriptRoot\row-counts.sql" | docker exec -i $name psql -U imedora -d imedora -X -tA -v ON_ERROR_STOP=1)
    Assert-Success 'Counting the rows'
    $different = @(Compare-Object @(Get-Content "$Backup\row-counts.txt") $found)
    if ($found.Count -eq 0 -or $different.Count) { throw "The restored row counts differ: $($different.InputObject -join ', ')" }

    $rows = @('SELECT substr(file_url, 7) FROM attachments ORDER BY 1' | docker exec -i $name psql -U imedora -d imedora -X -tA -v ON_ERROR_STOP=1 | Where-Object { $_ })
    Assert-Success 'Reading the attachments'
    $files = @(docker exec $name tar -tzf /backup/files.tar.gz); Assert-Success 'Reading files.tar.gz'
    $missing = @($rows | Where-Object { "attachments/$_" -notin $files })
    if ($missing.Count) { throw "$($missing.Count) attachment files are missing from files.tar.gz." }
    Write-Output "OK: $($found.Count) tables restored with equal row counts; all $($rows.Count) attachment files are in the archive."
}
finally {
    docker rm -f $name | Out-Null
}
