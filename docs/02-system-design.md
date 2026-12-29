# 02 — System Design

## 1. High-Level Architecture

In production (single Docker image), FastAPI serves both the REST API (`/api/*`) and the compiled React SPA (`/` and client routes). In local development, Vite serves the frontend on `:5173` and proxies `/api` requests to FastAPI on `:8000`.

```mermaid
flowchart LR
    User["User / Browser / API Client"]
    UI["React + TypeScript SPA\n(Vite build in /app/static)"]
    API["FastAPI Application\n(uvicorn PID 1, appuser)"]
    Budget["Input Budget Gate\n(chars + est. tokens)"]
    Service["ExtractionService\n(repair loop, backoff, quarantine)"]
    Bench["BenchmarkService\n(100-sample fixed-seed fuzz)"]
    Schema["Pydantic Ticket\n(strict=True, extra=forbid)"]
    Fake["FakeProvider\n(deterministic offline)"]
    OpenAI["OpenAIProvider\n(strict JSON Schema)"]
    DB[("PostgreSQL 16 / SQLite\nvia SQLAlchemy + Alembic")]

    User --> UI
    User --> API
    UI --> API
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

## 2. Extraction & Bounded Repair Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant R as FastAPI Route
    participant S as ExtractionService
    participant B as Budget Gate
    participant P as ModelProvider
    participant V as Ticket.model_validate_json
    participant D as Database

    C->>R: POST /api/extractions {text, mode, task}
    R->>S: extract(...)
    S->>D: Insert Run (status=running, redacted_input)
    S->>B: enforce_input_budget(text)
    alt Over budget
        B-->>S: BudgetExceededError
        S->>D: Update Run (budget_rejected) + TraceEvent
        S-->>R: ExtractionOutcome(budget_rejected)
        R-->>C: HTTP 413 budget_exceeded
    else Within budget
        loop attempt_num = 1..max_attempts (guarded by max_hops)
            loop transient retries <= transient_max_retries
                S->>P: generate(messages, strict response_format, timeout)
                alt Transient error (429 / connection / 5xx)
                    S->>D: TraceEvent(transient_retry_backoff)
                    S->>S: sleep(min(base * 2^(r-1) + jitter, max))
                else Timeout / Permanent / Refusal
                    S->>D: Attempt + TraceEvent
                    Note over S: Stop loop & quarantine
                else ProviderResponse returned
                    Note over S: Exit retry loop
                end
            end
            S->>V: Validate raw JSON strictly
            alt Valid Ticket
                S->>D: Attempt(validated), TraceEvent(validation_succeeded), Run(succeeded)
                S-->>R: ExtractionOutcome(succeeded, ticket)
                R-->>C: HTTP 200 ExtractionResponse
            else ValidationError
                S->>D: Attempt + TraceEvent(coercion_rejected or validation_failed)
                S->>S: Append "Validation failed: <summary>. Return valid strict JSON only."
            end
        end
        S->>D: QuarantineRecord + TraceEvent(run_quarantined) + Run(quarantined)
        S-->>R: ExtractionOutcome(quarantined, ticket=None)
        R-->>C: HTTP 422 / 504 (NO unvalidated output returned)
    end
```

## 3. Run Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> running: Create Run record
    running --> budget_rejected: Char or token limit exceeded (HTTP 413)
    running --> failed: Live mode missing/placeholder API key (HTTP 503)
    running --> succeeded: Strict Ticket validation passed (HTTP 200)
    running --> quarantined: Repair exhausted / max_hops / timeout / permanent / transient exhausted
    budget_rejected --> [*]
    failed --> [*]
    succeeded --> [*]
    quarantined --> [*]
