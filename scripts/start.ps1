# Starts the Cyber Patrol Workbench and waits until every required part reports OK.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker Desktop is not running. Start it, wait for 'Engine running', then run this again."
    exit 1
}

& (Join-Path $PSScriptRoot 'init-env.ps1')

docker compose up -d --build
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose failed (see messages above)."; exit 1 }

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
