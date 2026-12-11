# Runs the UI tests (in the image build) and the backend tests (inside the compose network, against the real services).
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
& (Join-Path $PSScriptRoot 'init-env.ps1')
# Docker writes progress on stderr; exit codes are checked instead (see start.ps1).
$ErrorActionPreference = 'Continue'
# 1. UI: typecheck and tests (always re-run so the output is shown).
docker build --progress=plain --no-cache-filter frontend-test --target frontend-test -f backend/Dockerfile .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# 2. Backend: tests against the real services.
docker compose --profile test build tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
docker compose --profile test run --rm tests pytest -v @args
exit $LASTEXITCODE
