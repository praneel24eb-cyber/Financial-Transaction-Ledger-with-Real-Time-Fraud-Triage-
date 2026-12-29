#Requires -Version 5.1
<#
.SYNOPSIS
    LedgerGuard - Single-command project launcher.

.DESCRIPTION
    Starts the full Docker stack (PostgreSQL + Redis + MongoDB + FastAPI backend)
    OR a lightweight local SQLite demo — whichever is appropriate for your machine.

.PARAMETER Mode
    auto   = Docker if available, else SQLite (default)
    docker = Force full Docker stack
    sqlite = Force local SQLite demo (no Docker needed)

.PARAMETER NoBrowser
    Skip opening the browser automatically.

.PARAMETER Stop
    Tear down the running Docker stack and exit.

.EXAMPLE
    .\start.ps1                        # auto-detect
    .\start.ps1 -Mode sqlite           # local demo, no Docker
    .\start.ps1 -Mode docker           # full stack
    .\start.ps1 -Stop                  # shut everything down
#>

param(
    [ValidateSet("auto","docker","sqlite")]
    [string]$Mode = "auto",
    [switch]$NoBrowser,
    [switch]$Stop
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
function Write-Banner  { param($t) Write-Host "`n=== $t ===" -ForegroundColor Cyan }
function Write-Step    { param($t) Write-Host "  >> $t" -ForegroundColor White }
function Write-Ok      { param($t) Write-Host "  OK $t" -ForegroundColor Green }
function Write-Warn    { param($t) Write-Host "  !! $t" -ForegroundColor Yellow }
function Write-Fail    { param($t) Write-Host "  XX $t" -ForegroundColor Red }
function Write-Info    { param($t) Write-Host "     $t" -ForegroundColor DarkGray }

function Wait-ForUrl {
    param([string]$Url, [int]$TimeoutSec = 90, [int]$Interval = 3)
    $elapsed = 0
    Write-Step "Waiting for $Url ..."
    while ($elapsed -lt $TimeoutSec) {
        Start-Sleep -Seconds $Interval
        $elapsed += $Interval
        try {
            $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            if ($r.StatusCode -eq 200) {
                Write-Ok "Service is up."
                return $true
            }
        } catch { }
        Write-Host "." -NoNewline -ForegroundColor DarkGray
    }
    Write-Host ""
    return $false
}

function Test-DockerRunning {
    try {
        $null = & docker info 2>&1
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

# ---------------------------------------------------------------------------
# Banner
# ---------------------------------------------------------------------------
Clear-Host
Write-Host ""
Write-Host "  ##############################################" -ForegroundColor Cyan
Write-Host "  #        L E D G E R G U A R D              #" -ForegroundColor Cyan
Write-Host "  #  Financial Ledger + Real-Time Fraud Triage #" -ForegroundColor Cyan
Write-Host "  #  DBMS 2026                                 #" -ForegroundColor Cyan
Write-Host "  ##############################################" -ForegroundColor Cyan
Write-Host ""

# ---------------------------------------------------------------------------
# Root
# ---------------------------------------------------------------------------
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $Root
Write-Info "Project root: $Root"

# ---------------------------------------------------------------------------
# STOP mode
# ---------------------------------------------------------------------------
if ($Stop) {
    Write-Banner "Stopping Docker stack"
    & docker compose --env-file .env -f docker/docker-compose.yml down
    Write-Ok "Stack stopped."
    Pop-Location
    exit 0
}

# ---------------------------------------------------------------------------
# Mode detection
# ---------------------------------------------------------------------------
Write-Banner "Detecting launch mode"

if ($Mode -eq "auto") {
    if (Test-DockerRunning) {
        $Mode = "docker"
        Write-Ok "Docker is available -> Full stack mode (PostgreSQL + Redis + MongoDB)"
    } else {
        $Mode = "sqlite"
        Write-Warn "Docker not running -> SQLite demo mode (no external services needed)"
    }
} elseif ($Mode -eq "docker") {
    if (-not (Test-DockerRunning)) {
        Write-Fail "Docker is not running. Start Docker Desktop first, or use: .\start.ps1 -Mode sqlite"
        Pop-Location
        exit 1
    }
    Write-Ok "Docker mode selected."
} else {
    Write-Ok "SQLite mode selected."
}

# ---------------------------------------------------------------------------
# .env file
# ---------------------------------------------------------------------------
Write-Banner "Environment file"

if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Copy-Item ".env.example" ".env"
        Write-Warn ".env created from .env.example. Set real passwords before production use."
    } else {
        Write-Warn "No .env or .env.example found. Defaults will be used."
    }
} else {
    Write-Ok ".env found."
}

# ---------------------------------------------------------------------------
# Python venv
# ---------------------------------------------------------------------------
Write-Banner "Python virtual environment"

$PythonExe = $null

if (Test-Path ".venv\Scripts\python.exe") {
    $PythonExe = "$Root\.venv\Scripts\python.exe"
    Write-Ok "Using existing venv: $PythonExe"
} else {
    $candidates = @("py -3.11", "py -3.12", "py -3", "python3", "python")
    foreach ($c in $candidates) {
        try {
            $ver = Invoke-Expression "$c --version 2>&1"
            if ($ver -match "Python 3\.(1[1-9]|[2-9]\d)") {
                Write-Step "Creating venv with $c ..."
                Invoke-Expression "$c -m venv .venv"
                $PythonExe = "$Root\.venv\Scripts\python.exe"
                Write-Ok "venv created."
                break
            }
        } catch { }
    }

    if (-not $PythonExe) {
        Write-Fail "Python 3.11+ not found. Download from https://python.org and re-run."
        Pop-Location
        exit 1
    }

    Write-Step "Installing Python dependencies (this may take a minute)..."
    & $PythonExe -m pip install --quiet --upgrade pip
    & $PythonExe -m pip install --quiet -r requirements.txt
    Write-Ok "Dependencies installed."
}

# Quick check that uvicorn is importable (catches broken venv)
$uvCheck = & $PythonExe -c "import uvicorn; print('ok')" 2>&1
if ($uvCheck -notmatch "ok") {
    Write-Step "Dependencies not found in venv - installing..."
    & $PythonExe -m pip install --quiet -r requirements.txt
    Write-Ok "Dependencies installed."
}

# ---------------------------------------------------------------------------
# DOCKER PATH
# ---------------------------------------------------------------------------
if ($Mode -eq "docker") {
    Write-Banner "Docker stack"

    # Validate passwords in .env
    $envText = Get-Content ".env" -Raw -ErrorAction SilentlyContinue
    $hasPgPwd  = $envText -match "POSTGRES_ADMIN_PASSWORD=\S+"
    $hasAppPwd = $envText -match "LEDGER_APP_PASSWORD=\S+"

    if (-not ($hasPgPwd -and $hasAppPwd)) {
        Write-Fail "POSTGRES_ADMIN_PASSWORD and LEDGER_APP_PASSWORD must both be set in .env"
        Write-Info "Edit .env, fill in both values, then re-run: .\start.ps1"
        Pop-Location
        exit 1
    }
    Write-Ok "Passwords found in .env"

    Write-Step "Building images and starting containers..."
    & docker compose --env-file .env -f docker/docker-compose.yml up --build -d
    if ($LASTEXITCODE -ne 0) {
        Write-Fail "docker compose up failed. Check Docker Desktop is in Linux-container mode."
        Pop-Location
        exit 1
    }
    Write-Ok "Containers started."

    $ready = Wait-ForUrl -Url "http://127.0.0.1:8000/health/ready" -TimeoutSec 120
    if (-not $ready) {
        Write-Fail "Backend did not become healthy within 120 s."
        Write-Info "Check logs: docker compose --env-file .env -f docker/docker-compose.yml logs backend"
        Pop-Location
        exit 1
    }

    # Seed only if database is empty
    Write-Step "Checking for existing demo data..."
    $count = & docker compose --env-file .env -f docker/docker-compose.yml `
        exec -T backend python -c `
        "from backend.app.services.query_service import select; rows=select('SELECT COUNT(*) AS n FROM CUSTOMER'); print(rows[0]['n'])" 2>&1
    $count = "$count".Trim()

    if ($count -eq "0") {
        Write-Step "Database is empty - seeding demo fixtures..."
        & docker compose --env-file .env -f docker/docker-compose.yml `
            exec -T backend python -m backend.app.database.manage seed
        Write-Ok "Demo data seeded."
    } else {
        Write-Ok "Database already has data (customers: $count) - skipping seed."
    }

    $AppUrl = "http://127.0.0.1:8000"

    # Summary
    Write-Banner "LedgerGuard is LIVE (Docker mode)"
    Write-Host ""
    Write-Host "  App        : $AppUrl" -ForegroundColor Cyan
    Write-Host "  API Docs   : $AppUrl/docs" -ForegroundColor Cyan
    Write-Host "  Health     : $AppUrl/health/ready" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Roles      : X-User-Role: customer | analyst | admin" -ForegroundColor DarkGray
    Write-Host ""
    Write-Host "  Commands   :" -ForegroundColor DarkGray
    Write-Host "    Stop stack       ->  .\start.ps1 -Stop" -ForegroundColor DarkGray
    Write-Host "    Run SQLite demo  ->  .\start.ps1 -Mode sqlite" -ForegroundColor DarkGray
    Write-Host "    View logs        ->  docker compose --env-file .env -f docker/docker-compose.yml logs -f" -ForegroundColor DarkGray
    Write-Host ""

    if (-not $NoBrowser) {
        Write-Step "Opening browser..."
        Start-Process $AppUrl
    }

    Pop-Location
    exit 0
}

# ---------------------------------------------------------------------------
# SQLITE / LOCAL PATH
# ---------------------------------------------------------------------------
Write-Banner "Local SQLite demo"

$ts     = Get-Date -Format "yyyyMMdd_HHmmss"
$DbPath = ".test-artifacts\demo_$ts.db"
New-Item -ItemType Directory -Force -Path ".test-artifacts" | Out-Null
Write-Ok "Fresh database: $DbPath"

# Set env vars for child processes
$env:DATABASE_MODE  = "sqlite"
$env:AUXILIARY_MODE = "memory"
$env:SQLITE_PATH    = $DbPath
$env:START_WORKER   = "false"

Write-Step "Initialising SQLite schema..."
& $PythonExe -m backend.app.database.manage init
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Schema init failed."
    Pop-Location
    exit 1
}
Write-Ok "Schema ready."

Write-Step "Seeding demo fixtures..."
& $PythonExe -m backend.app.database.manage seed
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Seed failed."
    Pop-Location
    exit 1
}
Write-Ok "Demo data seeded."

# Kill any stale process on port 8000
$stale = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($stale) {
    Write-Warn "Port 8000 already in use. Attempting to free it..."
    $stale | ForEach-Object {
        Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 2
}

Write-Step "Starting FastAPI server on http://127.0.0.1:8000 ..."

# Launch server as a background job so we can wait for it then stream output
$serverJob = Start-Job -Name "LedgerGuardServer" -ScriptBlock {
    param($pyExe, $root, $dbPath)
    Set-Location $root
    $env:DATABASE_MODE  = "sqlite"
    $env:AUXILIARY_MODE = "memory"
    $env:SQLITE_PATH    = $dbPath
    $env:START_WORKER   = "false"
    & $pyExe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 2>&1
} -ArgumentList $PythonExe, $Root, $DbPath

$ready = Wait-ForUrl -Url "http://127.0.0.1:8000/health/ready" -TimeoutSec 30
if (-not $ready) {
    Write-Fail "Server did not start. Output:"
    Receive-Job $serverJob | ForEach-Object { Write-Host $_ -ForegroundColor DarkGray }
    Stop-Job  $serverJob -ErrorAction SilentlyContinue
    Remove-Job $serverJob -ErrorAction SilentlyContinue
    Pop-Location
    exit 1
}

Write-Banner "LedgerGuard is LIVE (SQLite mode)"
Write-Host ""
Write-Host "  App        : http://127.0.0.1:8000" -ForegroundColor Cyan
Write-Host "  API Docs   : http://127.0.0.1:8000/docs" -ForegroundColor Cyan
Write-Host "  Health     : http://127.0.0.1:8000/health/ready" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Note: SQLite mode omits row-level locks, audit chain, and partitioning." -ForegroundColor DarkGray
Write-Host "  Use .\start.ps1 (with Docker running) for the full PostgreSQL experience." -ForegroundColor DarkGray
Write-Host ""
Write-Host "  Press Ctrl+C to stop the server." -ForegroundColor DarkGray
Write-Host ""

if (-not $NoBrowser) {
    Write-Step "Opening browser..."
    Start-Process "http://127.0.0.1:8000"
}

Write-Banner "Server log"

try {
    while ($true) {
        $lines = Receive-Job $serverJob
        if ($lines) {
            $lines | ForEach-Object { Write-Host $_ }
        }
        if ($serverJob.State -ne "Running") {
            break
        }
        Start-Sleep -Milliseconds 400
    }
} finally {
    Stop-Job  $serverJob -ErrorAction SilentlyContinue
    Remove-Job $serverJob -ErrorAction SilentlyContinue
    Write-Ok "Server stopped."
    Pop-Location
}
