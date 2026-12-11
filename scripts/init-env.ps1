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

$secretNames = @('POSTGRES_PASSWORD', 'THADAM_OWNER_DB_PASSWORD', 'THADAM_APP_DB_PASSWORD', 'REDIS_PASSWORD', 'THADAM_APP_KEY')
$utf8 = New-Object System.Text.UTF8Encoding($false)

if (Test-Path $envFile) {
    # Never change an existing value. Only add a secret that a newer version needs and .env lacks.
    $have = @([System.IO.File]::ReadAllLines($envFile) | ForEach-Object { ($_ -split '=', 2)[0] })
    $missing = @($secretNames | Where-Object { $have -notcontains $_ })
    if ($missing.Count -eq 0) { Write-Host ".env already exists - left unchanged."; exit 0 }
    $add = ($missing | ForEach-Object { "$_=$(New-Secret)" }) -join "`n"
    $text = [System.IO.File]::ReadAllText($envFile)
    if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text += "`n" }
    [System.IO.File]::WriteAllText($envFile, $text + $add + "`n", $utf8)
    Write-Host ".env kept; added new secret(s): $($missing -join ', ')"
    exit 0
}
$out = foreach ($line in [System.IO.File]::ReadAllLines($example)) {
    $name = ($line -split '=', 2)[0]
    if ($secretNames -contains $name -and $line -eq "$name=") { "$name=$(New-Secret)" } else { $line }
}
# UTF-8 without BOM, LF endings: docker compose reads it cleanly.
[System.IO.File]::WriteAllText($envFile, (($out -join "`n") + "`n"), $utf8)
Write-Host "Created .env with new random secrets."
