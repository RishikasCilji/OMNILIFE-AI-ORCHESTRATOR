# OMNILIFE — Continuation Notes

## Status at a glance (2026-10-17)

All seven TASKS.txt tasks are **implemented**. The remaining task-7 work is
verification only; no known code changes are outstanding.

| Area | State | Notes |
|---|---|---|
| Documents / KYC uploads | **Implemented** | PDF, DOCX, XLSX, CSV, TXT, images; validated by extension + magic bytes, size-capped |
| Content-based extraction | **Implemented** | pypdf / python-docx / openpyxl / decode; failures honestly flagged, never fabricated |
| OCR of images & scanned PDFs | **External dependency** | Needs the native Tesseract binary; without it documents return `needs_manual_review` |
| Masked metadata UI | **Implemented** | Heading is "Masked metadata" — no mock confidence shown |
| Document→finance reconciliation | **Implemented** | Layered duplicate detection + `DocumentImport` idempotency ledger; bills/notices never debit |
| Banking / Lending / Insurance updates | **Implemented against synthetic data** | No real bank, loan servicer or insurer is contacted |
| Scheme knowledge base | **Implemented, curated subset** | 34–35 central schemes from official sources; not a complete registry, no official verification API |
| Eligibility + recommendations | **Implemented (deterministic)** | Rules in Python; LLM only explains, never decides |
| Multiple occupations + toggles | **Implemented** | Persisted list; only ON toggles contribute positive matches |
| LLM explanations | **Optional / simulated by default** | `LLM_PROVIDER=none` → rule-based text, no external calls |

Tests: `test_schemes_api.py` and `test_profile_occupations.py` already read the
object-shaped `/schemes/eligibility` body (`results`, `evaluated`,
`knowledge_base_size`, `counts`, `missing_profile_fields`); `/schemes` (browse)
remains a plain list. Run the suite for the current count — don't quote a figure
from this file.

## 2026-10-15 — Documents/KYC real extraction, reconciliation, schemes & occupations (TASKS.txt)

Implemented the 7 TASKS.txt tasks. **What is now REAL vs SIMULATED:**

- **REAL — document extraction** (replaces the old mock that returned a hardcoded
  "RAHUL SHARMA" PAN for every upload). `app/services/extraction.py` detects the
  container by magic bytes and extracts genuine text: PDF→`pypdf` (scanned→`pymupdf`+Tesseract),
  DOCX→`python-docx`, XLSX→`openpyxl`, CSV/TXT→decode, images→Tesseract OCR.
  `field_extraction.py` classifies the doc and extracts per-type fields; failures are
  honestly marked `needs_manual_review`/`failed` — never fabricated. The UI header now
  reads **"Masked metadata"** with no mock confidence.
- **REAL — reconciliation** (`app/services/reconciliation_service.py`): a *paid* receipt
  posts ONE duplicate-checked debit to Banking (+Lending/Insurance records), updates the
  balance and expense estimate, atomically. Idempotency via `DocumentImport` UNIQUE
  (document_id, target_module). A *due* bill / premium *notice* / EMI *schedule* never debits.
- **REAL — schemes**: `/schemes/eligibility` now evaluates the WHOLE KB deterministically
  (fixes the bogus "No schemes to evaluate"); KB expanded to 35 schemes citing official
  sources; Browse filters added.
- **REAL — multiple occupations + toggle-aware matching**: `UserProfile.occupations` (JSON list),
  `app/services/occupation_map.py`; only ON toggles / entered occupations contribute matches.
- **SIMULATED (unchanged boundaries)**: banking data is synthetic (no real bank);
  image OCR needs the native Tesseract binary (absent → honest manual review); scheme KB is a
  curated educational subset; LLM stays an optional explanation layer.

**New deps** (added to requirements): `pypdf`, `python-docx`, `openpyxl` (core); `pymupdf`,
`Pillow`, `pytesseract` (full). Install: `backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt`.
Native OCR: `winget install UB-Mannheim.TesseractOCR`.

**Schema**: new columns on `document_metadata` (detected_type, extraction_status, raw_fields,
transaction_candidates, field_validation, source_meta…), `transactions` (reference_id, merchant,
source_document_id), `user_profiles.occupations`; new tables `document_imports`, `insurance_payments`.
`init_db()` auto-adds missing columns for existing SQLite DBs; new tables via `create_all`.

