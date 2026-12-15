# Runs the UI tests (in the image build) and the backend tests (inside the compose network, against the real services).
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
& (Join-Path $PSScriptRoot 'init-env.ps1')
# Docker writes progress on stderr; exit codes are checked instead (see start.ps1).
$ErrorActionPreference = 'Continue'
# 1. UI: typecheck and tests (always re-run so the output is shown).
docker build --progress=plain --no-cache-filter frontend-test --target frontend-test -f backend/Dockerfile .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# 2. Backend: tests against the real services, including the scam lab (started here if it is not running;
#    it only serves SYNTHETIC pages on its internal network and does not change the network mode of the app).
$labWasRunning = [bool](docker compose --profile lab ps --status running -q lab-web 2> $null)
docker compose --profile lab up -d --build --wait lab-infra lab-web
if ($LASTEXITCODE -ne 0) { Write-Host "The scam lab did not start."; exit $LASTEXITCODE }
docker compose --profile test build tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# F09: the capture services in lab mode (the proxy then allows only the lab network). The mode the proxy had
# before is put back afterwards.
$proxyMode = (docker compose exec -T egress-proxy printenv NETWORK_MODE 2> $null)
$savedMode = $env:NETWORK_MODE
$env:NETWORK_MODE = 'lab'
docker compose up -d --build --wait capture-bus egress-proxy capture
$capUp = $LASTEXITCODE
if ($null -eq $savedMode) { Remove-Item Env:NETWORK_MODE -ErrorAction SilentlyContinue } else { $env:NETWORK_MODE = $savedMode }
if ($capUp -ne 0) { Write-Host "The capture services did not start."; exit $capUp }
docker compose --profile test --profile lab run --rm tests pytest -v @args
$code = $LASTEXITCODE
# F09 isolation, checked from inside the capture container itself.
Write-Host "Capture isolation check (inside the capture container):"
docker compose exec -T capture python3 -m capture_svc.isolation_check
if ($LASTEXITCODE -ne 0 -and $code -eq 0) { $code = $LASTEXITCODE }
if ($proxyMode -and $proxyMode.Trim() -ne 'lab') {
    $env:NETWORK_MODE = $proxyMode.Trim()
    docker compose up -d --no-deps egress-proxy *> $null
    if ($null -eq $savedMode) { Remove-Item Env:NETWORK_MODE -ErrorAction SilentlyContinue } else { $env:NETWORK_MODE = $savedMode }
}
# Leave the lab as it was: stop it again if this script started it.
if (-not $labWasRunning) { docker compose --profile lab stop lab-infra lab-web *> $null }
exit $code
