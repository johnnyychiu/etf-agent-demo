Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$env:API_URL = "http://localhost:8000"

Write-Host "Starting Streamlit dashboard..."
Write-Host "Dashboard: http://localhost:8501"
& ".\.venv\Scripts\python.exe" -m streamlit run dashboard.py
