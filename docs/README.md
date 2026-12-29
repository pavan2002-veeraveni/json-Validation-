# Topic 9 — Application Documentation

Complete technical documentation for **Topic 9 — Create and Validate JSON Outputs**, a full-stack FastAPI + PostgreSQL + React/TypeScript application implementing schema-first Pydantic validation, OpenAI strict JSON Schema (`strict: true`), a bounded error-feedback repair loop, strict type-coercion rejection, a 100-input reproducible fuzz benchmark, all required runtime guardrails, and containerized CI/CD.

## Documentation Index

| Document | Contents |
|---|---|
| [COMPLETE-PROJECT-DOCUMENT.md](./COMPLETE-PROJECT-DOCUMENT.md) | **Single comprehensive assessor-ready project document** (planning through implementation, execution, testing, results, reflection, and submission checklist) |
| [01-codebase-overview.md](./01-codebase-overview.md) | Repository layout, module responsibilities, dependencies, and environment variable reference |
| [02-system-design.md](./02-system-design.md) | Architecture, sequence & state diagrams, DB ER schema, API contract, guardrails, and deployment design |
| [03-implementation-guide.md](./03-implementation-guide.md) | Deep walkthrough of Tasks 1–5, providers, repair loop, coercion rules, logging, and SPA serving |
| [04-execution-guide.md](./04-execution-guide.md) | Running via Docker Compose, standalone Docker, local dev, live OpenAI mode, CI/CD, and troubleshooting |
| [05-testing-strategy.md](./05-testing-strategy.md) | Full automated test matrix (38 `pytest` cases), migration checks, frontend build, Docker smoke tests, and security scans |
| [06-test-results-and-evidence.md](./06-test-results-and-evidence.md) | Real captured test outputs, fuzz benchmark tables, Docker/Compose verification, QA defect fixes, and rubric scorecard |

## Quick Assessment Mapping

| Task / Area | Primary Source Files | Verification |
|---|---|---|
| **Task 1 — Schema first** | `backend/app/schemas/ticket.py` | `GET /api/schema`, `test_task1_*` |
| **Task 2 — Structured output** | `backend/app/providers/openai_adapter.py`, `backend/app/schemas/ticket.py` | `test_task2_*` |
| **Task 3 — Repair loop** | `backend/app/services/extraction.py` | `test_task3_*`, `scripts/run_assessment_checks.py` |
| **Task 4 — Type coercion** | `backend/app/schemas/ticket.py`, `backend/app/services/extraction.py` | `test_task4_*`, `scripts/run_assessment_checks.py` |
| **Task 5 — Fuzz test (100 noisy inputs)** | `backend/app/services/benchmark.py` | `POST /api/benchmarks/fuzz`, `test_task5_*` |
| **Guardrails (all 6)** | `backend/app/core/budget.py`, `backend/app/core/logging.py`, `backend/app/services/extraction.py` | `test_guardrail_*`, `scripts/run_assessment_checks.py` |
| **Container & CI/CD** | `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `.github/workflows/ci-cd.yml` | Docker build, live smoke test, Compose health check |

> Root-level quick summary files also exist: [README.md](../README.md) and [EVIDENCE.md](../EVIDENCE.md).
