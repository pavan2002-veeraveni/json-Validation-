#!/usr/bin/env bash
set -euo pipefail

echo "Starting PostgreSQL via Docker Compose..."
docker compose up -d postgres

echo "Running database migrations..."
(cd backend && alembic upgrade head)

echo "Starting FastAPI backend on http://localhost:8000 ..."
(cd backend && uvicorn app.main:app --reload --port 8000) &
BACKEND_PID=$!

echo "Starting Vite frontend on http://localhost:5173 ..."
(cd frontend && npm run dev) &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true" EXIT
wait
