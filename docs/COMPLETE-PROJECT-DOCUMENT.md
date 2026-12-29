# Topic 9 — Complete Project Document: Create and Validate JSON Outputs

**Application:** Topic 9 — Full Stack JSON Output Assessment App  
**Repository:** https://github.com/pavan2002-veeraveni/json-Validation-  
**Live Deployment (Vercel):** https://json-validation-ten.vercel.app  
**Container Image (GHCR):** `ghcr.io/pavan2002-veeraveni/json-validation:latest`  
**Document Date:** 2026-12-29  
**Document Purpose:** End-to-end engineering and assessment record covering planning, design, implementation, execution, testing, measured results, limitations, and submission readiness — grounded strictly in this repository and observed execution outputs.

> **Important Scope Clarification (Structured Outputs vs. Function Calling):**  
> This repository implements the **Topic 9 — Create and Validate JSON Outputs** assessment (`response_format: {"type": "json_schema", "strict": true}`), **not** an OpenAI `tools` / parallel function-calling agent. Items from generic assessment templates that ask about tool dispatch loops, parallel tool calls, unknown tool names, or `role: "tool"` messages are explicitly marked **Not Implemented / Not Applicable** in Sections 2, 6, and 10 rather than fabricated.

---

## 1. Project Overview

### Application Purpose
The application demonstrates reliable machine-consumable JSON extraction from unstructured support/incident text. Rather than trusting raw LLM text, it derives an OpenAI strict JSON Schema directly from a strict Pydantic v2 model (`Ticket`), enforces schema compliance with a bounded error-feedback repair loop, rejects silent type coercions (such as `"5"` instead of `5`), quarantines unrecoverable failures without ever returning unvalidated payloads, records structured audit traces in a relational database, and measures repair effectiveness across a reproducible 100-input noisy fuzz corpus.

### Target Users
- **Assessment examiners / technical reviewers** verifying Tasks 1–5, guardrails, measurements, traceability, and automated tests.
- **Developers / QA engineers** interactively testing mock failure scenarios (`happy`, `repair_success`, `coercion_reject`, `exhausted`, `timeout`, `transient_retry`), inspecting traces and quarantine records, running the 100-input fuzz benchmark, or exercising live OpenAI mode via an environment-supplied key.

### Main Features
1. **Schema-first `Ticket` contract** (`strict=True`, `extra="forbid"`, blank-title guard) with derived OpenAI strict JSON Schema exposed at `GET /api/schema`.
2. **Dual provider abstraction**: deterministic offline `FakeProvider` (`mode="mock"`) and live `OpenAIProvider` (`mode="live"`, reading `OPENAI_API_KEY` from environment variables only, with zero fallback to mock).
3. **Bounded repair loop** (`max_attempts=3`, `max_hops=6`) that appends compact validation errors back into conversation messages and fails closed to a `quarantine` table on exhaustion or provider errors.
4. **Strict type-coercion rejection** rejecting `"5"`, booleans (`true`), floats (`4.0`, `4.5`), `null`, non-string titles/tags, and non-list `tags`, classifying and logging them as `coercion_rejected`.
5. **100-input reproducible fuzz benchmark** (`seed=42`) comparing single-pass strict validation (`max_attempts=1`) against the feedback repair loop (`max_attempts=3`).
6. **Guardrails & observability**: input char/token budget gate, per-call timeout, capped exponential backoff retry with jitter, secret redaction across logs and DB columns, and queryable trace events.
7. **React + TypeScript + Vite dashboard** for interactive extraction, trace inspection, benchmark execution, quarantine review, and schema viewing.
8. **Production packaging & delivery**: 3-stage non-root `Dockerfile`, `docker-compose.yml` (PostgreSQL 16 + app), single GitHub Actions CI/CD workflow pushing to GHCR, and Vercel Services deployment (`vercel.json`).

### Scope and Key Assumptions
- **In scope:** All 5 Topic 9 core tasks, all 6 required guardrails, PostgreSQL/SQLite persistence via SQLAlchemy 2.0 and Alembic, React dashboard, automated `pytest` suite, Docker packaging, GitHub Actions CI/CD, and Vercel deployment.
- **Out of scope / not present in repository:**
  - OpenAI `tools` / function calling, parallel tool dispatch, or `role: "tool"` message handling.
  - Optional bonus **Stretch Task** (wiring into a Topic 1 agent loop — no Topic 1 repository exists in this workspace).
  - Real OpenAI API billing/network execution (no `OPENAI_API_KEY` is configured in this environment; `OpenAIProvider` is verified via mocked SDK unit tests).
  - User authentication, role-based access control, or API rate limiting.
- **Key assumptions:**
  - Token count is approximated deterministically as `max(1, ceil(len(text) / 4))` rather than using `tiktoken`.
  - On Vercel serverless deployments without `DATABASE_URL`, ephemeral `/tmp/topic9.db` SQLite storage is used per instance; persistent cross-instance storage requires setting `DATABASE_URL` (e.g., PostgreSQL).

---

## 2. Requirements and Acceptance Criteria

### Topic 9 Core Requirements & Guardrails Mapping

