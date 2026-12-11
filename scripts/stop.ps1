# Stops all services. Data (database, queue, evidence files) is kept in Docker volumes.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
docker compose --profile test down
