Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "[1/4] Checking Python..."
try {
    py -3.11 --version
    $PythonCmd = "py -3.11"
} catch {
    Write-Host "Python 3.11 not found. Trying default Python 3..."
    py -3 --version
    $PythonCmd = "py -3"
}

Write-Host "[2/4] Creating virtual environment..."
if (!(Test-Path ".venv")) {
    Invoke-Expression "$PythonCmd -m venv .venv"
}

Write-Host "[3/4] Installing Python packages..."
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

Write-Host "[4/4] Preparing local data folder..."
New-Item -ItemType Directory -Force -Path "data" | Out-Null

Write-Host ""
Write-Host "Install complete. Next:"
Write-Host "  1. Start LM Studio Local Server on port 1234"
Write-Host "  2. Run: .\scripts\run_backend_windows.ps1"
Write-Host "  3. Open another PowerShell and run: .\scripts\run_dashboard_windows.ps1"