| Requirement | Acceptance Criteria | Implementation Location | Verification & Evidence | Status |
|---|---|---|---|---|
| **Task 1 — Schema first** (15 marks) | Pydantic model is single source of truth; JSON Schema derived from it; runnable command + output + success/failure tests. | [ticket.py](../backend/app/schemas/ticket.py) (`Ticket`, `get_openai_strict_schema`), [routes.py](../backend/app/api/routes.py) (`GET /api/schema`) | `test_task1_*` (4 tests), [EVIDENCE.md](../EVIDENCE.md), `scripts/run_assessment_checks.py` | **Implemented & Verified** |
| **Task 2 — Structured output** (20 marks) | Uses `response_format` `json_schema` with `strict: true`; fails without credentials; tests success & failure. | [ticket.py](../backend/app/schemas/ticket.py) (`build_openai_response_format`), [openai_adapter.py](../backend/app/providers/openai_adapter.py) | `test_task2_*` (6 tests, mocked SDK contract), live Vercel `LIVE_NO_KEY → 503` | **Implemented & Verified** *(live OpenAI API call externally blocked: no key)* |
| **Task 3 — Repair loop** (20 marks) | On validation failure, feeds error back and retries up to 3 times; never returns unvalidated data. | [extraction.py](../backend/app/services/extraction.py) (`ExtractionService.extract`) | `test_task3_*` (4 tests), [EVIDENCE.md](../EVIDENCE.md), live Vercel `REPAIR → 200`, `EXHAUSTED → 422` | **Implemented & Verified** |
| **Task 4 — Type coercion** (25 marks) | Rejects silent coercions (`"5"` vs `5`) and logs them; tests success & failure. | [ticket.py](../backend/app/schemas/ticket.py) (`StrictInt`, `StrictStr`, `strict=True`), [extraction.py](../backend/app/services/extraction.py) (`summarize_validation_error`) | `test_task4_*` (11 tests including parametrized matrix), [EVIDENCE.md](../EVIDENCE.md), live Vercel `COERCION → 200` | **Implemented & Verified** |
| **Task 5 — Fuzz test** (20 marks) | 100 noisy inputs; report parse success rate before and after repair; reproducible. | [benchmark.py](../backend/app/services/benchmark.py) (`generate_noisy_samples`, `BenchmarkService`) | `test_task5_*` (3 tests), `49/100 → 96/100` (`+47.0 pp`), [EVIDENCE.md](../EVIDENCE.md) | **Implemented & Verified** |
| **Guardrail — Step limit** | Hard cap on loop iterations / API hops with log ending with limit message. | [config.py](../backend/app/core/config.py) (`max_attempts=3`, `max_hops=6`), [extraction.py](../backend/app/services/extraction.py) | `test_guardrail_step_limit_enforced_by_max_hops`, `step_limit_reached` trace in [EVIDENCE.md](../EVIDENCE.md) | **Implemented & Verified** |
| **Guardrail — Timeout** | Per-call timeout preventing hanging requests; log showing timeout firing. | [openai_adapter.py](../backend/app/providers/openai_adapter.py) (`timeout=timeout_seconds`), [extraction.py](../backend/app/services/extraction.py) | `test_guardrail_timeout_is_typed_and_logged`, `provider_timeout` trace in [EVIDENCE.md](../EVIDENCE.md), live Vercel `504` | **Implemented & Verified** |
| **Guardrail — Retry / Backoff** | Exponential backoff on transient errors, capped attempts; retry log excerpt. | [extraction.py](../backend/app/services/extraction.py) (`transient_max_retries=2`, base `0.25s`, cap `2.0s` + jitter) | `test_guardrail_transient_retry_*` (2 tests), `transient_retry_backoff` trace in [EVIDENCE.md](../EVIDENCE.md) | **Implemented & Verified** |
| **Guardrail — Token budget** | Refuse or truncate requests exceeding budget; budget rejection log. | [budget.py](../backend/app/core/budget.py) (`max_chars=4000`, `max_tokens=1000`), [extraction.py](../backend/app/services/extraction.py) | `test_guardrail_budget_rejection`, `budget_rejected` trace in [EVIDENCE.md](../EVIDENCE.md), live Vercel `413` | **Implemented & Verified** |
| **Guardrail — Validation / Quarantine** | Never return unvalidated model output; quarantined failure example. | [extraction.py](../backend/app/services/extraction.py), [models.py](../backend/app/db/models.py) (`QuarantineRecord`) | `test_task3_repair_exhausted_*`, `quarantine` output in [EVIDENCE.md](../EVIDENCE.md) | **Implemented & Verified** |
| **Guardrail — Secret hygiene** | Keys read only from env vars; grep output proving no key in source. | [config.py](../backend/app/core/config.py), [logging.py](../backend/app/core/logging.py) (`redact_secrets`) | `test_guardrail_secret_redaction_in_db_and_logs`, secret scan in [EVIDENCE.md](../EVIDENCE.md) & CI | **Implemented & Verified** |
| **Stretch Task (+5 bonus)** | Wire into Topic 1 agent loop and submit trace. | None | None | **Not Implemented / N/A** *(no Topic 1 agent loop in repo)* |

### Status of Generic Function-Calling Checklist Items
| Requested Item | Status in This Repository | Notes |
|---|---|---|
| Strict function schemas (`tools`) | **N/A (Structured Output used instead)** | Strict JSON Schema is enforced via `response_format` (`json_schema`, `strict: true`) for `Ticket`. |
| Tool dispatch loop | **N/A (Repair loop implemented instead)** | Bounded `for attempt_num in range(1, max_attempts + 1)` loop retries schema validation with error feedback. |
| Parallel tool calls | **Not Implemented / N/A** | Single JSON object extraction per request; no `tool_calls` array. |
| Unknown tools / tool exceptions | **Not Implemented / N/A** | Replaced by malformed JSON, schema violations, coercion rejection, refusal, timeout, transient, and permanent provider errors. |
| Recoverable errors | **Implemented & Verified** | Validation failures trigger repair loop; transient provider errors (`429`/connection/`5xx`) trigger exponential backoff retry. |
| Submission deliverables | **Mostly Verified (see Section 14)** | Source, tests, traces, docs, GitHub repo, CI/CD, and Vercel live URL exist; `backend/requirements.txt` uses `>=` ranges (not exact pins); no Loom/YouTube video or PNG screenshots exist. |

---

## 3. Planning and Design

### Implementation Plan & Delivered Phases
1. **Core Backend & Database:** Schema-first `Ticket` model, SQLAlchemy 2.0 ORM (`5` tables), Alembic initial migration (`0001_initial_schema`), provider protocol + `FakeProvider` + `OpenAIProvider`, budget gate, secret-redacting structured logger, `ExtractionService`, and `BenchmarkService`.
2. **REST API & Dashboard:** FastAPI `/api/*` router + React 18 / TypeScript / Vite dashboard wired through relative `/api` paths.
3. **Containerization & CI/CD:** 3-stage non-root `Dockerfile`, `.dockerignore`, `docker-compose.yml` (PostgreSQL 16 + `app` with configurable host ports), and `.github/workflows/ci-cd.yml` (PostgreSQL CI service, secret scan, Alembic reversibility, `pytest`, CLI checks, frontend build, Docker smoke test, GHCR publish).
4. **QA Audit & Remediation:** Fixed `backend/alembic.ini` missing `qualname`, Windows temp-DB lock in `run_assessment_checks.py`, ancestor `@types` resolution in `frontend/tsconfig.json`, DB secret-redaction gaps (`attempts.validation_error_summary`, `runs.error_message`), `list_type`/`int_from_float` coercion classification, blank-input validators, `FakeProvider` feedback verification, empty `EVIDENCE.md`, and expanded `pytest` from 12 to 38 cases.
5. **Cloud Deployment & Documentation:** Added `vercel.json` (Vercel Services: Vite SPA + FastAPI Python `3.12`), `backend/.python-version`, serverless `/tmp/topic9.db` fallback, GitHub repo push, and live Vercel deployment verification.

### Major Design Decisions & Evidenced Alternatives
| Decision | Chosen Approach | Alternative Evidenced in Repo | Rationale |
|---|---|---|---|
| **Single source of truth** | `Ticket` Pydantic v2 model with `strict=True, extra="forbid"` deriving JSON Schema | Hand-written JSON Schema (starter snippet caveat) | Prevents schema drift between OpenAI prompt contract and runtime validator. |
| **Offline-first testability** | `ModelProvider` protocol with `FakeProvider` and `OpenAIProvider` | Requiring live `OPENAI_API_KEY` | Allows deterministic CI, fuzz benchmarking, and automated tests with zero credentials while preserving live-mode fail-fast (`HTTP 503`). |
| **Dual database support** | SQLAlchemy 2.0 + Alembic supporting PostgreSQL and SQLite | PostgreSQL only | PostgreSQL runs in Docker Compose and GitHub CI; SQLite supports tests, standalone Docker, and zero-config Vercel fallback (`/tmp/topic9.db`). |
| **Single-container packaging** | FastAPI serves built Vite SPA when `STATIC_DIR/index.html` exists | Separate Nginx + API containers | Eliminates process supervisors inside one container; keeps `uvicorn` as single PID 1 under non-root `appuser`. |
| **Vercel multi-runtime deployment** | `vercel.json` `services` (`frontend` + `backend`) | Docker container deployment on Vercel | Builds Vite SPA to CDN and FastAPI to Python `3.12` Fluid Compute atomically in 12s under one URL with `/api/*` rewrite. |
| **Error handling** | Fail-closed quarantine returning `422`/`504` with no `result` field | Raising generic `RuntimeError` (starter snippet) | Guarantees callers never receive unvalidated JSON and persists redacted audit evidence. |

