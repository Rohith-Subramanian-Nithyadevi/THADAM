# Starts the Cyber Patrol Workbench and waits until every required part reports OK.
#   start.ps1        normal start; network mode offline; the scam lab is stopped if it was running
#   start.ps1 -Lab   also starts the SYNTHETIC scam lab (F03) and sets network mode to "lab" (LAB MODE banner)
param([switch]$Lab)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker Desktop is not running. Start it, wait for 'Engine running', then run this again."
    exit 1
}

& (Join-Path $PSScriptRoot 'init-env.ps1')

# Database first, then make sure its roles exist (safe to repeat; needed when a feature adds a role
# to a database volume created earlier), then everything else. `migrate` runs before api and worker.
# Docker prints progress on stderr; with 'Stop' PowerShell 5.1 would treat that as a failure when the
# output is redirected. Exit codes are checked after each command instead.
$ErrorActionPreference = 'Continue'
docker compose up -d --wait db
if ($LASTEXITCODE -ne 0) { Write-Host "The database did not start (see messages above)."; exit 1 }
docker compose exec -T db sh /docker-entrypoint-initdb.d/01-roles.sh
if ($LASTEXITCODE -ne 0) { Write-Host "Could not set up database roles (see messages above)."; exit 1 }

# Network mode for this start: "lab" only with -Lab. Otherwise the value from .env (default offline) is used
# and the lab is stopped, so the LAB MODE banner never shows without a running lab.
if ($Lab) { $env:NETWORK_MODE = 'lab' } else { Remove-Item Env:NETWORK_MODE -ErrorAction SilentlyContinue }

docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose failed (see messages above)."; exit 1 }

if ($Lab) {
    docker compose --profile lab up -d --build --wait lab-infra lab-web
    if ($LASTEXITCODE -ne 0) { Write-Host "The scam lab did not start (see messages above)."; exit 1 }
    Write-Host "Scam lab running (SYNTHETIC sites, lab DNS 10.231.203.53; reachable only inside Docker's lab network)."
} else {
    docker compose --profile lab stop lab-infra lab-web *> $null
}

$url = 'http://127.0.0.1:8080/api/v1/health'
$deadline = (Get-Date).AddSeconds(120)
$body = $null
Write-Host "Waiting for the system to report healthy (up to 120 s)..."
while ((Get-Date) -lt $deadline) {
    try {
        $resp = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10
        $body = $resp.Content | ConvertFrom-Json
    } catch [System.Net.WebException] {
        if ($_.Exception.Response) {
            $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
            $body = $reader.ReadToEnd() | ConvertFrom-Json
        }
    }
    if ($body -and $body.status -eq 'ok') { break }
    Start-Sleep -Seconds 3
}

if (-not $body) { Write-Host "The api did not answer at $url."; exit 1 }
$body.components | Format-Table @{n='Part';e={$_.label}}, @{n='Status';e={$_.status}}, @{n='Required';e={$_.required}}, @{n='Detail';e={$_.detail}} -AutoSize -Wrap
Write-Host "Overall: $($body.status)   Network mode: $($body.network_mode)"
if ($body.status -ne 'ok') { exit 2 }
