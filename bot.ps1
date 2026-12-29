<#
.SYNOPSIS
    Multi-Broker Trading Bot manager for Windows PowerShell.
.DESCRIPTION
    Start, stop, restart, inspect status, or tail logs for Backend (FastAPI :8000)
    and Frontend (Vite :5173).
.EXAMPLE
    .\bot.ps1 start
    .\bot.ps1 stop
    .\bot.ps1 restart
    .\bot.ps1 status
    .\bot.ps1 logs
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "stop", "restart", "status", "logs", "help")]
    [string]$Action = "help"
)

$ErrorActionPreference = "Stop"

$RootDir     = Split-Path -Parent $MyInvocation.MyCommand.Path
$FrontendDir = Join-Path $RootDir "frontend"
$RunDir      = Join-Path $RootDir ".run"
$BackendPid  = Join-Path $RunDir "backend.pid"
$FrontendPid = Join-Path $RunDir "frontend.pid"
$BackendLog  = Join-Path $RunDir "backend.log"
$BackendErr  = Join-Path $RunDir "backend.err.log"
$FrontendLog = Join-Path $RunDir "frontend.log"
$FrontendErr = Join-Path $RunDir "frontend.err.log"

$BackendPort  = 8000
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

function Stop-ServiceClean([string]$Name, [string]$PidFile, [int]$Port) {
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
        Kill-ProcessTree $portPid
        $stopped = $true
    }
    if ($stopped) {
        Write-Host "[STOP]  $Name stopped (port $Port)." -ForegroundColor Yellow
    } else {
        Write-Host "[INFO]  $Name was not running (port $Port)." -ForegroundColor DarkGray
    }
}

function Start-All {
    Ensure-RunDir

    # 1. Backend
    $existingBack = Get-ListeningPid $BackendPort
    if ($existingBack) {
        Write-Host "[INFO]  Backend already running on http://127.0.0.1:$BackendPort (PID $existingBack)." -ForegroundColor Cyan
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

    # 2. Frontend
    $existingFront = Get-ListeningPid $FrontendPort
    if ($existingFront) {
        Write-Host "[INFO]  Frontend already running on http://127.0.0.1:$FrontendPort (PID $existingFront)." -ForegroundColor Cyan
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

    # Quick health check wait (up to 6s)
    $healthy = $false
    for ($i = 0; $i -lt 12; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $res = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/health" -TimeoutSec 2 -ErrorAction Stop
            if ($res.status -eq "ok") { $healthy = $true; break }
        } catch {}
    }
    if ($healthy) {
        Write-Host "[READY] Dashboard: http://127.0.0.1:$FrontendPort | API Docs: http://127.0.0.1:$BackendPort/docs" -ForegroundColor Green
    } else {
        Write-Host "[WARN]  Services launched; check logs with: .\bot.ps1 logs" -ForegroundColor Yellow
    }
}

function Stop-All {
    Stop-ServiceClean -Name "Backend"  -PidFile $BackendPid  -Port $BackendPort
    Stop-ServiceClean -Name "Frontend" -PidFile $FrontendPid -Port $FrontendPort
}

function Show-Status {
    $bPid = Get-ListeningPid $BackendPort
    $fPid = Get-ListeningPid $FrontendPort
    Write-Host "=== Multi-Broker Trading Bot Status ===" -ForegroundColor Cyan
    if ($bPid) {
        Write-Host "  Backend  (:$BackendPort)  : RUNNING (PID $bPid) -> http://127.0.0.1:$BackendPort" -ForegroundColor Green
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
    default   {
        Write-Host "Usage: .\bot.ps1 {start|stop|restart|status|logs}" -ForegroundColor Cyan
        Show-Status
    }
}
