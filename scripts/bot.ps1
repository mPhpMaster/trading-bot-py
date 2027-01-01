param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "stop", "restart", "status", "logs")]
    [string]$Action = "status"
)

$ErrorActionPreference = "Stop"

$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir     = Split-Path -Parent $ScriptDir
$FrontendDir = Join-Path $RootDir "frontend"
$RunDir      = Join-Path $RootDir ".run"
$BackendPid  = Join-Path $RunDir "backend.pid"
$FrontendPid = Join-Path $RunDir "frontend.pid"
$BackendLog  = Join-Path $RunDir "backend.log"
$BackendErr  = Join-Path $RunDir "backend.err.log"
$FrontendLog = Join-Path $RunDir "frontend.log"
$FrontendErr = Join-Path $RunDir "frontend.err.log"

$BackendPort  = 8010
$FrontendPort = 5173

function Ensure-RunDir {
    if (-not (Test-Path $RunDir)) {
        New-Item -ItemType Directory -Path $RunDir | Out-Null
    }
}

function Get-ListeningPid([int]$Port) {
    try {
        $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($conn) { return [int]$conn.OwningProcess }
    } catch {}
    return $null
}

function Get-ProcessCmdLine([int]$ProcessId) {
    try {
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction SilentlyContinue
        if ($p) { return [string]$p.CommandLine }
    } catch {}
    return ""
}

function Test-BotBackendHealthy {
    try {
        $res = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/health" -TimeoutSec 2 -ErrorAction Stop
        return ($res.status -eq "ok" -and $res.service -eq "multi-broker-trading-bot")
    } catch {
        return $false
    }
}

function Get-SavedPid([string]$PidFile) {
    if (Test-Path $PidFile) {
        $raw = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        $parsed = 0
        if ($raw -and [int]::TryParse($raw.Trim(), [ref]$parsed)) {
            if (Get-Process -Id $parsed -ErrorAction SilentlyContinue) {
                return $parsed
            }
        }
    }
    return $null
}

function Kill-ProcessTree([int]$ProcessId) {
    if ($ProcessId -le 0) { return }
    try {
        & taskkill /PID $ProcessId /T /F 2>$null | Out-Null
    } catch {}
}

function Stop-ServiceClean([string]$Name, [string]$PidFile, [int]$Port, [string]$ExpectedPattern) {
    $stopped = $false
    $saved = Get-SavedPid $PidFile
    if ($saved) {
        Kill-ProcessTree $saved
        $stopped = $true
    }
    if (Test-Path $PidFile) {
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }
    $portPid = Get-ListeningPid $Port
    if ($portPid) {
        $cmd = Get-ProcessCmdLine $portPid
        if ($cmd -match $ExpectedPattern) {
            Kill-ProcessTree $portPid
            $stopped = $true
        } else {
            Write-Host "[WARN]  Port $Port is used by another program (PID $portPid) — leaving it untouched." -ForegroundColor Yellow
        }
    }
    if ($stopped) {
        Write-Host "[STOP]  $Name stopped (port $Port)." -ForegroundColor Yellow
    } else {
        Write-Host "[INFO]  $Name was not running (port $Port)." -ForegroundColor DarkGray
    }
}

