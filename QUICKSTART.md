# OMNILIFE — Quickstart (Windows / PowerShell)

A ready-to-run, **fully offline** demo — no API keys required. The LLM is off by
default, so agents explain results with deterministic templates; every number,
ratio, and eligibility check is computed in Python, and RAG uses a keyword backend.

## Prerequisites (already present in this checkout)
- Backend Python venv: `backend\.venv`
- Frontend deps: `frontend\node_modules`

(If either is missing, see **Fresh machine** below.)

## 1. One-time setup — already done (seeds demo data + RAG index)
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
Re-run any time to reset the 55 demo accounts.

> **This build added document-extraction libraries.** Install them once into the
> existing venv (safe to re-run):
> ```powershell
> backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
> ```
> The new SQLite columns are auto-added on startup; or re-run `setup.ps1` to reseed.

## 2. Run — use TWO terminals
Terminal 1 — backend:
```powershell
powershell -ExecutionPolicy Bypass -File .\start-backend.ps1
```
Terminal 2 — frontend:
```powershell
powershell -ExecutionPolicy Bypass -File .\start-frontend.ps1
```

## 3. Open the app
- Frontend UI:  http://localhost:5173
- API docs:     http://127.0.0.1:8000/docs

## Demo logins (password: `demo123`)
| Email                | Role     |
|----------------------|----------|
| demo@omnilife.ai     | user     |
| reviewer@omnilife.ai | reviewer |
| admin@omnilife.ai    | admin    |

## Verify (optional)
- Backend tests: `cd backend; .\.venv\Scripts\python.exe -m pytest -q`  (run it for the current pass count)
- Frontend build: `cd frontend; npm run build`  → `✓ built`

## Document extraction (Documents / KYC)
Uploads are parsed for their **real content** — no mock. The pure-Python stack
(`pypdf`, `python-docx`, `openpyxl`) handles **PDF, DOCX, XLSX, CSV and TXT** out
of the box. **Image and scanned-PDF OCR** additionally needs the native Tesseract
engine:
```powershell
winget install UB-Mannheim.TesseractOCR   # or: choco install tesseract
```
Without Tesseract the app still runs — images/scanned PDFs are honestly marked
"needs manual review" instead of being given fabricated data. Generate sample
documents for a manual walk-through:
```powershell
cd backend
.\.venv\Scripts\python.exe scripts\generate_sample_documents.py   # → tests\sample_docs\
```

## Enable a real LLM (optional)
The LLM is an **explanation layer only** — every number, ratio, and eligibility
decision is still computed in Python. To turn it on:
```powershell
cd backend
copy .env.example .env
```
Then edit `backend\.env`:
- `LLM_PROVIDER=anthropic`
- `LLM_API_KEY=sk-ant-...`  (your Anthropic API key)
- `LLM_MODEL=claude-opus-5`  (default; or `claude-sonnet-5` / `claude-haiku-4-5`)

Restart the backend. The `anthropic` SDK is already installed. Left as
`LLM_PROVIDER=none`, the whole app still works with deterministic explanations.

## Docker alternative
`docker compose up` — see `docker-compose.yml` (uses PostgreSQL and a served frontend).

## Fresh machine (only if venv / node_modules are missing)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\frontend
npm install
cd ..
# then run setup.ps1, then the two start scripts above
```
