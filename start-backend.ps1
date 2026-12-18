# Launch the OMNILIFE backend (FastAPI) on http://127.0.0.1:8000
# Usage:  powershell -ExecutionPolicy Bypass -File .\start-backend.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "backend")
Write-Host "OMNILIFE backend -> http://127.0.0.1:8000  (docs at /docs)" -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
