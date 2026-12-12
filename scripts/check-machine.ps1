# Reports this computer's specs for running THADAM and its local AI model. READ-ONLY: it changes nothing,
# installs nothing and downloads nothing. A new Claude session runs it first (docs/HANDOFF.md §3) and adapts the
# setup to what it prints. Works on Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = 'Continue'
function Out-Line($k, $v) { "{0,-30} {1}" -f $k, $v }

"== Computer"
$os = Get-CimInstance Win32_OperatingSystem
Out-Line 'Windows' "$($os.Caption) $($os.Version)"
Out-Line 'RAM (GB)' ([math]::Round($os.TotalVisibleMemorySize / 1MB, 1))
Out-Line 'RAM free now (GB)' ([math]::Round($os.FreePhysicalMemory / 1MB, 1))
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
Out-Line 'CPU' "$($cpu.Name.Trim()) ($($cpu.NumberOfCores) cores, $($cpu.NumberOfLogicalProcessors) threads)"

"`n== Graphics"
foreach ($g in Get-CimInstance Win32_VideoController) { Out-Line 'Adapter' "$($g.Name) (driver $($g.DriverVersion))" }
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    # Win32_VideoController caps memory at 4 GB, so the NVIDIA tool is the source for VRAM.
    $q = & nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv,noheader 2>&1
    Out-Line 'NVIDIA (nvidia-smi)' "$q"
} else {
    Out-Line 'NVIDIA (nvidia-smi)' 'not found: no NVIDIA GPU, or its driver is not installed'
}

"`n== Disks (local)"
foreach ($d in Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3') {
    Out-Line "Drive $($d.DeviceID)" ("{0} GB free of {1} GB" -f [math]::Round($d.FreeSpace / 1GB, 1), [math]::Round($d.Size / 1GB, 1))
}

"`n== Docker"
$dk = Get-Command docker -ErrorAction SilentlyContinue
if ($dk) {
    Out-Line 'docker' ((& docker --version 2>&1) -join ' ')
    $mem = & docker info --format '{{.MemTotal}} {{.NCPU}}' 2>$null
    if ($LASTEXITCODE -eq 0 -and $mem) {
        $p = $mem -split ' '
        Out-Line 'Docker engine' ("running; {0} GB RAM and {1} CPUs available to containers" -f [math]::Round([double]$p[0] / 1GB, 1), $p[1])
    } else { Out-Line 'Docker engine' 'not running (start Docker Desktop)' }
} else { Out-Line 'docker' 'not installed' }
$wslcfg = Join-Path $env:USERPROFILE '.wslconfig'
Out-Line '.wslconfig' ($(if (Test-Path $wslcfg) { ((Get-Content $wslcfg) -join '; ') } else { 'none (WSL2 default: half of RAM)' }))

"`n== Ollama"
$ol = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ol) {
    $guess = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path $guess) { $ol = Get-Item $guess }
}
if ($ol) {
    Out-Line 'ollama' ((& $ol.Source --version 2>&1) -join ' ')
} else { Out-Line 'ollama' 'not installed' }
foreach ($n in 'OLLAMA_MODELS', 'OLLAMA_NO_CLOUD', 'OLLAMA_HOST') {
    Out-Line "$n (user setting)" ([Environment]::GetEnvironmentVariable($n, 'User'))
}
try {
    $v = Invoke-RestMethod -TimeoutSec 3 http://127.0.0.1:11434/api/version
    Out-Line 'server' "answering, version $($v.version)"
    $tags = Invoke-RestMethod -TimeoutSec 5 http://127.0.0.1:11434/api/tags
    foreach ($m in $tags.models) { Out-Line 'model' ("{0}  {1:N1} GB  {2}" -f $m.name, ($m.size / 1GB), $m.digest.Substring(0, 12)) }
    if (-not $tags.models) { Out-Line 'model' 'none downloaded' }
    $ps = Invoke-RestMethod -TimeoutSec 5 http://127.0.0.1:11434/api/ps
    foreach ($m in $ps.models) {
        $share = if ($m.size) { [math]::Round(100 * $m.size_vram / $m.size) } else { 0 }
        Out-Line 'loaded now' ("{0}: {1}% in GPU memory" -f $m.name, $share)
    }
} catch { Out-Line 'server' 'not answering on 127.0.0.1:11434 (Ollama not running?)' }
# What the running server actually uses (the user settings above only count after Ollama restarts).
$log = Join-Path $env:LOCALAPPDATA 'Ollama\server.log'
if (Test-Path $log) {
    $cfg = Select-String -Path $log -Pattern 'server config' | Select-Object -Last 1
    if ($cfg) {
        foreach ($n in 'OLLAMA_MODELS', 'OLLAMA_NO_CLOUD', 'OLLAMA_HOST') {
            $m = [regex]::Match($cfg.Line, "$n" + ':.*?(?= OLLAMA_|\])')
            Out-Line "$n (server uses)" ($(if ($m.Success) { $m.Value.Substring($n.Length + 1) } else { '?' }))
        }
    }
    $gpu = Select-String -Path $log -Pattern 'inference compute|no compatible GPUs' | Select-Object -Last 1
    if ($gpu) { Out-Line 'server GPU line' ($gpu.Line -replace '^.*?msg=', '') }
} else { Out-Line 'server.log' 'not found' }
