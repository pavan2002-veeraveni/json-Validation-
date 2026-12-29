# 04 — Execution Guide

## Prerequisites

- **Docker Desktop** (recommended for full-stack PostgreSQL execution), **or**
- **Local dev**: Python `3.10+` (verified on `3.13.15`) and Node.js `18+` (verified on `24.13.0`).
- **Optional for live mode**: `OPENAI_API_KEY` set via environment variable (never commit `.env`).

> **Note on Project Path:** If your workspace contains a nested folder, run commands from the inner `topic9-json-assessment/` directory containing `Dockerfile`, `docker-compose.yml`, `backend/`, and `frontend/`.

---

## Option 1 — Full-Stack with Docker Compose (Recommended)

### Default Ports (`8000` / `5432`)
```powershell
docker compose up -d --build
```
Access:
- Frontend Dashboard: `http://localhost:8000`
- API Health: `http://localhost:8000/api/health`
- Swagger Docs: `http://localhost:8000/docs`

### Custom Host Ports (when `8000` or `5432` are already in use)
```powershell
$env:APP_PORT = "8009"
$env:POSTGRES_PORT = "5449"
docker compose up -d --build
```
*(In bash: `APP_PORT=8009 POSTGRES_PORT=5449 docker compose up -d --build`.)*

Access with custom ports:
- Frontend Dashboard: `http://localhost:8009`
- API Health: `http://localhost:8009/api/health`
- Derived Schema: `http://localhost:8009/api/schema`
- Swagger Docs: `http://localhost:8009/docs`

### Manage Compose Stack
```powershell
docker compose ps
docker compose logs -f app
docker compose down          # Stop containers (preserves pgdata volume)
docker compose down -v       # Stop containers and remove database volume
```

---

## Option 2 — Standalone Docker Image (SQLite Default)

```powershell
docker build -t topic9-json-assessment:local .
docker run --rm -p 8000:8000 topic9-json-assessment:local
```
Runs Alembic `upgrade head` against `/app/data/topic9.db` and serves both `/api/*` and the built React SPA at `http://localhost:8000`.

To enable live OpenAI mode in a container:
```powershell
docker run --rm -p 8000:8000 -e OPENAI_API_KEY="$env:OPENAI_API_KEY" topic9-json-assessment:local
```

---

## Option 3 — Local Development (Backend + Frontend)

### 1. Environment File (Optional)
```powershell
Copy-Item .env.example .env
# Edit .env to set OPENAI_API_KEY if using live mode. Never commit .env.
```

### 2. Backend Setup (PowerShell)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# Option A: SQLite (no external DB needed)
$env:DATABASE_URL = "sqlite:///./topic9_local.db"
$env:PYTHONPATH = "."
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# Option B: PostgreSQL via Compose
# docker compose up -d postgres
# $env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/topic9_json"
```

### 3. Frontend Setup
```powershell
cd frontend
npm install          # or `npm ci` to use frontend/package-lock.json
npm run dev          # Opens Vite dev server at http://localhost:5173 (proxies /api -> :8000)
```

Production frontend build:
```powershell
cd frontend
npm run build        # Runs tsc && vite build -> frontend/dist/
```

### 4. Bash One-Command Helper
On Linux/macOS/Git Bash (after installing dependencies):
```bash
./run_local.sh
```

---

## Option 4 — Running Tests & Assessment Checks

No API keys are required (uses isolated SQLite + `FakeProvider`).

```powershell
cd backend
$env:PYTHONPATH = "."

# Automated pytest suite (38 tests)
.\.venv\Scripts\python.exe -m pytest -v tests/test_assessment.py

# CLI verification script (Tasks 1–5 + all guardrail traces + fault distribution)
.\.venv\Scripts\python.exe scripts/run_assessment_checks.py
```

---

## CI/CD Pipeline Execution (`.github/workflows/ci-cd.yml`)

Triggered automatically on `push` to `main`, `pull_request` to `main`, and manual `workflow_dispatch`:

1. **`backend-ci`**: starts `postgres:16-alpine` service container, installs `backend/requirements.txt`, runs secret-hygiene scan (`sk-...`), verifies `alembic upgrade head → downgrade base → upgrade head`, runs `pytest`, and runs `scripts/run_assessment_checks.py`.
2. **`frontend-ci`**: runs `npm ci` and `npm run build` (`tsc && vite build`).
3. **`docker-ci-cd`**: depends on both CI jobs; builds `Dockerfile` with Buildx + GHA layer cache, runs a live container smoke test (`/api/health`, `/api/schema`, mock `POST /api/extractions`, SPA `/`), publishes to `ghcr.io/<owner>/<repo>` on pushes to `main`, and triggers `DEPLOY_WEBHOOK_URL` if configured as a repository secret.

---

## Option 5 — Live Production Deployment on Vercel

The repository is linked to Vercel using **Vercel Services** (`vercel.json`, Beta on all plans) combining the Vite React SPA (`frontend/`) and FastAPI Python `3.12` API (`backend/app.main:app`). Every push to `main` triggers an automatic production deploy.

- **Production URL:** https://json-validation-ten.vercel.app
- **Project Name:** `json-validation`
- **Database Behavior:** When `DATABASE_URL` is unset on Vercel, `backend/app/core/config.py` safely falls back to ephemeral `sqlite:////tmp/topic9.db`. Set `DATABASE_URL` (e.g., Neon Postgres from the Vercel Marketplace) for durable cross-instance persistence.
- **Live OpenAI Mode:** Set `OPENAI_API_KEY` in Vercel Project Settings → Environment Variables and redeploy.

---

## Troubleshooting

| Symptom | Cause | Resolution |
|---|---|---|
| `Bind for 0.0.0.0:5432 failed: port is already allocated` | Another PostgreSQL instance uses `5432` | Set `$env:POSTGRES_PORT="5449"` (and `$env:APP_PORT="8009"` if `8000` is busy). |
| `HTTP 503 credentials_missing` | `mode="live"` requested without a valid `OPENAI_API_KEY` | Set `OPENAI_API_KEY` in environment/`.env`, or use `mode="mock"`. |
| `KeyError: 'qualname'` running Alembic | Missing `qualname` in older `alembic.ini` | Fixed in `backend/alembic.ini` (`sqlalchemy.engine` and `alembic`). |
| `error TS6053` from ancestor `node_modules/@types` | TypeScript walks parent directories for `@types` | Fixed via `"typeRoots": ["./node_modules/@types"]` in `frontend/tsconfig.json`. |
| `WinError 32` cleaning temp SQLite file | SQLAlchemy engine/session left open on Windows | Fixed in `run_assessment_checks.py` and `test_assessment.py` (`db.close()`, `engine.dispose()`). |
