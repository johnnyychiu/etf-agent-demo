@echo off
set ROOT=%~dp0
start "ETF FastAPI Backend" powershell -NoExit -ExecutionPolicy Bypass -File "%ROOT%scripts\run_backend_windows.ps1"
timeout /t 5 >nul
start "ETF Streamlit Dashboard" powershell -NoExit -ExecutionPolicy Bypass -File "%ROOT%scripts\run_dashboard_windows.ps1"
timeout /t 3 >nul
start "" "http://localhost:8501"
start "" "http://localhost:8000/docs"
