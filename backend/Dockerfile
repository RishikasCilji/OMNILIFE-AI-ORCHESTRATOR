# ==========================================================
# OMNILIFE backend — lean demo image.
# Installs only requirements-core.txt (+ psycopg2 for Postgres).
# Everything else degrades gracefully: keyword RAG, rule-based
# LLM, regex PII, mock OCR, sequential orchestrator.
# ==========================================================
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Only the core requirements are needed to run in demo mode. psycopg2-binary is
# added so the same image can talk to the Postgres service in docker-compose.
COPY requirements-core.txt ./
RUN pip install --no-cache-dir -r requirements-core.txt psycopg2-binary==2.9.10

# Application code + seeder scripts.
COPY app ./app
COPY scripts ./scripts

# Runtime data dir (uploads are processed then purged by design).
RUN mkdir -p data/uploads

# Run as a non-root user.
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Seed the database (idempotent: schemes upserted, demo users reset), then serve.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
