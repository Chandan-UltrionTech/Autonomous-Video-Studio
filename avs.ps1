<#
.SYNOPSIS
    Single launcher for ALL Autonomous Video Studio services (Docker Compose:
    PostgreSQL db, migrate, backend api, isolated renderer, worker, and frontend web).
    Never prints secrets and never modifies .env.

.EXAMPLES
    .\avs.ps1                 # Build if needed, start everything, wait until healthy, print URL
    .\avs.ps1 -NoBuild        # Fast start without rebuilding images
    .\avs.ps1 -Logs           # Start everything and stream live logs (Ctrl+C stops logs only)
    .\avs.ps1 -CheckOnly      # Validate .env flags, Docker, and Compose config without starting
    .\avs.ps1 -Status         # Show running containers and runtime readiness
    .\avs.ps1 -Stop           # Stop all containers cleanly (keeps database & videos safe)
    .\avs.ps1 -WithPublisher  # Also start the publisher service (still respects STUDIO_NO_SPEND)
    .\avs.ps1 -WithMotion     # Include infra/compose.motion.yaml when AVS_MOTION_SOCKET_DIRECTORY is set
#>
[CmdletBinding()]
param(
    [switch]$Logs,
    [switch]$NoBuild,
    [switch]$CheckOnly,
    [switch]$WithPublisher,
    [switch]$WithMotion,
    [switch]$Status,
    [switch]$Stop,
    [int]$Tail = 80
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# Parse .env into process env without ever printing secret values.
$EnvMap = @{}
$EnvFile = Join-Path $Root ".env"
if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $value = $parts[1].Trim()
            $EnvMap[$key] = $value
            if ($value -and -not [Environment]::GetEnvironmentVariable($key, "Process")) {
                [Environment]::SetEnvironmentVariable($key, $value, "Process")
            }
        }
    }
}

function Get-EnvVal([string]$Name, [string]$Default = "") {
    $v = [Environment]::GetEnvironmentVariable($Name, "Process")
    if ([string]::IsNullOrEmpty($v)) { return $Default }
    return $v
}

function Write-Check([string]$Level, [string]$Label, [string]$Detail) {
    $color = switch ($Level) {
        "OK"   { "Green" }
        "WARN" { "Yellow" }
        "FAIL" { "Red" }
        default { "Gray" }
    }
    Write-Host ("  [{0,-4}] {1,-30} {2}" -f $Level, $Label, $Detail) -ForegroundColor $color
}

$EffectivePort = if ((Get-EnvVal "STUDIO_WEB_PORT" "5173") -match '^\d+$') { [int](Get-EnvVal "STUDIO_WEB_PORT" "5173") } else { 5173 }
$ComposeArgs = @("compose", "-f", "compose.yaml")
$MotionDir = Get-EnvVal "AVS_MOTION_SOCKET_DIRECTORY"
if ($WithMotion -or $MotionDir) {
    if (-not $MotionDir) {
        throw "-WithMotion requires AVS_MOTION_SOCKET_DIRECTORY to point at your running avs-motion broker socket directory."
    }
    $ComposeArgs += @("-f", "infra/compose.motion.yaml")
}

if ($Stop) {
    Write-Host "Stopping all AVS containers (database & media volumes are preserved)..." -ForegroundColor Yellow
    docker @($ComposeArgs + @("down"))
    return
}

if ($Status) {
    docker @($ComposeArgs + @("ps", "--all"))
    return
}

$Docker = Get-Command docker -ErrorAction SilentlyContinue
if (-not $Docker) { throw "Docker CLI not found. Install and start Docker Desktop first." }

Write-Host "`nAVS preflight check (no secrets printed):" -ForegroundColor Cyan
$noSpend = Get-EnvVal "STUDIO_NO_SPEND" "1"
Write-Check $(if ($noSpend -eq "0") { "WARN" } else { "OK" }) "STUDIO_NO_SPEND" $(if ($noSpend -eq "0") { "0 (live paid calls allowed)" } else { "$noSpend (safe no-spend mode)" })
foreach ($req in @("STUDIO_DB_PASSWORD", "STUDIO_ENCRYPTION_KEY")) {
    $present = -not [string]::IsNullOrEmpty((Get-EnvVal $req))
    Write-Check $(if ($present) { "OK" } else { "FAIL" }) $req $(if ($present) { "Set" } else { "Missing in .env" })
    if (-not $present -and -not $CheckOnly) { throw "$req is required in .env." }
}
foreach ($opt in @("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "STUDIO_CLAUDE_AGENT_ID", "STUDIO_CLAUDE_ENVIRONMENT_ID")) {
    $present = -not [string]::IsNullOrEmpty((Get-EnvVal $opt))
    Write-Check $(if ($present) { "OK" } else { "INFO" }) $opt $(if ($present) { "Set" } else { "Unset" })
}

Write-Host "Validating Compose configuration..." -ForegroundColor Cyan
& $Docker.Source @($ComposeArgs + @("config", "--quiet"))
if ($LASTEXITCODE -ne 0) { throw "docker compose config failed." }
Write-Check "OK" "Compose config" "Valid"

if ($CheckOnly) {
    Write-Host ""
    return
}

$Services = @("db", "migrate", "api", "renderer", "worker", "web")
if ($WithPublisher) {
    $Services += "publisher"
}

$UpArgs = @($ComposeArgs + @("up"))
if (-not $NoBuild) { $UpArgs += "--build" }
$UpArgs += @("-d", "--wait")
$UpArgs += $Services

Write-Host ("`nStarting services: {0}" -f ($Services -join ", ")) -ForegroundColor Cyan
& $Docker.Source $UpArgs
if ($LASTEXITCODE -ne 0) { throw "docker compose up failed." }

& $Docker.Source @($ComposeArgs + @("ps", "--all"))
Write-Host "`nChecking runtime probes inside worker..." -ForegroundColor Cyan
& $Docker.Source @($ComposeArgs + @(
    "exec", "worker", "python", "-c",
    "from studio.runtime_adapters import available_runtimes; r=available_runtimes(); print('\n'.join(f'  {k}: available={v.available} ({v.detail})' for k,v in r.items()))"
))

Write-Host ""
Write-Host "  App:    http://127.0.0.1:$EffectivePort/" -ForegroundColor Green
Write-Host "  Logs:   .\avs.ps1 -Logs" -ForegroundColor DarkGray
Write-Host "  Status: .\avs.ps1 -Status" -ForegroundColor DarkGray
Write-Host "  Stop:   .\avs.ps1 -Stop" -ForegroundColor DarkGray
Write-Host ""

if ($Logs) {
    Write-Host "Streaming live logs (Ctrl+C stops logs; containers keep running)..." -ForegroundColor Cyan
    & $Docker.Source @($ComposeArgs + @("logs", "-f", "--tail", "$Tail", "api", "worker", "renderer", "web"))
}
