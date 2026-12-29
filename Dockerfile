# syntax=docker/dockerfile:1

# ==============================================================================
# Stage 1: Build React + TypeScript + Vite frontend
# ==============================================================================
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then \
        npm ci --no-audit --no-fund; \
    else \
        npm install --no-audit --no-fund; \
    fi

COPY frontend/ ./
RUN npm run build

# ==============================================================================
# Stage 2: Install Python backend dependencies into an isolated venv
# ==============================================================================
FROM python:3.12-slim AS python-builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/requirements.txt ./requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt

# ==============================================================================
# Stage 3: Minimal hardened non-root runtime image (FastAPI API + built SPA)
# ==============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/opt/venv/bin:$PATH" \
    STATIC_DIR=/app/static \
    DATABASE_URL=sqlite:////app/data/topic9.db \
    PORT=8000

WORKDIR /app

# Create non-root system user and writable directory for standalone SQLite mode
RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid appuser --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data /app/static \
    && chown -R appuser:appuser /app

# Copy isolated Python virtual environment from builder
COPY --from=python-builder /opt/venv /opt/venv

# Copy backend runtime source, Alembic migrations, and verification script
COPY --chown=appuser:appuser backend/app ./app
COPY --chown=appuser:appuser backend/alembic ./alembic
COPY --chown=appuser:appuser backend/alembic.ini ./alembic.ini
COPY --chown=appuser:appuser backend/scripts ./scripts

# Copy compiled frontend static bundle from frontend-builder
COPY --from=frontend-builder --chown=appuser:appuser /frontend/dist ./static

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=3)" || exit 1

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
