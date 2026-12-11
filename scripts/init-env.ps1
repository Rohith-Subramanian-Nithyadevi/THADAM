# Creates .env from .env.example on first run and fills every empty secret with a random value.
# Safe to run again: an existing .env is never overwritten.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
$example = Join-Path $root '.env.example'

if (Test-Path $envFile) {
    Write-Host ".env already exists - left unchanged."
    exit 0
}

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    # URL-safe base64 without padding: no characters that need quoting in .env or URLs.
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

$secretNames = @('POSTGRES_PASSWORD', 'THADAM_OWNER_DB_PASSWORD', 'THADAM_APP_DB_PASSWORD', 'REDIS_PASSWORD')
$out = foreach ($line in [System.IO.File]::ReadAllLines($example)) {
    $name = ($line -split '=', 2)[0]
    if ($secretNames -contains $name -and $line -eq "$name=") { "$name=$(New-Secret)" } else { $line }
}
# UTF-8 without BOM, LF endings: docker compose reads it cleanly.
[System.IO.File]::WriteAllText($envFile, (($out -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Created .env with new random secrets."
