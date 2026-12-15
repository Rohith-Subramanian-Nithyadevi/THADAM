# Writes a SYNTHETIC NCRP file (CSV + XLSX, PLACEHOLDER layout) into .\lab-output for testing intake (F05).
#   scripts\lab-ncrp.ps1 -Seed 1 -Rows 200 [-Portal]   (-Portal: also the five-sheet portal-layout XLSX)
# Same seed and row count = byte-identical files (the SHA-256 values printed at the end are the same).
param([int]$Seed = 1, [int]$Rows = 200, [switch]$Portal)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$out = Join-Path $root 'lab-output'
New-Item -ItemType Directory -Force $out | Out-Null
$ErrorActionPreference = 'Continue'
# Runs in the lab image with no network at all; only the output folder is shared.
docker compose --profile lab build lab-web
if ($LASTEXITCODE -ne 0) { Write-Host "Could not build the lab image (see messages above)."; exit 1 }
docker run --rm --network none --read-only --tmpfs /tmp:size=64m -v "${out}:/out" thadam-lab:0.1.0 python -m labkit.ncrp_gen --seed $Seed --rows $Rows --out /out $(if ($Portal) { "--portal" })
if ($LASTEXITCODE -ne 0) { Write-Host "The generator failed (see messages above)."; exit 1 }
Write-Host "Written to $out (every file and row is SYNTHETIC; layout is PLACEHOLDER - NOT THE OFFICIAL SCHEMA)."