```

## 4. Database Schema (ER Diagram)

Managed by SQLAlchemy 2.0 (`backend/app/db/models.py`) and Alembic migration `0001_initial_schema.py`. All child tables cascade on delete from `runs.id`.

```mermaid
erDiagram
    runs ||--o{ attempts : "has"
    runs ||--o{ trace_events : "logs"
    runs ||--o{ quarantine : "creates"

    runs {
        string id PK "UUID (36)"
        string request_id "Indexed (64)"
        string mode "mock | live"
        string task "Scenario label"
        string status "Indexed lifecycle state"
        int input_length
        text redacted_input
        int attempt_count
        int hop_count
        json validated_json "Nullable; null when failed/quarantined"
        string error_category "Nullable"
        text error_message "Redacted, nullable"
        float latency_ms
        int prompt_tokens "Nullable"
        int completion_tokens "Nullable"
        datetime created_at "UTC timezone-aware"
        datetime completed_at "UTC, nullable"
    }

    attempts {
        int id PK "Autoincrement"
        string run_id FK
        int attempt_number
        string provider
        string model
        string outcome "validated | coercion_rejected | validation_failed | timeout | transient_exhausted | permanent_error"
        text validation_error_summary "Redacted, nullable"
        string retry_reason "Nullable"
        float duration_ms
        int prompt_tokens "Nullable"
        int completion_tokens "Nullable"
        datetime created_at
    }

    trace_events {
        int id PK "Autoincrement"
        string run_id FK
        datetime timestamp
        string event_name
        json metadata_json "Secret-redacted"
    }

    quarantine {
        int id PK "Autoincrement"
        string run_id FK
        string reason
        text redacted_payload "Secret-redacted, max 240 chars"
        string status "quarantined"
        datetime created_at
    }

    benchmark_runs {
        string id PK "UUID (36)"
        int seed
        int sample_count
        int baseline_successes
        int repaired_successes
        float baseline_rate
        float repaired_rate
        float duration_ms
        text methodology
        json config_json
        datetime created_at
    }
```

## 5. REST API Contract

| Method | Path | Request Body / Params | Success Response | Error Responses |
|---|---|---|---|---|
| `GET` | `/api/health` | — | `200` `{status, database, live_credentials_configured, limits}` | `500` if DB unreachable |
| `GET` | `/api/schema` | — | `200` `{model, strict, pydantic_json_schema, openai_strict_schema, openai_response_format}` | — |
| `POST` | `/api/extractions` | `{text, mode: "mock"|"live", task}` + optional `X-Request-ID` | `200` `ExtractionResponse` (includes validated `result` + `attempts`) | `413` budget exceeded, `422` validation/blank input/quarantined, `503` missing live credentials, `504` timeout |
| `POST` | `/api/benchmarks/fuzz` | `{seed: int, sample_count: 100}` | `200` `BenchmarkResponse` | `422` if `sample_count != 100` |
| `GET` | `/api/runs/{run_id}` | `run_id` path param | `200` Run record + ordered `attempts` | `404` if not found |
| `GET` | `/api/runs/{run_id}/trace` | `run_id` path param | `200` Ordered list of `TraceEventOut` | `404` if not found |
| `GET` | `/api/quarantine` | `?limit=50` (capped at `100`) | `200` Latest `QuarantineOut` items | — |

## 6. Guardrails & Security Design

| Control | Implementation | Behavior |
|---|---|---|
| **Step / Hop Limit** | `MAX_ATTEMPTS=3`, `MAX_HOPS=6` | Hard caps both repair iterations and total provider calls; emits `step_limit_reached`. |
| **Per-Call Timeout** | `PER_CALL_TIMEOUT_SECONDS=15.0` | Passed directly into provider; emits `provider_timeout` and returns HTTP `504`. |
| **Transient Retry + Backoff** | `TRANSIENT_MAX_RETRIES=2`, `base=0.25s`, `max=2.0s` + jitter | Retries only `ProviderTransientError` (`429`, connection, `5xx`); emits `transient_retry_backoff` or `transient_retry_exhausted`. |
| **Input / Token Budget** | `MAX_INPUT_CHARS=4000`, `MAX_INPUT_TOKENS=1000` | Rejects oversized requests before any model call; emits `budget_rejected` (HTTP `413`). |
| **Fail-Closed Validation** | `Ticket.model_validate_json()` with `strict=True` | Never returns unvalidated model JSON; exhausted/failed payloads go to `quarantine`. |
| **Secret Hygiene & Redaction** | Env-only `OPENAI_API_KEY`; `redact_secrets()` | Blocks `sk-...`, `Bearer ...`, and `api_key=...` across structured logs, `runs.redacted_input`, `runs.error_message`, `attempts.validation_error_summary`, `trace_events.metadata_json`, and `quarantine.redacted_payload`. |
| **Container & SPA Hardening** | Non-root `appuser` (UID `10001`), path-traversal guard | Resolves requested static paths and verifies `candidate.is_relative_to(static_dir)`; returns explicit `404` for unknown `/api/*` paths. |

## 7. Deployment & CI/CD Topology

- **Single Multi-Stage Container (`Dockerfile`)**:
  - `node:22-alpine` builds `frontend/dist`.
  - `python:3.12-slim` builds `/opt/venv` from `backend/requirements.txt`.
  - Final `python:3.12-slim` image copies `/opt/venv`, backend runtime files, and `/frontend/dist` → `/app/static`, runs as `appuser`, executes `alembic upgrade head && exec uvicorn ...` as PID 1, and includes a built-in Python `HEALTHCHECK`.
- **Docker Compose (`docker-compose.yml`)**: orchestrates `postgres:16-alpine` (with healthcheck + `pgdata` volume) and `app` (waiting on `service_healthy`). Host ports are configurable via `APP_PORT` and `POSTGRES_PORT`.
- **CI/CD (`.github/workflows/ci-cd.yml`)**: single pipeline with 3 jobs — `backend-ci` (PostgreSQL service, secret scan, Alembic up/down/up, `pytest`, `run_assessment_checks.py`), `frontend-ci` (`npm ci` + `tsc && vite build`), and `docker-ci-cd` (Buildx build, live container smoke test, GHCR publish on `main`, optional `DEPLOY_WEBHOOK_URL` hook).
