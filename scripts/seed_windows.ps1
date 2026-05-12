Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Write-Host "Seeding demo data..."
$result = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/seed"
$result | ConvertTo-Json -Depth 10
Write-Host "Done. Open http://localhost:8501"