### Known Constraints
- **Ephemeral Vercel storage:** `/tmp/topic9.db` is local to a serverless instance and resets on cold starts unless `DATABASE_URL` points to an external PostgreSQL database.
- **Offline OpenAI validation:** Live OpenAI API responses could not be captured without an `OPENAI_API_KEY`.
- **Single-worker container default:** `uvicorn` starts without `--workers` to avoid SQLite write-locking in standalone container mode.

### System Architecture Diagram

```mermaid
flowchart LR
    User["User / Browser / API Client"]
    UI["React + TypeScript SPA\n(Vite build)"]
    API["FastAPI Application\n(/api/* routes)"]
    Budget["Input Budget Gate\n(chars + est. tokens)"]
    Service["ExtractionService\n(repair loop, backoff, quarantine)"]
    Bench["BenchmarkService\n(100-sample seed=42 fuzz)"]
    Schema["Pydantic Ticket\n(strict=True, extra=forbid)"]
    Fake["FakeProvider\n(deterministic mock)"]
    OpenAI["OpenAIProvider\n(strict json_schema)"]
    DB[("PostgreSQL 16 / SQLite\nSQLAlchemy 2.0 + Alembic")]

    User --> UI
    User --> API
    UI -->|"relative /api/*"| API
    API --> Budget
    API --> Bench
    Budget --> Service
    Bench --> Service
    Service --> Schema
    Service --> Fake
    Service --> OpenAI
    Service --> DB
    Bench --> DB
```

### Extraction & Repair Workflow Diagram

```mermaid
sequenceDiagram
    participant C as Client / UI
    participant R as FastAPI (/api/extractions)
    participant S as ExtractionService
    participant B as Budget Gate
    participant P as ModelProvider
    participant V as Ticket.model_validate_json
    participant D as Database

    C->>R: POST /api/extractions {text, mode, task}
    R->>S: extract(...)
    S->>D: Insert Run (status=running, redacted_input)
    S->>B: enforce_input_budget(text)
    alt Over budget (>4000 chars or >1000 est. tokens)
        B-->>S: BudgetExceededError
        S->>D: Update Run(budget_rejected) + TraceEvent
        S-->>R: Outcome(budget_rejected)
        R-->>C: HTTP 413 budget_exceeded
    else Within budget
        loop attempt_num = 1..max_attempts (guarded by max_hops)
            loop transient_retries <= transient_max_retries
                S->>P: generate(messages, strict response_format, timeout)
                alt ProviderTransientError
                    S->>D: TraceEvent(transient_retry_backoff)
                    S->>S: sleep(min(base * 2^(r-1) + jitter, max))
                else Timeout / Refusal / Permanent / Exhausted
                    S->>D: Insert Attempt + TraceEvent
                    Note over S: Stop loop and quarantine
                else ProviderResponse
                    Note over S: Exit retry loop
                end
            end
            S->>V: Strict Pydantic JSON validation
            alt Valid Ticket
                S->>D: Attempt(validated) + TraceEvent + Run(succeeded)
                S-->>R: Outcome(succeeded, ticket)
                R-->>C: HTTP 200 ExtractionResponse
            else ValidationError
                S->>D: Attempt + TraceEvent(coercion_rejected or validation_failed)
                S->>S: Append feedback message to messages[]
            end
        end
        S->>D: QuarantineRecord + TraceEvent(run_quarantined) + Run(quarantined)
        S-->>R: Outcome(quarantined, ticket=None)
        R-->>C: HTTP 422 / 504 (no unvalidated output)
    end
```

---

## 4. Application Architecture

### Layer Breakdown
- **Frontend (`frontend/`):** React `18.3.1` + TypeScript `5.6.2` + Vite `5.4.10` single-page dashboard using relative `/api/*` paths. In local dev, [vite.config.ts](../frontend/vite.config.ts) proxies `/api` to `http://localhost:8000`. In Docker, FastAPI serves `frontend/dist` from `/app/static`. On Vercel, `vercel.json` serves `frontend/` via CDN and rewrites `/api/(.*)` to the `backend` service.
- **API Boundary (`backend/app/api/routes.py`, `backend/app/main.py`):** FastAPI app mounted at `/api`, with configurable `CORS_ORIGINS` (default `http://localhost:5173`, `http://127.0.0.1:5173`), idempotent `init_db()` in lifespan, conditional SPA static file serving with `is_relative_to(static_dir)` traversal protection, and explicit `404` for unmatched `/api/*` routes.
- **Model Integration (`backend/app/providers/`):** `ModelProvider` protocol decouples services from vendor SDKs. `FakeProvider` handles deterministic offline scenarios (`happy`, `repair_success`, `coercion_reject`, `exhausted`, `timeout`, `transient_retry`, `fuzz:*`). `OpenAIProvider` wraps the OpenAI Python SDK with strict `response_format`, `temperature=0`, and explicit `timeout`.
- **Tool Dispatcher Clarification:** There is **no tool dispatcher** in this repository. Instead, `ExtractionService` acts as the **structured-output extraction & repair orchestrator**.
- **Domain / Services (`backend/app/services/`):**
  - `ExtractionService`: budget enforcement, transient retry loop with exponential backoff + jitter, strict Pydantic validation, coercion classification, feedback-driven repair loop, hop limit enforcement, trace persistence, redaction, and fail-closed quarantine.
  - `BenchmarkService`: fixed-seed 100-sample noisy corpus generator comparing `max_attempts=1` vs `max_attempts=settings.max_attempts`.
- **Database (`backend/app/db/`, `backend/alembic/`):** SQLAlchemy 2.0 ORM (`5` tables) with Alembic migration `0001_initial_schema.py`.
- **Configuration (`backend/app/core/config.py`):** Frozen `Settings` dataclass plus dynamic `get_settings()` reading environment variables at request time (supports `VERCEL=1` fallback to `sqlite:////tmp/topic9.db`).
- **Logging & Error Handling (`backend/app/core/logging.py`, `routes.py`):** Secret-redacting JSON structured logging (`topic9.extraction` logger), typed provider exception hierarchy mapped to explicit HTTP codes (`413`, `422`, `503`, `504`), and redacted error summaries in DB rows.

