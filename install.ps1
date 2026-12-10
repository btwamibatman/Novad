# Novad: one-command install / update for Windows.
#   Right-click -> "Run with PowerShell", or:  powershell -ExecutionPolicy Bypass -File install.ps1
# Safe to run again: it keeps your .env, database and documents and only updates the program.
param(
    [switch]$NoBrowser
)
# Docker writes progress and warnings to stderr; Windows PowerShell 5.1 would treat that as a
# failure, so errors are checked through $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

function Say($text) { Write-Host "==> $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }

# 1. Docker
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "Docker Desktop is not installed. Install it from https://www.docker.com/products/docker-desktop/ and run this script again."
}
function Test-Docker { cmd /c "docker info >nul 2>&1"; return ($LASTEXITCODE -eq 0) }
if (-not (Test-Docker)) {
    $desktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (Test-Path $desktop) {
        Say "Starting Docker Desktop..."
        Start-Process $desktop
    }
    Say "Waiting for Docker (up to 3 minutes)..."
    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        Start-Sleep -Seconds 2
        if (Test-Docker) { $ready = $true; break }
    }
    if (-not $ready) { Fail "Docker did not start. Open Docker Desktop, wait until it says 'running', then run this script again." }
}

# 2. Settings (.env) with a random database password, created once
function New-Secret([int]$length = 32) {
    $bytes = New-Object byte[] $length
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ([Convert]::ToBase64String($bytes) -replace '[^A-Za-z0-9]', '').Substring(0, [Math]::Min(32, $length))
}
if (-not (Test-Path ".env")) {
    Say "Creating settings (.env) with a new random database password..."
    $password = New-Secret
    $settings = Get-Content ".env.example" -Encoding UTF8 -ErrorAction Stop
    $settings = $settings -replace '^POSTGRES_PASSWORD=.*', "POSTGRES_PASSWORD=$password"
    $settings = $settings -replace '^DATABASE_URL=postgresql\+psycopg://([^:]+):[^@]*@', "DATABASE_URL=postgresql+psycopg://`$1:$password@"
    $settings = $settings -replace '^AI_PROVIDER=.*', 'AI_PROVIDER=ollama'
    [IO.File]::WriteAllLines((Join-Path $PSScriptRoot ".env"), $settings, (New-Object Text.UTF8Encoding $false))
} else {
    Say "Keeping existing settings (.env)."
}
New-Item -ItemType Directory -Force -Path "storage", "backups" | Out-Null

# 3. Build and start (the database schema is created / updated automatically on start).
# Only docker-compose.yml: docker-compose.override.yml is the developer setup (hot reload).
$compose = @("compose", "-f", "docker-compose.yml")
$port = if ($env:NOVAD_PORT) { $env:NOVAD_PORT } else { "8000" }
$owner = cmd /c "docker ps --filter publish=$port --format {{.Names}} 2>nul" | Where-Object { $_ -notmatch '^novad-' }
if ($owner) {
    Fail "Port $port is used by '$owner'. Stop it, or choose another port: `$env:NOVAD_PORT=8010; .\install.ps1"
}
Say "Building Novad (the first time takes 10-20 minutes: OCR and language models are downloaded)..."
docker @compose build
if ($LASTEXITCODE -ne 0) { Fail "Build failed. See the messages above." }
Say "Starting Novad..."
docker @compose up -d --remove-orphans
if ($LASTEXITCODE -ne 0) { Fail "Start failed. See: docker compose logs" }

$url = "http://localhost:$port"
Say "Waiting for Novad at $url ..."
$up = $false
for ($i = 0; $i -lt 90; $i++) {
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 4 -ErrorAction Stop "$url/ready" | Out-Null
        $up = $true; break
    } catch { Start-Sleep -Seconds 2 }
}
if (-not $up) { Fail "Novad did not answer in 3 minutes. See: docker compose logs api" }

# 4. Local AI (optional): documents never leave this computer with Ollama
try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop "http://localhost:11434/api/tags" | Out-Null
    Say "Ollama found: AI features will use the local model."
} catch {
    Write-Host "Note: Ollama is not running. Novad works without it (upload, OCR, contract check, cases);" -ForegroundColor Yellow
    Write-Host "      for AI features install https://ollama.com and run: ollama pull qwen3.5:4b" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Novad is running: $url" -ForegroundColor Green
Write-Host "First visit: create the administrator account in the browser."
Write-Host "Backup:  docker compose exec api python -m app.backup create backups/novad.zip"
Write-Host "Stop:    docker compose -f docker-compose.yml stop      Update: git pull, then run this script again"
if (-not $NoBrowser) { Start-Process $url }
