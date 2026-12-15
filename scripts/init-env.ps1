# Creates .env from .env.example on first run and fills every empty secret with a random value.
# Safe to run again: existing values in .env are never changed; a secret added by a newer version is appended.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
$example = Join-Path $root '.env.example'

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    # URL-safe base64 without padding: no characters that need quoting in .env or URLs.
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

$secretNames = @('POSTGRES_PASSWORD', 'THADAM_OWNER_DB_PASSWORD', 'THADAM_APP_DB_PASSWORD', 'REDIS_PASSWORD', 'THADAM_APP_KEY', 'CAPTURE_BUS_PASSWORD', 'CAPTURE_BUS_WORKER_PASSWORD')
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Get-TextKey([string]$appKey) {
    # F06: the complaint-text key is HKDF-SHA256(THADAM_APP_KEY, salt = none, info = "thadam narrative v1"),
    # 32 bytes, as URL-safe base64 (a Fernet key). The api derives the same value and refuses to start if
    # .env holds a different one (app/pii.py check_text_key), so a mistake here cannot pass unnoticed.
    $extract = New-Object System.Security.Cryptography.HMACSHA256 -ArgumentList (, (New-Object byte[] 32))
    $prk = $extract.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($appKey))
    $extract.Dispose()
    $info = [System.Text.Encoding]::ASCII.GetBytes('thadam narrative v1') + [byte[]](1)
    $expand = New-Object System.Security.Cryptography.HMACSHA256 -ArgumentList (, $prk)
    $okm = $expand.ComputeHash($info)
    $expand.Dispose()
    return [Convert]::ToBase64String($okm).Replace('+', '-').Replace('/', '_')
}

function Add-TextKey([string]$path) {
    $lines = [System.IO.File]::ReadAllLines($path)
    if (@($lines | Where-Object { $_ -match '^THADAM_TEXT_KEY=.+' }).Count -gt 0) { return $false }
    $appLine = @($lines | Where-Object { $_ -match '^THADAM_APP_KEY=.+' })[0]
    $key = Get-TextKey (($appLine -split '=', 2)[1])
    $kept = @($lines | Where-Object { $_ -notmatch '^THADAM_TEXT_KEY=' }) + "THADAM_TEXT_KEY=$key"
    [System.IO.File]::WriteAllText($path, (($kept -join "`n") + "`n"), $utf8)
    return $true
}

if (Test-Path $envFile) {
    # Never change an existing value. Only add a secret that a newer version needs and .env lacks.
    $have = @([System.IO.File]::ReadAllLines($envFile) | ForEach-Object { ($_ -split '=', 2)[0] })
    $missing = @($secretNames | Where-Object { $have -notcontains $_ })
    if ($missing.Count -gt 0) {
        $add = ($missing | ForEach-Object { "$_=$(New-Secret)" }) -join "`n"
        $text = [System.IO.File]::ReadAllText($envFile)
        if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text += "`n" }
        [System.IO.File]::WriteAllText($envFile, $text + $add + "`n", $utf8)
    }
    $textKeyAdded = Add-TextKey $envFile
    if ($textKeyAdded) { $missing += 'THADAM_TEXT_KEY' }
    if ($missing.Count -eq 0) { Write-Host ".env already exists - left unchanged."; exit 0 }
    Write-Host ".env kept; added new secret(s): $($missing -join ', ')"
    exit 0
}
$out = foreach ($line in [System.IO.File]::ReadAllLines($example)) {
    $name = ($line -split '=', 2)[0]
    if ($secretNames -contains $name -and $line -eq "$name=") { "$name=$(New-Secret)" } else { $line }
}
# UTF-8 without BOM, LF endings: docker compose reads it cleanly.
[System.IO.File]::WriteAllText($envFile, (($out -join "`n") + "`n"), $utf8)
$null = Add-TextKey $envFile
Write-Host "Created .env with new random secrets."