### Request & Data Flow
1. User enters incident text, picks `mode` (`mock` or `live`) and `task` scenario, and clicks **Run Extraction** in [App.tsx](../frontend/src/App.tsx).
2. [client.ts](../frontend/src/api/client.ts) sends `POST /api/extractions` with `X-Request-ID` (`crypto.randomUUID()`).
3. FastAPI validates `ExtractionRequest` (rejects empty/whitespace-only text with `422`), selects `FakeProvider` or `OpenAIProvider` (`503` if live credentials missing/placeholder), and calls `ExtractionService.extract()`.
4. `ExtractionService` creates a `runs` row with `safe_preview(text)`, checks `enforce_input_budget()`, loops up to `max_attempts` / `max_hops` calling `provider.generate()`, validates raw JSON via `Ticket.model_validate_json()`, and persists `attempts` and `trace_events` rows at each step.
5. On success, `runs.validated_json` is populated and HTTP `200` returns the validated `Ticket` and attempt summaries. On failure, `runs.validated_json` stays `NULL`, a redacted `quarantine` record is written, and HTTP `422`/`504` returns structured error detail including `run_id`.
6. The frontend fetches `GET /api/runs/{run_id}/trace` (and `GET /api/quarantine` on error or benchmark completion) and renders the validated JSON, attempts, trace timeline, and quarantined failures.

### Important Modules & Files
| Path | Responsibility |
|---|---|
| [backend/app/schemas/ticket.py](../backend/app/schemas/ticket.py) | Single-source-of-truth `Ticket` model, blank-title validator, derived strict JSON Schema |
| [backend/app/schemas/api.py](../backend/app/schemas/api.py) | Request/response DTOs, blank-text validator, `sample_count == 100` constraint |
| [backend/app/core/config.py](../backend/app/core/config.py) | Environment settings & Vercel `/tmp/topic9.db` fallback |
| [backend/app/core/budget.py](../backend/app/core/budget.py) | Input char & estimated-token budget gate |
| [backend/app/core/logging.py](../backend/app/core/logging.py) | Secret regex redaction, `safe_preview()`, structured JSON logging |
| [backend/app/providers/base.py](../backend/app/providers/base.py) | `ModelProvider` protocol, `ProviderResponse`, typed error hierarchy |
| [backend/app/providers/fake_adapter.py](../backend/app/providers/fake_adapter.py) | Deterministic offline provider enforcing strict `response_format` assertion & feedback check |
| [backend/app/providers/openai_adapter.py](../backend/app/providers/openai_adapter.py) | Live OpenAI Chat Completions strict JSON Schema adapter |
| [backend/app/services/extraction.py](../backend/app/services/extraction.py) | Bounded repair loop, backoff retry, coercion classification, trace & quarantine logic |
| [backend/app/services/benchmark.py](../backend/app/services/benchmark.py) | Fixed-seed 100-sample noisy fuzz corpus & baseline-vs-repaired runner |
| [backend/app/db/models.py](../backend/app/db/models.py) | SQLAlchemy 2.0 ORM definitions (`5` tables) |
| [backend/app/db/session.py](../backend/app/db/session.py) | Engine factory, `SessionLocal`, `init_db()`, `get_db()` |
| [backend/app/api/routes.py](../backend/app/api/routes.py) | FastAPI `/api/*` endpoint handlers |
| [backend/app/main.py](../backend/app/main.py) | App assembly, CORS, lifespan DB init, conditional SPA static serving |
| [backend/alembic/versions/0001_initial_schema.py](../backend/alembic/versions/0001_initial_schema.py) | Initial Alembic DDL migration |
| [backend/alembic.ini](../backend/alembic.ini) | Alembic URL & logger configuration (`qualname` fixed) |
| [backend/scripts/run_assessment_checks.py](../backend/scripts/run_assessment_checks.py) | CLI evidence script for Tasks 1–5 & guardrails |
| [backend/tests/test_assessment.py](../backend/tests/test_assessment.py) | 38 automated `pytest` tests |
| [frontend/src/App.tsx](../frontend/src/App.tsx) | React dashboard UI |
| [frontend/src/api/client.ts](../frontend/src/api/client.ts) | Typed API client with `X-Request-ID` |
| [frontend/src/types/api.ts](../frontend/src/types/api.ts) | TypeScript API contracts |
| [Dockerfile](../Dockerfile) | 3-stage non-root production container (`node:22-alpine` + `python:3.12-slim`) |
| [docker-compose.yml](../docker-compose.yml) | PostgreSQL 16 + full-stack `app` service with configurable host ports |
| [.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml) | Single CI/CD pipeline (backend CI, frontend CI, Docker smoke test & GHCR push) |
| [vercel.json](../vercel.json) | Vercel Services config (`frontend` + `backend`) |

---

## 5. Data Model and API

### Database Entities & Relationships
Defined in [models.py](../backend/app/db/models.py) and created by [0001_initial_schema.py](../backend/alembic/versions/0001_initial_schema.py). All foreign keys reference `runs.id` with `ON DELETE CASCADE`.

| Table | Primary Key | Key Columns & Types | Relationships / Constraints |
|---|---|---|---|
| `runs` | `id` (`String(36)`) | `request_id` (idx), `mode`, `task`, `status` (idx), `input_length`, `redacted_input`, `attempt_count`, `hop_count`, `validated_json` (`JSON`, nullable), `error_category`, `error_message` (redacted), `latency_ms`, `prompt_tokens`, `completion_tokens`, `created_at`, `completed_at` | Parent of `attempts`, `trace_events`, `quarantine` |
| `attempts` | `id` (`Integer` auto) | `run_id` (FK, idx), `attempt_number`, `provider`, `model`, `outcome`, `validation_error_summary` (redacted), `retry_reason`, `duration_ms`, `prompt_tokens`, `completion_tokens`, `created_at` | Many-to-one → `runs` |
| `trace_events` | `id` (`Integer` auto) | `run_id` (FK, idx), `timestamp` (UTC), `event_name`, `metadata_json` (`JSON`, redacted) | Many-to-one → `runs` |
| `quarantine` | `id` (`Integer` auto) | `run_id` (FK, idx), `reason`, `redacted_payload` (max 240 chars), `status` (default `"quarantined"`), `created_at` | Many-to-one → `runs` |
| `benchmark_runs` | `id` (`String(36)`) | `seed`, `sample_count`, `baseline_successes`, `repaired_successes`, `baseline_rate`, `repaired_rate`, `duration_ms`, `methodology`, `config_json`, `created_at` | Standalone benchmark history table |

