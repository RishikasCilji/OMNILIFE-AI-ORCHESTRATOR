# OMNILIFE AI Orchestrator

**A Privacy-Aware Multi-Agent AI System for Financial Protection, Planning & Government-Scheme Discovery.**

> ⚠️ **SAFE EDUCATIONAL PROTOTYPE — NOT FINANCIAL ADVICE.**
> OMNILIFE is a final-year academic prototype. It runs entirely on **synthetic/demo data and mock APIs**. It does **not** connect to real bank accounts, trading platforms, insurance providers, or government databases, and performs **no** real financial transactions. Every output is **informational only** and is **not** financial, legal, investment, or insurance advice.

---

## 1. What it is

OMNILIFE takes a plain-language question about a person's money life — *"Can I afford a ₹5,00,000 loan?"*, *"Where should I park my surplus?"*, *"Which pension scheme am I eligible for?"* — and routes it to a set of specialized AI agents. Each agent explains its reasoning in plain language while all the actual **numbers, thresholds, and eligibility checks are computed deterministically** (never by the language model).

The design deliberately separates **three kinds of intelligence** so the system stays safe, auditable, and correct:

| Intelligence | Role | Never does |
|---|---|---|
| **LLM** | Understands the question, explains results in plain language | ❌ Never does math or decides eligibility |
| **Rules & Tools** (deterministic Python) | Computes EMIs, ratios, risk levels, eligibility thresholds | ❌ Never guesses |
| **RAG** (retrieval) | Grounds scheme answers in a trusted government-scheme knowledge base | ❌ Never invents schemes |

This separation is the core defensible idea of the project: **the model that talks is not the model that calculates.**

---

## 2. Key features

- **Multi-agent orchestrator** — an intent router dispatches a query to the relevant specialists and merges their findings, with a confidence score and an automatic human-review flag for low-confidence results.
- **Five specialized agents** covering the four mandated domains:
  - **Banking** — balance risk, cashflow, income-stability analysis
  - **Lending / EMI** — EMI calculation, debt-to-income, affordability
  - **Investment** — SIP projections, surplus allocation, mock market data
  - **Insurance** — recommended cover based on dependents & liabilities
  - **Government Schemes** — RAG-grounded eligibility matching over a trusted knowledge base
- **Privacy by design** — a PII layer detects and masks emails, phones, Aadhaar, PAN, IFSC, account & card numbers. Uploaded documents are processed **temporarily** (extract → mask → purge raw). Passwords, full account numbers, identity documents, API keys, and tokens are **never** logged.
- **Real document extraction (Documents / KYC)** — uploads of **PDF, DOCX, XLSX, CSV, TXT and images** are parsed for their **actual content** (pypdf / python-docx / openpyxl; Tesseract OCR for images & scanned PDFs). Documents are classified (identity, bank statement, salary slip, utility bill, payment receipt, EMI, insurance…), structured fields are extracted and validated, sensitive values masked, and the raw file purged. There is **no mock extraction** — if a document is unreadable it is honestly marked *needs manual review*, never given fabricated data.
- **Document-driven reconciliation** — a verified, *paid* financial document can post **one** duplicate-checked transaction to Banking / Lending / Insurance. Layered duplicate detection and a backend idempotency ledger prevent double-counting; an unpaid *bill* or premium *notice* never creates a debit.
- **Role-based access control** — `user`, `reviewer`, and `admin` roles gate sensitive endpoints (e.g. the review queue).
- **Explainable & auditable** — every recommendation carries its confidence, the rules that fired, and the sources it cited; an audit log records what happened without storing sensitive values.
- **Runs with zero API keys** — see the graceful-fallback design below.

### Graceful-fallback design (the "it always runs" principle)

Every heavy dependency has a lightweight fallback, so the whole system runs from a lean `requirements-core.txt` with **no API keys**:

| Capability | Full mode (optional) | Default demo fallback |
|---|---|---|
| Database | PostgreSQL | **SQLite** (zero setup) |
| LLM explanations | Anthropic (`claude-opus-5`) | **Deterministic rule-based** (`LLM_PROVIDER=none`) |
| RAG retrieval | ChromaDB + embeddings | **Keyword retriever** (`VECTOR_BACKEND=keyword`) |
| PII detection | Presidio | **Regex-based** detector |
| Document extraction | Tesseract OCR for images/scanned PDFs | **Real text extraction** for PDF/DOCX/XLSX/CSV/TXT (pure-Python); images need Tesseract, else honest "manual review" |
| Orchestration | LangGraph | **Sequential** orchestrator |

