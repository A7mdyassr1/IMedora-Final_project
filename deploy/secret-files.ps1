# Shared by the scripts in this folder.
function New-Secret([int]$Length) {
    # Letters and digits without 0/O and 1/l/I. 56 characters; bytes above 223 are skipped, so each is equally likely.
    $alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'.Substring(0, 56)
    $random = [Security.Cryptography.RandomNumberGenerator]::Create(); $byte = New-Object byte[] 1; $text = ''
    while ($text.Length -lt $Length) { $random.GetBytes($byte); if ($byte[0] -lt 224) { $text += $alphabet[$byte[0] % 56] } }
    $random.Dispose(); $text
}

function Write-SecretFile([string]$Path, [string]$Text) {
    # Closed to other Windows accounts BEFORE the secret is in it. Never replaces a file.
    New-Item -ItemType File $Path | Out-Null
    icacls $Path /inheritance:r /grant:r "$([Security.Principal.WindowsIdentity]::GetCurrent().Name):F" '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "The rights of $Path could not be set." }
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding $false))
}