### REST Endpoints
| Method | Route | Purpose | Request Shape | Success Response | Error Responses |
|---|---|---|---|---|---|
| `GET` | `/api/health` | DB connectivity & runtime limits check | — | `200` `{status, database, live_credentials_configured, limits}` | `500` if DB query fails |
| `GET` | `/api/schema` | Return `Ticket` Pydantic & OpenAI strict schemas | — | `200` `{model, strict, pydantic_json_schema, openai_strict_schema, openai_response_format}` | — |
| `POST` | `/api/extractions` | Execute budgeted extraction & repair loop | `{text: str, mode: "mock"\|"live", task: str}` + optional `X-Request-ID` | `200` `ExtractionResponse` (`run_id`, `request_id`, `mode`, `status: "succeeded"`, `result: Ticket`, `attempt_count`, `hop_count`, `latency_ms`, `attempts[]`) | `413` `budget_exceeded`; `422` blank input / repair exhausted / coercion / permanent / step limit; `503` `credentials_missing`; `504` `timeout` |
| `POST` | `/api/benchmarks/fuzz` | Run fixed-seed 100-sample fuzz benchmark | `{seed: int = 42, sample_count: int = 100}` | `200` `BenchmarkResponse` (`benchmark_id`, `seed`, `sample_count`, `baseline_successes`, `repaired_successes`, `baseline_rate`, `repaired_rate`, `duration_ms`, `methodology`, `created_at`) | `422` if `sample_count != 100` |
| `GET` | `/api/runs/{run_id}` | Fetch run details and ordered attempts | Path param `run_id` | `200` Run object + `attempts[]` | `404` `Run not found` |
| `GET` | `/api/runs/{run_id}/trace` | Fetch ordered trace events for a run | Path param `run_id` | `200` `[{timestamp, event_name, metadata}]` | `404` `Run not found` |
| `GET` | `/api/quarantine` | List latest quarantined failures | Query `?limit=50` (capped at `100`) | `200` `[{id, run_id, reason, status, redacted_preview, created_at}]` | — |

---

## 6. Function Calling Implementation (Topic 9 Structured Output Contract)

> **Accuracy Note:** This application does **not** implement OpenAI function calling (`tools`, `tool_calls`, parallel tool execution, or `role: "tool"` messages). Instead, Topic 9 mandates **Structured Outputs** via `response_format: {"type": "json_schema", "strict": true}` validated by strict Pydantic v2.

### Derived `Ticket` JSON Schema (`build_openai_response_format()`)
Captured directly from `scripts/run_assessment_checks.py`:
```json
{
  "type": "json_schema",
  "json_schema": {
    "name": "Ticket",
    "strict": true,
    "schema": {
      "additionalProperties": false,
      "properties": {
        "title": { "type": "string", "minLength": 1, "maxLength": 120, "description": "Short issue title" },
        "severity": { "type": "integer", "minimum": 1, "maximum": 5, "description": "Strict integer severity from 1 (low) to 5 (critical)" },
        "tags": { "type": "array", "items": { "type": "string" }, "maxItems": 10, "description": "Up to 10 concise category tags" }
      },
      "required": ["title", "severity", "tags"],
      "title": "Ticket",
      "type": "object"
    }
  }
}
```
No enum fields exist in `Ticket`. Runtime validation additionally enforces non-blank `title` via `@field_validator("title")`.

### Conversation Message Handling (Repair Loop vs. Tool Messages)
- Initial `messages`:
  1. `{"role": "system", "content": "Extract a Ticket JSON object matching the strict schema. severity must be an integer 1..5, never a string."}`
  2. `{"role": "user", "content": text}`
- On `ValidationError` when `attempt_num < max_attempts`, appends:
  `{"role": "user", "content": f"Validation failed: {summary}. Return valid strict JSON only."}`
- **No** `assistant` tool-call messages or `tool` response messages are appended because this app uses single-object structured output rather than tool calling.

### Fault & Exception Handling Matrix
| Condition | Handling in Code | Result / HTTP Status |
|---|---|---|
| Malformed / truncated JSON | Caught as `ValidationError` (`json_invalid`); fed back into repair loop up to `max_attempts` | Retries, else quarantined (`422`) |
| Silent type coercion (`"5"`, `true`, `4.0`, `4.5`, `null`, `123` title/tag, `"sec"` tags) | Rejected by `ConfigDict(strict=True)` + `StrictInt`/`StrictStr`; classified as `coercion_rejected` (`int_type`, `int_from_float`, `string_type`, `bool_type`, `float_type`, `list_type`) | Logged & retried with feedback, else quarantined (`422`) |
| Extra fields / out-of-range / blank title | Rejected by `extra="forbid"`, `Field(ge=1, le=5)`, `reject_blank_title` | Retried, else quarantined (`422`) |
| Model refusal (`message.refusal`) | Mapped to `ProviderRefusalError` | Fails fast (1 call, no retry), quarantined (`422`) |
| Timeout (`APITimeoutError`) | Mapped to `ProviderTimeoutError` | Fails fast, quarantined (`504`) |
| Transient errors (`429`, connection, `5xx`) | Mapped to `ProviderTransientError` | Retried up to `transient_max_retries=2` with capped exponential backoff + jitter; quarantined if exhausted (`422`) |
| Permanent provider error (`APIError`) | Mapped to `ProviderPermanentError` | Fails fast, quarantined (`422`) |
| Missing/placeholder `OPENAI_API_KEY` | Raises `ProviderCredentialsError` (no mock fallback) | Logged as `provider_credentials_missing`, `failed` (`503`) |
| Parallel calls / unknown tools | **Not applicable** | No tool registry or parallel dispatch exists |

### Preventing Unsafe Returns & Traceback Leakage
- Invalid model output is **never** returned; API error payloads contain only `{error, message, run_id, request_id, attempt_count, hop_count}` with no `result` key and no Python stack traces.
- `runs.validated_json` remains `NULL` unless `Ticket.model_validate_json()` succeeds.
- `summarize_validation_error()` limits summaries to the first 4 compact `loc: type (msg)` strings and passes them through `redact_secrets()`.
- Note: `OpenAIProvider` maps SDK exceptions to `type(exc).__name__` rather than dumping raw HTTP headers or tracebacks.

---

## 7. Reliability, Security, and Observability

### Guardrails Implementation Status
| Guardrail | Configured Default | Enforced Where | Status |
|---|---|---|---|
| **Timeout** | `PER_CALL_TIMEOUT_SECONDS=15.0` | Passed to `provider.generate(..., timeout_seconds=...)` and `OpenAI` `.create(timeout=...)` | **Implemented & Verified** |
| **Retry / Backoff** | `TRANSIENT_MAX_RETRIES=2`, `BACKOFF_BASE_SECONDS=0.25`, `BACKOFF_MAX_SECONDS=2.0`, jitter `0.0–0.1s` | `ExtractionService.extract()` inner loop (`ProviderTransientError` only) | **Implemented & Verified** |
| **Hop / Attempt Limits** | `MAX_ATTEMPTS=3`, `MAX_HOPS=6` | Checked before outer attempt and inner retry iteration | **Implemented & Verified** |
| **Input Budget** | `MAX_INPUT_CHARS=4000`, `MAX_INPUT_TOKENS=1000` | `enforce_input_budget()` before any provider call (`413`) | **Implemented & Verified** |
| **Output Budget (`max_tokens`)** | **Not configured** | `OpenAIProvider.generate()` does not pass `max_tokens` / `max_completion_tokens` to OpenAI | **Missing / Partial** *(documented in Section 12)* |
| **Final-Output Validation** | `Ticket.model_validate_json()` (`strict=True`, `extra="forbid"`) | Before returning `succeeded` or setting `runs.validated_json` | **Implemented & Verified** |
| **Secret Handling & Redaction** | Env-only `OPENAI_API_KEY`; regexes for `sk-[A-Za-z0-9_-]{12,}`, `Authorization: Bearer ...`, `api_key[:=]...` | Applied to structured logs, `runs.redacted_input`, `runs.error_message`, `attempts.validation_error_summary`, `trace_events.metadata_json`, `quarantine.redacted_payload` | **Implemented & Verified** |
| **Auth / Rate Limiting on API** | **Not configured** | Public endpoints have no auth or request throttling | **Missing (assessment demo scope)** |

