# One-time (or reset) setup: seed demo data + build the RAG scheme index.
# WARNING: re-running RESETS the demo user accounts (schemes are preserved/updated).
# Usage:  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "backend")
Write-Host "Seeding demo data (55 accounts, password: demo123)..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe scripts\generate_demo_data.py
Write-Host "Ingesting government-scheme knowledge base..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe scripts\ingest_knowledge_base.py
Write-Host "Setup complete. Now run start-backend.ps1 and start-frontend.ps1." -ForegroundColor Green
