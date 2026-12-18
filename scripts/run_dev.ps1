# Starts PostgreSQL 17, FastAPI backend (port 8000), and Next.js frontend (port 3000) on Windows
$ErrorActionPreference = "Stop"

& (Join-Path $PSScriptRoot "start_postgres.ps1")

Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..."
Start-Process -FilePath (Join-Path $PSScriptRoot "..\backend\.venv\Scripts\uvicorn.exe") `
    -ArgumentList "app.main:app --host 127.0.0.1 --port 8000 --reload" `
    -WorkingDirectory (Join-Path $PSScriptRoot "..\backend")

Write-Host "Starting Next.js frontend on http://127.0.0.1:3000 ..."
Start-Process -FilePath "pnpm" `
    -ArgumentList "--dir frontend run dev" `
    -WorkingDirectory (Join-Path $PSScriptRoot "..")

Write-Host "ArthaDesk running -> UI: http://127.0.0.1:3000 | API Docs: http://127.0.0.1:8000/docs"