function Start-All {
    Ensure-RunDir

    $existingBack = Get-ListeningPid $BackendPort
    if ($existingBack) {
        if (Test-BotBackendHealthy) {
            Write-Host "[INFO]  Backend already running on http://127.0.0.1:$BackendPort (PID $existingBack)." -ForegroundColor Cyan
        } else {
            $cmd = Get-ProcessCmdLine $existingBack
            Write-Host "[ERROR] Port $BackendPort is occupied by another process (PID $existingBack): $cmd" -ForegroundColor Red
            exit 1
        }
    } else {
        $venvPy = Join-Path $RootDir ".venv\Scripts\python.exe"
        $pyExe  = if (Test-Path $venvPy) { $venvPy } else { "python" }
        $proc = Start-Process -FilePath $pyExe `
            -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort", "--reload") `
            -WorkingDirectory $RootDir `
            -RedirectStandardOutput $BackendLog `
            -RedirectStandardError $BackendErr `
            -WindowStyle Hidden `
            -PassThru
        Set-Content -Path $BackendPid -Value $proc.Id
        Write-Host "[START] Backend started on http://127.0.0.1:$BackendPort (PID $($proc.Id))." -ForegroundColor Green
    }

    $existingFront = Get-ListeningPid $FrontendPort
    if ($existingFront) {
        $cmd = Get-ProcessCmdLine $existingFront
        if ($cmd -match "trading-bot|vite") {
            Write-Host "[INFO]  Frontend already running on http://127.0.0.1:$FrontendPort (PID $existingFront)." -ForegroundColor Cyan
        } else {
            Write-Host "[ERROR] Port $FrontendPort is occupied by another process (PID $existingFront): $cmd" -ForegroundColor Red
            exit 1
        }
    } else {
        $npmCmd = (Get-Command npm.cmd -ErrorAction SilentlyContinue)
        $exe    = if ($npmCmd) { $npmCmd.Source } else { "npm.cmd" }
        $proc = Start-Process -FilePath $exe `
            -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "$FrontendPort") `
            -WorkingDirectory $FrontendDir `
            -RedirectStandardOutput $FrontendLog `
            -RedirectStandardError $FrontendErr `
            -WindowStyle Hidden `
            -PassThru
        Set-Content -Path $FrontendPid -Value $proc.Id
        Write-Host "[START] Frontend started on http://127.0.0.1:$FrontendPort (PID $($proc.Id))." -ForegroundColor Green
    }

    $healthy = $false
    for ($i = 0; $i -lt 16; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-BotBackendHealthy) { $healthy = $true; break }
    }
    if ($healthy) {
        Write-Host "[READY] Dashboard: http://127.0.0.1:$FrontendPort | API Docs: http://127.0.0.1:$BackendPort/docs" -ForegroundColor Green
    } else {
        Write-Host "[WARN]  Backend did not respond on :$BackendPort yet; check logs in .run\" -ForegroundColor Yellow
    }
}

function Stop-All {
    Stop-ServiceClean -Name "Backend"  -PidFile $BackendPid  -Port $BackendPort  -ExpectedPattern "uvicorn|app\.main:app|trading-bot"
    Stop-ServiceClean -Name "Frontend" -PidFile $FrontendPid -Port $FrontendPort -ExpectedPattern "vite|trading-bot"
}

function Show-Status {
    $bPid = Get-ListeningPid $BackendPort
    $fPid = Get-ListeningPid $FrontendPort
    Write-Host "=== Multi-Broker Trading Bot Status ===" -ForegroundColor Cyan
    if ($bPid -and (Test-BotBackendHealthy)) {
        Write-Host "  Backend  (:$BackendPort)  : RUNNING (PID $bPid) -> http://127.0.0.1:$BackendPort" -ForegroundColor Green
    } elseif ($bPid) {
        Write-Host "  Backend  (:$BackendPort)  : PORT CONFLICT (PID $bPid is not trading-bot)" -ForegroundColor Yellow
    } else {
        Write-Host "  Backend  (:$BackendPort)  : STOPPED" -ForegroundColor Red
    }
    if ($fPid) {
        Write-Host "  Frontend (:$FrontendPort) : RUNNING (PID $fPid) -> http://127.0.0.1:$FrontendPort" -ForegroundColor Green
    } else {
        Write-Host "  Frontend (:$FrontendPort) : STOPPED" -ForegroundColor Red
    }
}

function Show-Logs {
    Write-Host "=== Backend Logs (last 25 lines) ===" -ForegroundColor Cyan
    if (Test-Path $BackendErr) { Get-Content $BackendErr -Tail 25 }
    if (Test-Path $BackendLog) { Get-Content $BackendLog -Tail 25 }
    Write-Host "`n=== Frontend Logs (last 25 lines) ===" -ForegroundColor Cyan
    if (Test-Path $FrontendLog) { Get-Content $FrontendLog -Tail 25 }
    if (Test-Path $FrontendErr) { Get-Content $FrontendErr -Tail 25 }
}

switch ($Action) {
    "start"   { Start-All }
    "stop"    { Stop-All }
    "restart" { Stop-All; Start-Sleep -Seconds 1; Start-All }
    "status"  { Show-Status }
    "logs"    { Show-Logs }
}
