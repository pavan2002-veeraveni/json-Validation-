# 01 — Codebase Overview

This document describes the complete repository layout, module responsibilities, technology stack, and runtime configuration variables for the Topic 9 JSON Output Assessment application.

## Repository Structure

```text
topic9-json-assessment/
├── .github/
│   └── workflows/
│       └── ci-cd.yml                 # Single exact GitHub Actions CI/CD pipeline
├── docs/                             # Comprehensive technical documentation (this folder)
├── backend/
│   ├── alembic/
│   │   ├── env.py                    # Alembic runtime config (overrides URL from DATABASE_URL)
│   │   └── versions/
│   │       └── 0001_initial_schema.py# Initial DDL for 5 tables
│   ├── alembic.ini                   # Alembic config (SQLAlchemy URL & logger qualnames)
│   ├── app/
│   │   ├── api/
│   │   │   └── routes.py             # FastAPI /api/* endpoints
│   │   ├── core/
│   │   │   ├── budget.py             # Char & estimated-token input budget enforcement
│   │   │   ├── config.py             # Frozen Settings dataclass + env-driven get_settings()
│   │   │   └── logging.py            # Secret redaction, safe previews, structured JSON logging
│   │   ├── db/
│   │   │   ├── models.py             # SQLAlchemy 2.0 ORM models (5 tables)
│   │   │   └── session.py            # Engine factory, SessionLocal, init_db(), get_db()
│   │   ├── providers/
│   │   │   ├── base.py               # ModelProvider protocol + typed exception hierarchy
│   │   │   ├── fake_adapter.py       # Deterministic offline provider for tests & fuzzing
│   │   │   └── openai_adapter.py     # Live OpenAI strict JSON Schema adapter
│   │   ├── schemas/
│   │   │   ├── api.py                # Request/response Pydantic models + blank-text validator
│   │   │   └── ticket.py             # Single-source-of-truth Ticket model & derived JSON Schema
│   │   ├── services/
│   │   │   ├── benchmark.py          # 100-sample fixed-seed fuzz corpus & benchmark runner
│   │   │   └── extraction.py         # Bounded repair loop, backoff retry, trace, quarantine
│   │   └── main.py                   # FastAPI app, CORS, lifespan init_db(), optional SPA serving
│   ├── scripts/
│   │   └── run_assessment_checks.py  # CLI script exercising Tasks 1–5 & all guardrails
│   ├── tests/
│   │   └── test_assessment.py        # 38 automated pytest unit/API/guardrail tests
│   ├── .python-version               # Pinned Python 3.12 for Vercel builds
│   └── requirements.txt              # Python dependency specifications
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   └── client.ts             # Typed fetch client for /api/* with X-Request-ID header
│   │   ├── types/
│   │   │   └── api.ts                # TypeScript interfaces matching backend API schemas
│   │   ├── App.tsx                   # Dashboard UI (extraction, trace, benchmark, quarantine, schema)
│   │   ├── index.css                 # Application styling
│   │   └── main.tsx                  # React 18 root mount
│   ├── index.html                    # Vite HTML entry
│   ├── package.json                  # Frontend scripts & dependencies
│   ├── package-lock.json             # Locked dependency graph for deterministic npm ci
│   ├── tsconfig.json                 # Strict TypeScript config (pinned typeRoots)
│   └── vite.config.ts                # Vite config with /api dev proxy to localhost:8000
├── .dockerignore                     # Excludes secrets, caches, venv, node_modules from image context
├── .env.example                      # Template for environment variables (never commit .env)
├── .gitignore                        # Ignores .env, caches, venv, local DBs, node_modules, dist
├── Dockerfile                        # 3-stage non-root production image (API + built SPA)
├── docker-compose.yml                # PostgreSQL 16 + full-stack app service definitions
├── EVIDENCE.md                       # Captured terminal outputs proving Tasks 1–5 & guardrails
├── README.md                         # Project overview & quick start
├── run_local.sh                      # Bash helper for local dev (Postgres + Alembic + API + Vite)
└── vercel.json                       # Vercel Services config (Vite SPA + FastAPI backend)
```

## Module Responsibilities

