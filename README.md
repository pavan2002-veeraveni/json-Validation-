# Topic 9 — Full Stack JSON Output Assessment App

Runnable full-stack application demonstrating **Topic 9: Create and Validate JSON Outputs** — schema-first Pydantic design, OpenAI strict JSON Schema (`strict: true`), bounded repair loop, strict rejection of silent type coercion (`"5"` vs `5`), 100-input reproducible fuzz benchmark, all 6 runtime guardrails, structured traces, safe failure quarantine, multi-stage Docker container, GitHub Actions CI/CD, and live Vercel deployment.

## Live Links & Documentation

- **Live Production App (Vercel):** https://json-validation-ten.vercel.app
- **GitHub Repository:** https://github.com/pavan2002-veeraveni/json-Validation-
- **CI/CD Workflow:** [.github/workflows/ci-cd.yml](./.github/workflows/ci-cd.yml)
- **Container Image (GHCR):** `ghcr.io/pavan2002-veeraveni/json-validation:latest`
- **Full Documentation Suite:** [docs/README.md](./docs/README.md) (codebase, system design, implementation, execution, testing, results)
- **Captured Evidence:** [EVIDENCE.md](./EVIDENCE.md)

## Project Structure

- `backend/app/schemas/` — Single-source-of-truth `Ticket` Pydantic v2 model (`strict=True`, `extra="forbid"`, blank-title guard) and derived OpenAI strict JSON Schema.
- `backend/app/core/` — Env-driven settings (with Vercel `/tmp/topic9.db` fallback), token/character input budget gate, and secret-redacting structured logging.
- `backend/app/providers/` — `ModelProvider` protocol, `OpenAIProvider` (`response_format` `json_schema` + `strict: true` + per-call timeout), and `FakeProvider` (deterministic offline testing).
- `backend/app/services/` — `ExtractionService` (bounded repair loop, transient exponential backoff, DB/log redaction, quarantine) and `BenchmarkService` (100-sample fixed-seed fuzz harness).
- `backend/app/db/` & `backend/alembic/` — SQLAlchemy 2.0 models (`runs`, `attempts`, `trace_events`, `quarantine`, `benchmark_runs`) and Alembic migration `0001_initial_schema`.
- `backend/app/api/` — FastAPI routes (`/api/health`, `/api/schema`, `/api/extractions`, `/api/benchmarks/fuzz`, `/api/runs/{run_id}`, `/api/runs/{run_id}/trace`, `/api/quarantine`).
- `backend/tests/test_assessment.py` — Automated `pytest` suite (38 tests) covering Tasks 1–5, `OpenAIProvider` contract, config fallback, and all guardrails without requiring credentials.
- `frontend/` — React + TypeScript + Vite dashboard.
- `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `vercel.json` — Production container & Vercel Services deployment configuration.

## Quick Start

### 1. Environment
```bash
cp .env.example .env
# Optional: set OPENAI_API_KEY in .env for live mode. Never commit .env.
```

### 2. Full-Stack via Docker Compose (Recommended)
```bash
docker compose up -d --build
# If ports 8000 / 5432 are occupied:
# APP_PORT=8009 POSTGRES_PORT=5449 docker compose up -d --build
```
Open `http://localhost:8000` (or `http://localhost:8009` with override).

### 3. Local Development
```bash
docker compose up -d postgres
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
In a second terminal:
```bash
cd frontend
npm ci
npm run dev
```
Open `http://localhost:5173`. Or run `./run_local.sh` after installing dependencies.

### 4. Run Tests & Evidence Script (No Credentials Needed)
```bash
cd backend
PYTHONPATH=. pytest -v tests/test_assessment.py
PYTHONPATH=. python scripts/run_assessment_checks.py
```

## Assessment Task Mapping

| Task | Implementation | Verification |
|---|---|---|
| Task 1 — Schema first | `backend/app/schemas/ticket.py` (`Ticket`, `get_openai_strict_schema`) | `GET /api/schema`, `test_task1_*` |
| Task 2 — Structured output | `backend/app/providers/openai_adapter.py` (`strict: True`) | `test_task2_*` |
| Task 3 — Repair loop | `backend/app/services/extraction.py` (`max_attempts=3`) | `test_task3_*` |
| Task 4 — Type coercion | `StrictInt` + `ConfigDict(strict=True)` | `test_task4_*` |
| Task 5 — Fuzz test | `backend/app/services/benchmark.py` (100 samples, `seed=42`) | `POST /api/benchmarks/fuzz`, `test_task5_*` |
| Guardrails | Step/hop limit, timeout, backoff retry, token budget, quarantine, secret redaction | `test_guardrail_*`, `EVIDENCE.md` |
