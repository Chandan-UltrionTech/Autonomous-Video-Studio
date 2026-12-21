<#
.SYNOPSIS
    Start all 4 local Autonomous Video Studio services from a single terminal.
    Press Ctrl+C to stop all services cleanly.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Load non-empty .env entries into this process (inherited by all child processes)
if (Test-Path "$Root\.env") {
    Get-Content "$Root\.env" | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $value = $parts[1].Trim()
            if ($value) {
                [Environment]::SetEnvironmentVariable($parts[0].Trim(), $value, "Process")
            }
        }
    }
}

$WebPort = if ($env:STUDIO_WEB_PORT) { $env:STUDIO_WEB_PORT } else { "5173" }
$Uvicorn = "$Root\.venv\Scripts\uvicorn.exe"
$Python  = "$Root\.venv\Scripts\python.exe"
$NpmCmd  = (Get-Command npm.cmd -ErrorAction Stop).Source

$procs = @()
try {
    Write-Host "Starting Autonomous Video Studio (4 services)..." -ForegroundColor Cyan

    $procs += Start-Process -FilePath $Uvicorn -ArgumentList "studio.api:app", "--host", "127.0.0.1", "--port", "8000" -NoNewWindow -PassThru
    $procs += Start-Process -FilePath $Python  -ArgumentList "-m", "studio.worker" -NoNewWindow -PassThru
    $procs += Start-Process -FilePath $Python  -ArgumentList "-m", "studio.worker", "--publisher" -NoNewWindow -PassThru
    $procs += Start-Process -FilePath $NpmCmd  -ArgumentList "--prefix", "web", "run", "dev", "--", "--host", "127.0.0.1", "--port", $WebPort, "--strictPort" -NoNewWindow -PassThru

    Write-Host ""
    Write-Host "  App:      http://127.0.0.1:$WebPort/" -ForegroundColor Green
    Write-Host "  Pricing:  http://127.0.0.1:$WebPort/pricing" -ForegroundColor Green
    Write-Host "  API:      http://127.0.0.1:8000" -ForegroundColor Green
    Write-Host ""
    Write-Host "Press Ctrl+C to stop all 4 services." -ForegroundColor Yellow

    while ($true) {
        Start-Sleep -Seconds 1
        foreach ($p in $procs) {
            if ($p.HasExited) {
                throw "Service PID $($p.Id) exited with code $($p.ExitCode)."
            }
        }
    }
}
finally {
    Write-Host "`nStopping all AVS services..." -ForegroundColor Yellow
    foreach ($p in $procs) {
        if ($p -and -not $p.HasExited) {
            Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        }
    }
    Write-Host "All services stopped." -ForegroundColor Green
}
