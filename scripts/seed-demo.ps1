# Creates (or refreshes) the SYNTHETIC demo accounts and saves their logins to demo-accounts.txt.
# demo-accounts.txt is git-ignored and docker-ignored. Running this again replaces every demo
# password and TOTP secret, and logs the demo accounts out. Start THADAM first (scripts\start.ps1).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$ErrorActionPreference = 'Continue'   # docker writes progress on stderr; the exit code is checked instead

$text = docker compose exec -T api python -m app.seed_demo
if ($LASTEXITCODE -ne 0) {
    Write-Host "Could not create the demo accounts. Is THADAM running? (scripts\start.ps1)"
    exit 1
}
$file = Join-Path $root 'demo-accounts.txt'
[System.IO.File]::WriteAllText($file, (($text -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Saved 6 SYNTHETIC demo logins to demo-accounts.txt (private; not in git)."
Write-Host "Add each TOTP link to an authenticator app before logging in."