**New endpoints**: `GET /documents/supported-formats`, `GET /documents/{id}/reconcile/preview`,
`POST /documents/{id}/reconcile/apply`, `GET /schemes/filters` (+ `q`/`beneficiary` on `GET /schemes`).

**Tests added**: `test_extraction.py`, `test_reconciliation_fields.py`, `test_reconciliation.py`,
`test_schemes_api.py`, `test_profile_occupations.py`; `test_privacy.py` doc test rewritten to use a
real sample document. Sample files: `scripts/generate_sample_documents.py` → `tests/sample_docs/`.
Run: `cd backend; & .\.venv\Scripts\python.exe -m pytest -q`.

---



Goal: **Full 100% spec conformance** (spec: `C:\Users\rishi\Downloads\omnilife.txt`). Work in ordered batches A→G, keep pytest green + frontend building throughout.

## Environment
- venv python: `backend\.venv\Scripts\python.exe`
- Tests: `Set-Location <backend>; & .\.venv\Scripts\python.exe -m pytest` (last full run: **120 passed**, after Batch G — all batches A–G complete)
- Frontend build: `Set-Location <frontend>; npm run build` (trailing PowerShell `NativeCommandError` is cosmetic; look for "✓ built")
- Core rule: LLM never calculates/decides eligibility. Deterministic Python does math; RAG retrieves; graceful fallback with zero API keys.
- `cryptography` 44.0.0 IS installed → encryption-at-rest is real (not the `plain:` no-op).

## STATUS — 2026-09-13: ALL BATCHES A–G COMPLETE ✅
Backend **120 tests pass**; frontend **builds clean**.
- **D** (privacy): erasure endpoint + `privacy_service` + `test_privacy.py` (consent/erasure/encryption/audit-redaction) + demo consent seeding — all done & green.
- **E** (data): `generate_demo_data.py` → 55 users (3 fixed + 52 random) across 10 personas incl. low-income & variable-income.
- **F** (dashboard): `Dashboard.jsx` now shows explicit Monthly expenses / EMI / surplus tiles (surplus = income − expenses − EMI, display-only).
- **G** (docs): README fixed — 14 routers, `/api/recommendations/pending-review`, `/api/documents/upload`.
- **Erasure UI** added: Settings "Delete account" card → `ProfileAPI.eraseAccount()` (`DELETE /api/profile`), then logout.

The "REMAINING" / "NEXT IMMEDIATE STEP" sections below are historical and superseded.

## DONE

### Batch A (SIP scenarios + goals) — tested, built ✅
### Batch B (4-bucket eligibility status + last_verified) — tested, built ✅
### Batch C (spending breakdown, prepayment what-if, per-loan analysis) — tested (114), built ✅
- `finance_tools.py`: `expense_breakdown`, `amortize_with_extra`, `alternative_repayments` (+ `import math`).
- `banking_agent.py`: spending wiring (categorize_expenses/expense_breakdown + top-spending finding + evidence).
- `api/loans.py`: `GET /loans/{loan_id}/analysis` (amortization + repayment_options + schedule + disclaimer; 404 on foreign/missing).
- `agents/lending_agent.py`: renamed helper → `_pct`.
- Tests: +8 finance_tools, +2 loan-analysis API.
- Frontend: `endpoints.js` `LoansAPI.analysis(id)`; `Lending.jsx` expandable `LoanRow`→`RepaymentOptions` (uses `analysis`).

### Batch D (Privacy/Security) — tested (120), built ✅
- **Task 8 encryption-at-rest** ✅ code:
  - `services/kyc_service.py`: imports `encrypt,decrypt`; added `_encrypt_fields`, `decrypt_fields`; `process_document` now stores `_encrypt_fields(masked_fields)`; docstring updated (step 4 = encrypt).
  - `api/documents.py`: added `_metadata_out(meta)` helper (decrypts for display); `process_document` + `get_metadata` return `_metadata_out(meta)` instead of raw `model_validate`.
- **Task 11 redact audit** ✅ code: `services/audit_service.py` `log_agent_run` now `redact(input_summary or "")[:500]` and `redact(decision or "")[:500]` (redact already imported).
- **Task 9 consent enforcement** ✅ code:
  - `api/deps.py`: added `MASTER_CONSENT="data_processing"`, `has_consent(db,uid,purpose)`, `require_consent(purpose)` dep factory (403 if not granted; umbrella grants all). Also now imports `User`.
  - Gated: `orchestrate`(data_processing), `banking/analyze`,`loans/analyze`,`investment/analyze`,`insurance/analyze`(financial_analysis), `schemes/match`,`schemes/eligibility`(scheme_matching). Removed now-unused `get_current_user` import ONLY from `orchestrator.py` (others still use it — verify).
  - `tests/conftest.py`: `auth_header` now grants data_processing/financial_analysis/scheme_matching after register.
