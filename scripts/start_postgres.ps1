# Bootstraps and starts a dedicated local PostgreSQL 17 cluster in .pgdata
# Port resolution order: explicit -Port parameter > POSTGRES_HOST_PORT / DATABASE_URL in .env > default 5432
param(
    [int]$Port = 0,
    [string]$DbName = "stockpredic"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$EnvFile = Join-Path $RepoRoot ".env"
$LocalPgBin = Join-Path $RepoRoot ".pg17\pgsql\bin"
$SystemPgBin = "C:\Program Files\PostgreSQL\17\bin"
if (Test-Path (Join-Path $LocalPgBin "pg_ctl.exe")) {
    $PgBin = $LocalPgBin
} else {
    $PgBin = $SystemPgBin
}
$DataDir = Join-Path $RepoRoot ".pgdata"
$LogDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogDir "postgres.log"

# Resolve port consistently with .env (default 5432 to match .env.example and Docker Compose)
if ($Port -le 0) {
    $Port = 5432
    if (Test-Path $EnvFile) {
        $envLines = Get-Content $EnvFile
        $hostPortLine = $envLines | Where-Object { $_ -match '^\s*POSTGRES_HOST_PORT\s*=\s*(\d+)\s*$' } | Select-Object -First 1
        if ($hostPortLine -match '^\s*POSTGRES_HOST_PORT\s*=\s*(\d+)\s*$') {
            $Port = [int]$Matches[1]
        } else {
            $dbUrlLine = $envLines | Where-Object { $_ -match '^\s*DATABASE_URL\s*=.*:(\d+)/' } | Select-Object -First 1
            if ($dbUrlLine -match ':(\d+)/') {
                $Port = [int]$Matches[1]
            }
        }
    }
}

if (-not (Test-Path $PgBin)) {
    Write-Error "PostgreSQL 17 binaries not found at $PgBin. Install PostgreSQL 17 or use Docker Compose."
}

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

# Remove legacy log file inside .pgdata if present (prevents Windows crash-recovery sharing violations)
$LegacyLog = Join-Path $DataDir "postgres.log"
if (Test-Path $LegacyLog) {
    Remove-Item $LegacyLog -Force -ErrorAction SilentlyContinue
}

$ready = & "$PgBin\pg_isready.exe" -h 127.0.0.1 -p $Port 2>&1
if ($LASTEXITCODE -eq 0) {
    Write-Host "PostgreSQL already listening on 127.0.0.1:$Port"
} else {
    if (-not (Test-Path (Join-Path $DataDir "PG_VERSION"))) {
        Write-Host "Initializing local PostgreSQL 17 cluster at $DataDir..."
        New-Item -ItemType Directory -Path $DataDir -Force | Out-Null
        & "$PgBin\initdb.exe" -D $DataDir -U postgres --encoding=UTF8 --auth=trust --no-locale
    }
    Write-Host "Starting PostgreSQL 17 on 127.0.0.1:$Port (log: $LogFile)..."
    & "$PgBin\pg_ctl.exe" -D $DataDir -l $LogFile -o "-p $Port -h 127.0.0.1" start
    Start-Sleep -Seconds 2
}

$exists = & "$PgBin\psql.exe" -h 127.0.0.1 -p $Port -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DbName'"
if ($exists -ne "1") {
    Write-Host "Creating database '$DbName'..."
    & "$PgBin\createdb.exe" -h 127.0.0.1 -p $Port -U postgres $DbName
}
Write-Host "PostgreSQL 17 ready: postgresql+psycopg://postgres@127.0.0.1:$Port/$DbName"