---

## 3. Tech stack

**Backend** — Python 3.11, FastAPI, SQLAlchemy 2, Pydantic v2, JWT auth (python-jose) + bcrypt, pytest.
**Frontend** — React 18 + Vite, Tailwind CSS, React Router, Recharts, Axios.
**Infra** — Docker + docker-compose (frontend on nginx, backend on uvicorn, optional PostgreSQL).

---

## 4. Project structure

```
omnilife-ai-orchestrator/
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI app, startup seeding, /health, /api/disclaimer
│   │   ├── config.py              # Pydantic settings (env-driven)
│   │   ├── database.py            # engine, SessionLocal, init_db
│   │   ├── api/                   # 14 routers: auth, profile, consent, banking,
│   │   │                          #   loans, investment, insurance, schemes,
│   │   │                          #   documents, recommendations, audit,
│   │   │                          #   notifications, orchestrator, dashboard
│   │   ├── agents/                # banking, lending, investment, insurance, scheme
│   │   ├── orchestrator/          # intent detection + graph/sequential runner
│   │   ├── rag/                   # embeddings, retriever, ingestion
│   │   ├── rules/                 # deterministic rules engine + config
│   │   ├── tools/                 # finance_tools, banking_tools (the "calculators")
│   │   ├── security/              # auth, pii, masking, encryption
│   │   ├── services/              # llm, market_data, ocr, kyc, audit, recommendation
│   │   ├── schemas/               # Pydantic request/response models
│   │   ├── models/                # SQLAlchemy ORM models
│   │   └── utils/                 # confidence scoring, safe logging
│   ├── scripts/
│   │   ├── seed_database.py       # one-shot seeder (tables + KB + demo data)
│   │   ├── ingest_knowledge_base.py
│   │   └── generate_demo_data.py
│   ├── tests/                     # deterministic pytest suite (finance, security,
│   │                              #   extraction, reconciliation, schemes, API)
│   ├── requirements-core.txt      # lean, no-key demo mode
│   ├── requirements.txt           # + optional full-mode dependencies
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── pages/                 # Login, Dashboard, Banking, Lending, Investment,
│   │   │                          #   Insurance, Schemes, Documents, Recommendations,
│   │   │                          #   ReviewQueue, Audit, Consent, Settings, ...
│   │   ├── components/            # Layout, DisclaimerBanner, AgentResultView, ui, ...
│   │   ├── context/               # AuthContext, ToastContext
│   │   └── App.jsx
│   ├── vite.config.js             # dev proxy → backend (IPv4 127.0.0.1)
│   ├── nginx.conf                 # prod SPA + /api reverse proxy
│   └── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## 5. Quick start

### Option A — Docker (recommended, one command)

Requires Docker Desktop.

```bash
docker compose up --build
```

Then open:

- **App:** http://localhost:8080
- **API docs (Swagger):** http://localhost:8000/docs

The backend seeds the database automatically on first boot (tables + government-scheme knowledge base + synthetic demo users). This compose stack uses PostgreSQL; data persists in a named volume.

To stop and wipe everything (including the DB volume):

```bash
docker compose down -v
```

### Option B — Local development (no Docker)

**Backend** (from `backend/`):

```bash
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements-core.txt
python scripts/seed_database.py          # seed SQLite (omnilife.db)
uvicorn app.main:app --reload            # → http://127.0.0.1:8000
```

**Frontend** (from `frontend/`, in a second terminal):

```bash
npm install
npm run dev                              # → http://localhost:5173
```

The Vite dev server proxies `/api` and `/health` to the backend at `http://127.0.0.1:8000`.

> **Note (Windows / Node 18+):** the dev proxy target is pinned to `127.0.0.1` (IPv4) rather than `localhost`, because modern Node resolves `localhost` to IPv6 `::1` first while uvicorn listens on IPv4 — a mismatch that otherwise causes proxy timeouts.