- **Task 10 right-to-erasure** ⏳ partial:
  - CREATED `services/privacy_service.py` with `erase_user(db,user_id)->dict` (FK-safe ordered deletes, returns per-table counts, commits, logs). **DONE.**
  - **NOT DONE:** endpoint not added yet. Need `DELETE /api/profile` in `api/profile.py` calling `privacy_service.erase_user`. Log erasure to app logger only (don't write DB audit row for a user being erased). Return `{status:"erased", deleted: counts}` (or 204).

> **Superseded (2026-10-17):** everything in "REMAINING" below was completed after
> this note was written — erasure endpoint, demo consent seeding, the Batch-D test
> groups, demo-data personas, dashboard tiles and README fixes all shipped, and the
> full suite is green. Kept only as history; do not treat as outstanding work.

## REMAINING (historical — all completed)

### Batch D finish
1. Add erasure endpoint to `api/profile.py` (import `privacy_service`; `DELETE ""`; call `erase_user(db, user.id)`; return counts). get_current_user already imported.
2. Update demo seed `scripts/generate_demo_data.py`: grant Consent rows (data_processing, financial_analysis, scheme_matching, document_processing) for demo users — else their analyze endpoints 403.
3. Tests to add:
   - `test_api.py`: consent gate — register bare user (no consent), assert `/api/orchestrate` & `/api/banking/analyze` →403; grant → 200. (Use direct register, NOT auth_header which now grants.)
   - erasure: create data, `DELETE /api/profile`, assert 200/204 + subsequent `/api/auth/me` →401 + rows gone (e.g. loans list via new session empty).
   - encryption: upload→process→metadata round-trip returns masked fields; assert raw DB `DocumentMetadata.extracted_fields` values are ciphertext (not equal to masked plaintext, no "R"/digits leak). Mock OCR (`ocr_service._MOCK_TEXT`) yields name/pan/aadhaar/email/mobile/pincode/dob. Needs `document_processing` consent granted first.
   - audit redaction: orchestrate with query containing email/phone/PAN; assert stored `AgentRun.input_summary` has no raw PII (query via `audit_service.recent_agent_runs` or `/api/audit/agent-runs`).
4. Run pytest (expect ~120+), rebuild frontend.
5. Frontend (optional but for conformance): Consent page UI to grant/revoke (check `Consent.jsx` exists in `frontend/src/pages`); "Delete my account/data" button calling a new `ProfileAPI.eraseAccount()`/`PrivacyAPI`.

### Batch E — Data
`scripts/generate_demo_data.py`: bump demo users 45→≥50; add "low-income" + "variable-income" personas; (and consent seeding from D2).

### Batch F — Dashboard
`Dashboard.jsx`: explicit expenses/EMI/surplus tiles (backend already returns `banking.monthly_expense_estimate`, `lending.total_monthly_emi`, etc.).

### Batch G — Docs/naming
README fixes: line ~72 "15 routers"→14; §9 fix `/api/reviews`→`/api/recommendations/pending-review`, `/api/documents`→`/api/documents/upload`; demo password doc (actual `Passw0rd!` in tests; seed script may differ — check). Optional endpoint aliases (`/recommendations/{id}/dismiss`, `/audit` root), admin role-management endpoint.

## WATCH-OUTS
- After gating, verify `get_current_user` still imported where still used (banking/loans/investment/insurance/schemes all keep non-analyze endpoints using it — should be fine).
- `require_consent` re-checks per request (revocable). Umbrella `data_processing` satisfies any per-domain check.
- Erasure: FKs are plain (no cascade) — order matters; privacy_service already ordered children→parents.
- Don't mutate ORM `meta` in `_metadata_out` (mutate the Pydantic out only) — already correct.
- Pydantic v2 `ORMModel` not frozen → reassigning `out.extracted_fields` OK.

## NEXT IMMEDIATE STEP
Add erasure endpoint to `api/profile.py`, then seed consents in `generate_demo_data.py`, then add the 4 Batch-D test groups, run pytest, rebuild frontend.