### Backend (`backend/app/`)
- **`schemas/ticket.py`**: Defines `Ticket` (`model_config = ConfigDict(strict=True, extra="forbid")`), `get_openai_strict_schema()`, and `build_openai_response_format()`. Single source of truth for validation and JSON Schema generation.
- **`schemas/api.py`**: API DTOs (`ExtractionRequest`, `ExtractionResponse`, `AttemptSummary`, `BenchmarkRequest`, `BenchmarkResponse`, `TraceEventOut`, `QuarantineOut`). Rejects blank/whitespace-only `text` and locks `BenchmarkRequest.sample_count` to `100`.
- **`core/config.py`**: Loads settings dynamically from environment variables via `get_settings()`.
- **`core/budget.py`**: Deterministic character limit and token estimate (`ceil(len(text) / 4)`) gate raising `BudgetExceededError`.
- **`core/logging.py`**: Redacts `sk-...`, `Authorization: Bearer ...`, and `api_key=...` patterns; provides `safe_preview()` and JSON-structured `log_structured()`.
- **`providers/base.py`**: Defines `ModelProvider` protocol, `ProviderResponse` dataclass, and typed error classes (`ProviderTimeoutError`, `ProviderTransientError`, `ProviderPermanentError`, `ProviderRefusalError`, `ProviderCredentialsError`).
- **`providers/fake_adapter.py`**: Deterministic offline provider supporting scenarios `happy`, `repair_success`, `coercion_reject`, `exhausted`, `timeout`, `transient_retry`, and `fuzz:<fault>`.
- **`providers/openai_adapter.py`**: Production OpenAI SDK client calling `chat.completions.create()` with `temperature=0`, strict `response_format`, and per-call `timeout`. Refuses to fall back to mock if credentials are missing.
- **`services/extraction.py`**: Orchestrates budget check, provider call loop, transient retry with capped exponential backoff + jitter, strict Pydantic validation, coercion classification, error-feedback repair loop, hard step/hop limit, trace persistence, secret redaction, and fail-closed quarantine.
- **`services/benchmark.py`**: Generates a fixed-seed 100-sample noisy corpus (`generate_noisy_samples`) and compares baseline (`max_attempts=1`) vs repaired (`max_attempts=settings.max_attempts`).
- **`db/models.py` & `db/session.py`**: SQLAlchemy 2.0 ORM definitions and session lifecycle helpers for PostgreSQL or SQLite.
- **`api/routes.py`**: FastAPI router mounted at `/api` exposing 7 REST endpoints.
- **`main.py`**: App entrypoint with CORS (`CORS_ORIGINS`), lifespan DB initialization, and conditional SPA static serving (`STATIC_DIR`).

### Frontend (`frontend/src/`)
- **`api/client.ts`**: Wraps `fetch()` with `handleJson()`, attaching `X-Request-ID` (`crypto.randomUUID()`) on extraction requests and surfacing structured backend error details including `runId`.
- **`types/api.ts`**: TypeScript contracts mirroring backend Pydantic models.
- **`App.tsx`**: Single-page dashboard allowing users to switch `mock`/`live` mode, select failure scenarios, trigger extractions, inspect attempt summaries and structured trace events, execute the 100-input fuzz benchmark, review quarantined failures, and inspect the live derived strict JSON Schema.

## Technology & Dependency Stack

| Layer | Technologies |
|---|---|
| **Backend Runtime** | Python 3.12 (Docker/CI) / 3.13 (local verified), FastAPI `>=0.115.0`, Uvicorn (`standard`) `>=0.30.0` |
| **Validation & AI SDK** | Pydantic v2 `>=2.8.0` (`strict=True`), OpenAI Python SDK `>=1.40.0` |
| **Database & Migrations** | PostgreSQL `16-alpine` (Docker Compose/CI), SQLite (local/standalone/tests), SQLAlchemy `>=2.0.30`, Alembic `>=1.13.0`, `psycopg[binary] >=3.2.0` |
| **Testing & HTTP** | `pytest >=8.0.0`, `httpx >=0.27.0` |
| **Frontend** | React `^18.3.1`, TypeScript `^5.6.2`, Vite `^5.4.10` |
| **Container & CI/CD** | Multi-stage Docker (`node:22-alpine` + `python:3.12-slim`), Docker Compose, GitHub Actions + GHCR |

## Environment Variables

| Variable | Default (`config.py` / `Dockerfile` / Compose) | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./topic9_local.db` (local) / `sqlite:////tmp/topic9.db` (Vercel) / `sqlite:////app/data/topic9.db` (Docker) / PostgreSQL (Compose) | SQLAlchemy database connection string |
| `VERCEL` | auto-set on Vercel | Triggers read-only-safe `/tmp/topic9.db` fallback when `DATABASE_URL` is unset |
| `OPENAI_API_KEY` | unset | Required **only** for `mode="live"`; placeholder value rejected |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model passed to OpenAI Chat Completions API |
| `MAX_ATTEMPTS` | `3` | Maximum schema-validation repair attempts |
| `MAX_HOPS` | `6` | Hard cap on total provider API calls (including transient retries) |
| `PER_CALL_TIMEOUT_SECONDS` | `15.0` | Timeout passed per provider request |
| `MAX_INPUT_CHARS` | `4000` | Maximum allowed input character length |
| `MAX_INPUT_TOKENS` | `1000` | Maximum estimated input tokens (`ceil(chars/4)`) |
| `TRANSIENT_MAX_RETRIES` | `2` | Maximum retries on transient errors (`429`, connection, `5xx`) per attempt |
| `BACKOFF_BASE_SECONDS` | `0.25` | Initial exponential backoff base delay |
| `BACKOFF_MAX_SECONDS` | `2.0` | Maximum backoff delay cap |
| `BENCHMARK_SAMPLE_COUNT` | `100` | Default fuzz benchmark sample count |
| `BENCHMARK_SEED` | `42` | Default RNG seed for reproducible fuzz benchmarks |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed CORS origins |
| `STATIC_DIR` | `/app/static` | Directory containing built Vite SPA (`index.html` + `assets/`) |
| `PORT` | `8000` | Internal HTTP server port inside container |
| `APP_PORT` | `8000` (Compose override: `8009`) | Host port mapped to container port `8000` |
| `POSTGRES_PORT` | `5432` (Compose override: `5449`) | Host port mapped to PostgreSQL port `5432` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `postgres` / `postgres` / `topic9_json` | PostgreSQL container initialization credentials |
