# Launch the OMNILIFE frontend (Vite dev server) on http://localhost:5173
# The dev server proxies /api and /health to the backend on 127.0.0.1:8000.
# Usage:  powershell -ExecutionPolicy Bypass -File .\start-frontend.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "frontend")
if (-not (Test-Path "node_modules")) { npm install }
Write-Host "OMNILIFE frontend -> http://localhost:5173" -ForegroundColor Cyan
npm run dev