To enable full mode (real LLM, ChromaDB, OCR, etc.), install `requirements.txt` instead and set the relevant keys in `.env` (see below).

---

## 6. Demo credentials

All demo accounts share the password **`demo123`**:

| Email | Role | Can access |
|---|---|---|
| `demo@omnilife.ai` | user | Their own dashboard, agents, recommendations |
| `reviewer@omnilife.ai` | reviewer | The above **+** the human-review queue |
| `admin@omnilife.ai` | admin | The above **+** administrative endpoints |

You can also register a fresh account from the login screen.

---

## 7. Running the tests

From `backend/` (with the virtualenv active):

```bash
pytest
```

The deterministic test suite (keyword RAG, `LLM_PROVIDER=none`, sequential orchestrator, isolated temporary SQLite) covers finance calculations, PII masking & redaction, confidence scoring, the rules engine, scheme eligibility, intent detection, mock market data, the RAG retriever & orchestrator, and the full API surface including auth and RBAC — plus **real document extraction** (PDF/DOCX/XLSX/CSV/TXT), content-based field extraction, **duplicate-safe document→finance reconciliation**, government-scheme eligibility over the whole knowledge base, and **multiple-occupation / toggle-aware** matching. Run `pytest` for the current pass count.

---

## 8. Environment configuration

Copy `.env.example` to `.env` and adjust as needed. The defaults run the full system in **demo mode with no keys**. Key variables:

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./omnilife.db` | SQLite locally; PostgreSQL URL in Docker |
| `JWT_SECRET` | *(dev placeholder)* | **Change in production** |
| `LLM_PROVIDER` | `none` | `none` \| `anthropic` |
| `LLM_API_KEY` | *(empty)* | Required only if `LLM_PROVIDER` = `anthropic` |
| `LLM_MODEL` | `claude-opus-5` | `claude-opus-5` \| `claude-sonnet-5` \| `claude-haiku-4-5` |
| `VECTOR_BACKEND` | `auto` | `auto` \| `chroma` \| `keyword` |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Allowed browser origins |
| `MAX_UPLOAD_MB` | `10` | Upload size cap |
| `ALLOWED_UPLOAD_EXTENSIONS` | `pdf,docx,xlsx,…` | Accepted document formats (validated by extension **and** magic bytes) |

---

## 9. API overview

- Base prefix: **`/api`**  ·  Interactive docs: **`/docs`**  ·  Health: **`/health`**
- The disclaimer is served programmatically at **`/api/disclaimer`** and shown in the UI on every page.

Representative endpoints:

```
POST /api/auth/register        POST /api/auth/login        GET  /api/auth/me
GET  /api/dashboard            POST /api/orchestrate       POST /api/loans/emi-calculator
GET  /api/recommendations/pending-review  (reviewer)
POST /api/documents/upload     POST /api/documents/{id}/process
GET  /api/documents/supported-formats
GET  /api/documents/{id}/reconcile/preview   POST /api/documents/{id}/reconcile/apply
GET  /api/schemes              GET  /api/schemes/filters
GET  /api/schemes/eligibility  GET  /api/schemes/recommendations
POST /api/schemes/search       GET  /api/schemes/coverage
POST /api/consent              GET  /api/audit
PUT  /api/profile              DELETE /api/profile        (right to erasure)
```

`/api/schemes/eligibility` and `/api/schemes/recommendations` return a **response
object** — `{results, evaluated, knowledge_base_size, counts, missing_profile_fields,
profile_fields_used}` — not a bare list; `/api/schemes` (browse) still returns a list.

---

## 10. Safety & privacy notes (by design)

- **No real integrations.** All bank/market/scheme/insurance data is synthetic or mocked. No real money moves.
- **The LLM never calculates or decides.** All figures and eligibility come from deterministic Python (`app/tools`, `app/rules`, `app/agents`).
- **PII is masked and never logged.** Passwords, full account/card numbers, identity documents, API keys, and tokens are never written to logs. Uploaded documents are processed transiently (extract → mask → purge raw).
- **Every recommendation is explainable** — it exposes its confidence, the rules that fired, and the sources it cited, and low-confidence results are flagged for human review.
- **Not professional advice.** Outputs are informational and educational only.

---

## 11. License

See [`LICENSE`](./LICENSE). Educational/prototype use.