### Structured Trace Fields & Sanitized Examples
- **Logger output (`topic9.extraction`):** JSON line `{"event": "<event_name>", "run_id": "<uuid>", ...redacted metadata}`.
- **Persisted DB row (`trace_events`):** `id`, `run_id`, `timestamp` (UTC), `event_name`, `metadata_json` (secret-redacted).
- **Emitted event names:** `budget_accepted`, `budget_rejected`, `provider_credentials_missing`, `transient_retry_backoff`, `transient_retry_exhausted`, `provider_timeout`, `provider_permanent_error`, `validation_failed`, `coercion_rejected`, `validation_succeeded`, `step_limit_reached`, `run_quarantined`.
- **Sanitized trace examples:** Full verbatim excerpts for repair loop, coercion rejection, exhausted quarantine, hop limit, budget rejection, timeout, and transient backoff are saved in [EVIDENCE.md](../EVIDENCE.md).

---

## 8. Frontend Experience

Implemented in [App.tsx](../frontend/src/App.tsx) with dark GitHub-style theme ([index.css](../frontend/src/index.css)):
- **Header & Intro:** Summarizes Topic 9 capabilities.
- **Card 1 — Run Extraction & Repair:**
  - `Mode` selector (`Mock (Deterministic)` / `Live (OpenAI Strict JSON)`).
  - `Scenario` selector (disabled in `live` mode): `happy`, `repair_success`, `coercion_reject`, `exhausted`, `timeout`, `transient_retry`.
  - Input `<textarea>` pre-populated with a realistic checkout 502 incident.
  - Action buttons: **Run Extraction** and **Run 100-Input Fuzz Benchmark** (disabled while `loading === true`).
- **Conditional Result Cards:**
  - **Error Alert (`role="alert"`):** Displayed on failure with fail-closed message; fetches trace (if `err.runId` exists) and refreshes quarantine list.
  - **Validated Result:** Badges for `mode` and `latency_ms`, formatted `Ticket` JSON, and `Attempts` summary array.
  - **Structured Trace Events:** Pretty-printed JSON array returned by `/api/runs/{run_id}/trace`.
  - **100-Input Fuzz Benchmark:** Baseline vs repaired counts, percentages, duration in ms, and methodology text.
  - **Quarantined Failures:** Shows total fetched count and pretty-prints up to the latest 10 items.
  - **Derived Strict JSON Schema:** Loaded automatically on mount from `/api/schema`.
- **States note:** There is a `loading` button-disabled state and error alert banner, **no** dedicated skeleton spinner, and **no** explicit empty-state message when `quarantine` is empty (renders `[]`). Errors fetching initial schema/quarantine or follow-up traces are silently caught (`.catch(() => {})`).
- **Screenshots:** **None exist in this repository** (no `.png`/`.jpg`/`.webp` assets are committed).

---

## 9. Setup and Execution

### Prerequisites
- Docker Desktop (for full-stack PostgreSQL Compose or standalone image), **or**
- Python `3.10+` (Docker/CI/Vercel pin `3.12`; local verification used `3.13.15`) and Node.js `18+` (Docker/CI use `22`; local verification used `24.13.0`).

