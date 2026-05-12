Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$env:DATABASE_URL = "sqlite:///./data/demo.db"
$env:LM_STUDIO_BASE_URL = "http://localhost:1234/v1"
$env:LM_STUDIO_API_KEY = "lm-studio"

Write-Host "Starting FastAPI backend..."
Write-Host "Swagger: http://localhost:8000/docs"
Write-Host "Health:  http://localhost:8000/health"
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