### Environment Variables (names only — no secret values)
`DATABASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `MAX_ATTEMPTS`, `MAX_HOPS`, `PER_CALL_TIMEOUT_SECONDS`, `MAX_INPUT_CHARS`, `MAX_INPUT_TOKENS`, `TRANSIENT_MAX_RETRIES`, `BACKOFF_BASE_SECONDS`, `BACKOFF_MAX_SECONDS`, `BENCHMARK_SAMPLE_COUNT`, `BENCHMARK_SEED`, `CORS_ORIGINS`, `STATIC_DIR`, `PORT`, `APP_PORT`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `VERCEL` (auto-set by Vercel). Template: [.env.example](../.env.example).

### Supported Commands

**Docker Compose (PostgreSQL 16 + full-stack app):**
```powershell
docker compose up -d --build
# Use custom ports if 8000 / 5432 are occupied (as used locally in this session):
$env:APP_PORT = "8009"; $env:POSTGRES_PORT = "5449"; docker compose up -d --build
docker compose logs -f app
docker compose down
```

**Standalone Docker (SQLite `/app/data/topic9.db`):**
```powershell
docker build -t topic9-json-assessment:local .
docker run --rm -p 8000:8000 topic9-json-assessment:local
```

**Local Development (Mock Mode — no API key required):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
$env:DATABASE_URL = "sqlite:///./topic9_local.db"
$env:PYTHONPATH = "."
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
```powershell
cd frontend
npm ci
npm run dev      # http://localhost:5173 (proxies /api -> :8000)
npm run build    # tsc && vite build -> frontend/dist/
```
*(Bash helper: `./run_local.sh` starts Docker Compose Postgres, runs `alembic upgrade head`, starts `uvicorn`, and starts Vite.)*

**Running Against Real OpenAI Provider (Live Mode):**
Set `OPENAI_API_KEY` in the shell environment or `.env` (never commit `.env`), restart the server/container, and send `mode="live"` in the UI or API. *(Not executed in this environment because no key was present.)*

**Tests & CLI Evidence Script (Mock Mode):**
```powershell
cd backend
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m pytest -v tests/test_assessment.py
.\.venv\Scripts\python.exe scripts/run_assessment_checks.py
```

---

## 10. Testing and Verification

### Test File Inventory
- [backend/tests/test_assessment.py](../backend/tests/test_assessment.py): **38 automated `pytest` tests** covering:
  - **Task 1 (4):** valid & derived schema, extra/out-of-range rejection, blank title & length/item bounds, `GET /api/schema`.
  - **Task 2 (6):** strict `response_format`, live missing key (`503`), placeholder key (`503`), mocked `OpenAIProvider` contract & token usage, refusal/timeout/rate-limit/connection/permanent error mapping, empty key rejection.
  - **Task 3 (4):** 3-attempt repair success, exact `"Validation failed: ..."` feedback appended to `messages`, exhausted quarantine (`422`, `validated_json=None`, `step_limit_reached`, `run_quarantined`), `404` on unknown `run_id`.
  - **Task 4 (11):** `"5"` string rejection, 7 parametrized strict-coercion cases (`true`, `4.0`, `4.5`, `null`, int title, int tag, `"sec"` tags), coercion logging & repair, `FakeProvider` feedback guard, `list_type` logged as `coercion_rejected`.
  - **Task 5 (3):** 100-sample benchmark, fixed-seed reproducibility (`42 == 42`, `42 != 7`), `POST /api/benchmarks/fuzz` `200` and invalid `sample_count=50` → `422`.
  - **Guardrails, Health & Config (10):** `max_hops` cap (`step_limit_reached`), timeout, transient retry exact backoff `[0.2, 0.4]`, transient retry exhaustion, permanent/refusal fail-fast (1 call), budget `413`, blank input `422`, secret redaction across `Run`/`Attempt`/`QuarantineRecord`/`TraceEvent`, `GET /api/health`, and `VERCEL=1` `/tmp/topic9.db` fallback.
- **Function-calling-specific test gaps (N/A to Topic 9):** no tests exist for parallel tool calls, unknown tools, or tool-call message pairing because those features are not implemented.

### Automated Results vs. Manual / Live Checks

**Automated Tests Actually Run:**
- `python -m pytest -v tests/test_assessment.py` → **`38 passed in 20.50s`** (0 failed, 0 skipped). Full verbatim output: [EVIDENCE.md](../EVIDENCE.md).
- `python scripts/run_assessment_checks.py` → **Exit `0`** (all task + guardrail traces + fuzz distribution). Full output: [EVIDENCE.md](../EVIDENCE.md).
- `alembic upgrade head → downgrade base → upgrade head` (SQLite locally; PostgreSQL 16 in GitHub Actions) → **Passed**.
- `npm run build` (`tsc && vite build`) → **Passed** (`1.09s` local; `9s`–`12s` in GitHub CI).
- Secret-hygiene regex scan (`sk-[A-Za-z0-9_-]{12,}`) → **Passed** (`No credential literals (sk-...) found in source.`).
- GitHub Actions `CI/CD Pipeline` ([run 52574195492](https://github.com/pavan2002-veeraveni/json-Validation-/actions/runs/52574195492), commit `6e70a68`) → **Passed** (`Frontend 9s`, `Backend 40s`, `Docker Build + Smoke Test + GHCR Push 52s`).

**Manual / Live Environment Checks Actually Run:**
- Local Docker build (`topic9-json-assessment:local`) → **Passed** (`378,809,223` bytes; non-root `appuser`; PID 1 `uvicorn`; QA smoke test passed).
- Local Docker Compose (`APP_PORT=8009`, `POSTGRES_PORT=5449`) → **Passed** (`topic9_postgres` `healthy`; Alembic ran `PostgresqlImpl` `0001_initial_schema`; `/api/health` `200 ok`; `/` `200`).
- Local SPA/traversal script → **Passed** (`/`, `/some/spa/route`, unknown `/api/*` → `404`, `/../../backend/app/main.py` blocked).
- Live Vercel production (`https://json-validation-ten.vercel.app`) → **13/13 HTTP checks passed** (`happy`, `repair_success`, `coercion_reject`, `exhausted`, `timeout`, `transient_retry`, `budget_exceeded`, blank `422`, live missing key `503`, fuzz benchmark, trace fetch, quarantine list, SPA deep link).

**Unrun Checks:**
- Live OpenAI API extraction (externally blocked: no `OPENAI_API_KEY`).
- Visual browser UI click-through with screenshots (no screenshots captured).

---

## 11. Results and Evidence

### Measured Values (All Observed — Zero Estimates)
| Measurement | Environment | Observed Value | Evidence Link |
|---|---|---|---|
| Automated `pytest` suite | Local Windows (`Python 3.13.15`) | `38 passed in 20.50s` | [EVIDENCE.md](../EVIDENCE.md) |
| Task 3 repair loop (`repair_success`) | Local CLI | `succeeded`, `3` attempts, `3` hops, `21.24 ms` | [EVIDENCE.md](../EVIDENCE.md) |
| Task 4 coercion reject (`coercion_reject`) | Local CLI | `succeeded`, `2` attempts, `2` hops, `severity=5` | [EVIDENCE.md](../EVIDENCE.md) |
| 100-input fuzz benchmark (`seed=42`) | Local CLI | Baseline `49/100 (49.0%)` → Repaired `96/100 (96.0%)` (**`+47.0 pp`**), `2,701.04 ms` | [EVIDENCE.md](../EVIDENCE.md) |
| 100-input fuzz benchmark (`seed=42`) | Docker container | Baseline `49/100 (49.0%)` → Repaired `96/100 (96.0%)` (**`+47.0 pp`**), `3,246.75 ms` | [docs/06-test-results-and-evidence.md](./06-test-results-and-evidence.md) |
| 100-input fuzz benchmark (`seed=42`) | Live Vercel (`iad1`) | Baseline `49/100 (49.0%)` → Repaired `96/100 (96.0%)` (**`+47.0 pp`**), `735.7 ms` | Live check (Section 10) |
| Fuzz fault distribution (`seed=42`, `n=100`) | Local CLI | `clean=49`, `string_severity=16`, `truncated_json=15`, `extra_field=13`, `unrecoverable=4`, `out_of_range=3` | [EVIDENCE.md](../EVIDENCE.md) |
| Frontend Vite bundle | Local & Vercel | `index.html` `0.42 kB`, CSS `0.84 kB`, JS `147.51 kB` (`47.51 kB` gzip) | Local build & Vercel log |
| Production Docker image size | Local Docker | `378,809,223` bytes (~361 MiB) | `docker image inspect` |
| GitHub Actions CI/CD (`6e70a68`) | `ubuntu-latest` | Frontend `9s`, Backend `40s`, Docker/GHCR `52s` | [Run 52574195492](https://github.com/pavan2002-veeraveni/json-Validation-/actions/runs/52574195492) |
| Vercel runtime errors (post-deploy 1h) | Vercel (`prj_8hIyjl7L12Lffm33pMwfgQAVFfLZ`) | `0` errors | Vercel `get_runtime_errors` |

**Metrics NOT collected (not estimated):** live OpenAI API token usage/cost, live OpenAI p50/p95 latency, load/concurrency throughput, and browser Core Web Vitals.

---

## 12. Limitations and Improvements

Ordered by importance:
1. **No persistent database attached on Vercel (High):** Serverless deploys without `DATABASE_URL` use ephemeral `/tmp/topic9.db`, so runs, traces, quarantine records, and benchmark history reset across cold starts and instances. *Fix:* Provision PostgreSQL (e.g., Neon via Vercel Marketplace) and configure `DATABASE_URL`.
2. **No live OpenAI end-to-end verification (High):** Real OpenAI API calls were not run without `OPENAI_API_KEY`; additionally, some OpenAI model snapshots reject JSON Schema constraint keywords (`minLength`, `maxLength`, `minimum`, `maximum`, `maxItems`) under `strict: true` — this could not be checked live. *Fix:* Run a live smoke test with an env-supplied `OPENAI_API_KEY` and adjust schema keyword stripping if required by the target model snapshot.
3. **No output-token limit (`max_completion_tokens` / `max_tokens`) (Medium):** Input budget is strictly enforced, but `OpenAIProvider.generate()` does not bound model output tokens. *Fix:* Add `MAX_OUTPUT_TOKENS` to `Settings` and forward it to `chat.completions.create()`.
4. **Backend dependencies use `>=` ranges instead of exact pins (Medium):** [backend/requirements.txt](../backend/requirements.txt) allows floating upgrades across builds, unlike `frontend/package-lock.json`. *Fix:* Generate a locked `requirements.lock` / pinned `requirements.txt` or use `uv.lock`.
5. **No authentication or rate limiting (Medium):** Public Vercel/API endpoints allow anyone to trigger `POST /api/benchmarks/fuzz` (200 DB writes per call) or `mode="live"` calls if `OPENAI_API_KEY` is set. *Fix:* Add API key / auth middleware and rate limiting before exposing live credentials publicly.
6. **GitHub Actions Node 20 deprecation warnings (Low):** `actions/checkout@v4`, `actions/setup-node@v4`, `actions/setup-python@v5`, and Docker actions run with runner warnings forcing Node 24. *Fix:* Upgrade action major versions when verified compatible.
7. **Frontend polish & error visibility (Low):** `App.tsx` swallows trace/quarantine/schema fetch errors silently, lacks a dedicated empty state for quarantine, and does not display per-fault benchmark breakdowns. *Fix:* Surface fetch errors, return `fault_breakdown` from `/api/benchmarks/fuzz`, and add Playwright UI tests + screenshots.
8. **Dual schema initialization (Low):** `init_db()` runs `create_all()` on startup alongside Alembic migrations. *Fix:* Rely solely on Alembic migrations in production mode (`RUN_CREATE_ALL=false`).
9. **Optional Stretch Task & Demo Video (Low):** No Topic 1 agent loop or recorded Loom/YouTube walkthrough exists in this repo.

---

## 13. Reflection

Building and verifying this Topic 9 application reinforced a practical lesson: forcing JSON output at the API boundary is necessary, not sufficient. Even with OpenAI's `strict: true` contract, production systems still face truncated payloads, transient upstream failures, silent coercion bugs, hanging requests, and leaked error strings. Centering the entire stack on a single Pydantic v2 `Ticket` model with `strict=True` and `extra="forbid"` prevented schema drift between validation and `GET /api/schema`, while the `ModelProvider` protocol enabled deterministic offline testing, a reproducible 100-input fuzz harness, and fast CI runs without risking credentials.

The most valuable engineering moments came from real verification rather than code review alone. Running Alembic locally exposed a missing `qualname` configuration in `backend/alembic.ini` that would have broken container startup and CI migrations. Testing Windows cleanup revealed unclosed SQLAlchemy engines causing `WinError 32` file locks. Strict QA inspection caught two subtle security and correctness defects: database-persisted error summaries bypassing `redact_secrets()`, and `list_type` / `int_from_float` rejections missing from `coercion_rejected` classification. Even GitHub's CI parser caught disallowed `${{ env.* }}` expressions inside service and job definitions, and checking OCI naming rules caught the trailing hyphen in the repository name before GHCR publishing failed.

On the frontend and cloud side, using relative `/api/*` paths let the same React bundle work seamlessly behind Vite's dev proxy, inside a single non-root Docker container served by FastAPI, and under Vercel Services. Looking ahead, the clearest gaps are operational rather than conceptual: attaching persistent PostgreSQL on Vercel, running a live OpenAI validation pass (including verifying strict-schema keyword compatibility), pinning Python dependencies exactly, setting an output-token cap, and adding authentication/rate limiting before enabling live API keys publicly.

---

## 14. Submission Checklist

| Deliverable | Status | Notes |
|---|---|---|
| Source code (backend + frontend + Docker + CI/CD) | [x] Verified | Committed and pushed to GitHub (`6e70a68`) |
| Exact pinned dependencies | [~] Partial | `frontend/package-lock.json` exact-locked; `backend/requirements.txt` uses `>=` ranges |
| Automated tests (`pytest`) | [x] Verified | 38/38 passing (`backend/tests/test_assessment.py`) |
| Sanitized traces & CLI outputs | [x] Verified | Saved verbatim in [EVIDENCE.md](../EVIDENCE.md) |
| README evidence & documentation suite | [x] Verified | [README.md](../README.md) + [docs/](./README.md) (8 Markdown files including this document) |
| Public GitHub repository | [x] Verified | https://github.com/pavan2002-veeraveni/json-Validation- |
| Green GitHub Actions CI/CD pipeline | [x] Verified | Run [52574195492](https://github.com/pavan2002-veeraveni/json-Validation-/actions/runs/52574195492) (backend, frontend, Docker, GHCR) |
| Live deployed application (Vercel) | [x] Verified | https://json-validation-ten.vercel.app (13/13 checks passed) |
| UI screenshots in repository | [ ] Pending | None committed |
| Loom / YouTube demo video | [ ] Pending | Not created or linked |
| Live OpenAI API run evidence | [ ] Externally blocked | No `OPENAI_API_KEY` configured |
| Stretch Task (Topic 1 agent loop) | [ ] N/A / Not implemented | No Topic 1 agent loop in repository |

---

## 15. Assessor-Facing Summary

- **What works:** All 5 Topic 9 core tasks (schema-first Pydantic `Ticket`, strict JSON Schema contract, 3-attempt feedback repair loop, strict silent-coercion rejection & logging, and 100-input reproducible fuzz benchmark) and all 6 required guardrails (step/hop limit, timeout, capped exponential backoff retry, input char/token budget, fail-closed quarantine, env-only secret handling + DB/log redaction). The full-stack app runs locally via Docker Compose (`:8009`/`:5449` with PostgreSQL 16), in standalone Docker (`appuser`, PID 1 `uvicorn`), and live on Vercel (`https://json-validation-ten.vercel.app`).
- **What was verified:** `38/38` automated `pytest` tests (`20.50s`), `scripts/run_assessment_checks.py` (fuzz `49/100 → 96/100`, `+47.0 pp`), Alembic reversibility (`SQLite` & `PostgreSQL 16`), frontend `tsc && vite build`, secret-hygiene scan (`0` hits), Docker build & live container smoke test, GitHub Actions CI/CD (`52574195492`, green), GHCR image publish, and `13/13` live Vercel endpoint checks (`0` runtime errors).
- **What remains incomplete / external:** Live OpenAI API verification (no key configured), exact Python dependency lockfile, `max_completion_tokens` output cap, durable PostgreSQL on Vercel (currently ephemeral `/tmp/topic9.db`), API authentication/rate limiting, UI screenshots, demo video, and the optional Topic 1 stretch task. Function-calling-specific features (tool dispatch loop, parallel tool calls, unknown tool handling) are **not applicable** because this repository implements Topic 9 Structured Outputs.
