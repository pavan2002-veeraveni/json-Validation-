# 03 — Implementation Guide

This guide walks through how each Topic 9 task and guardrail is implemented in code.

## Task 1 — Schema First (`backend/app/schemas/ticket.py`)

`Ticket` is the **single source of truth** for both validation and JSON Schema generation:

- Uses `model_config = ConfigDict(strict=True, extra="forbid")`:
  - Rejects unknown fields (`extra="forbid"`).
  - Disables silent coercion (`strict=True` + `StrictStr` / `StrictInt`).
- Field constraints:
  - `title: StrictStr` — `min_length=1`, `max_length=120`, plus `@field_validator("title")` rejecting blank/whitespace-only values without mutating input.
  - `severity: StrictInt` — `ge=1`, `le=5`.
  - `tags: list[StrictStr]` — `max_length=10`.
- `get_openai_strict_schema()` calls `Ticket.model_json_schema()` directly, enforces `additionalProperties = False`, and marks every property key in `required` (never duplicating field definitions by hand).

## Task 2 — Structured Output (`backend/app/providers/openai_adapter.py`)

- `build_openai_response_format()` wraps the derived schema in OpenAI's strict contract:
  ```json
  {
    "type": "json_schema",
    "json_schema": {
      "name": "Ticket",
      "strict": true,
      "schema": { ... }
    }
  }
  ```
- `OpenAIProvider.__init__()` rejects missing or placeholder (`your_openai_api_key_here`) API keys by raising `ProviderCredentialsError` (API returns HTTP `503`, no silent fallback to mock).
- `OpenAIProvider.generate()` calls `client.chat.completions.create(model=..., temperature=0, response_format=..., messages=..., timeout=timeout_seconds)` and maps:
  - `message.refusal` → `ProviderRefusalError`
  - `openai.APITimeoutError` → `ProviderTimeoutError`
  - `RateLimitError` / `APIConnectionError` / `InternalServerError` → `ProviderTransientError`
  - Other `openai.APIError` → `ProviderPermanentError`
- Captures `usage.prompt_tokens` and `usage.completion_tokens`.

## Task 3 — Bounded Repair Loop (`backend/app/services/extraction.py`)

- Iterates `attempt_num` from `1` to `max_attempts` (default `3`), additionally bounded by `hops < max_hops` (default `6`).
- On `ValidationError`:
  1. Formats compact error summary (`loc: type (msg)` up to 4 errors).
  2. Logs `Attempt` row and `TraceEvent` (`validation_failed` or `coercion_rejected`).
  3. Appends feedback to `messages`:
     ```python
     {"role": "user", "content": f"Validation failed: {summary}. Return valid strict JSON only."}
     ```
  4. On final attempt exhaustion, emits `step_limit_reached`.
- If all attempts fail (or a non-retryable provider failure occurs), **fails closed**:
  - Leaves `runs.validated_json = None`.
  - Persists a redacted `QuarantineRecord`.
  - Emits `run_quarantined`.
  - Returns `ticket=None` (API responds with HTTP `422` or `504` and **never** includes a `result` field).

## Task 4 — Strict Type-Coercion Rejection

- Pydantic v2 strict mode rejects all implicit coercions:
  - `"5"` → `int_type`
  - `true` (`bool`) → `int_type`
  - `4.0` / `4.5` (`float`) → `int_type`
  - `null` → `int_type`
  - `123` for `title` or tag item → `string_type`
  - `"sec"` for `tags` → `list_type`
- `summarize_validation_error()` classifies `{"int_type", "int_from_float", "string_type", "bool_type", "float_type", "list_type"}` as `coercion_rejected = True`.
- `ExtractionService` records the attempt outcome and trace event explicitly as `coercion_rejected`.
- `FakeProvider` (`coercion_reject` scenario) genuinely checks that `messages` contains `"Validation failed:"` and `"severity"` before emitting integer `5` on retry—proving feedback drives repair.

## Task 5 — Reproducible 100-Input Fuzz Benchmark (`backend/app/services/benchmark.py`)

- `FAULT_WEIGHTS` generates noisy cases from 5 realistic ticket templates:
  - `clean` (45%), `string_severity` (20%), `truncated_json` (15%), `extra_field` (10%), `out_of_range` (5%), `unrecoverable` (5%).
- `generate_noisy_samples(seed, count=100)` uses an isolated `random.Random(seed)` instance for deterministic reproducibility.
- Evaluates the **exact same 100 inputs** twice:
  - **Baseline**: `max_attempts_override=1` (single-pass strict validation).
  - **Repaired**: `max_attempts_override=settings.max_attempts` (default `3`).
- Stores counts, rates, duration (ms), methodology string, and config JSON in `benchmark_runs`.

## Input Budget, Logging & Redaction

- **Budget Gate (`backend/app/core/budget.py`)**: checks `len(text) <= max_chars` and `estimate_tokens(text) <= max_tokens` (`max(1, math.ceil(len(text) / 4))`). Blank/whitespace-only inputs are rejected earlier by `ExtractionRequest.reject_blank_text` (`422`).
- **Secret Redaction (`backend/app/core/logging.py`)**: regex patterns redact OpenAI keys (`sk-[A-Za-z0-9_-]{12,}`), bearer tokens, and `api_key=...` assignments before writing to structured logs, `runs`, `attempts`, `trace_events`, or `quarantine`.
- **Safe Preview**: strips newlines, redacts secrets, and truncates long payloads with `...[truncated]`.

## Database & Migrations

- `backend/alembic/env.py` reads `DATABASE_URL` from the environment when present, falling back to `backend/alembic.ini`.
- `backend/alembic.ini` defines `qualname = sqlalchemy.engine` and `qualname = alembic` so Python's `logging.config.fileConfig()` initializes cleanly.
- `backend/app/db/session.py` sets `check_same_thread=False` only for SQLite URLs.
- FastAPI lifespan runs idempotent `init_db()`, while Docker startup runs `alembic upgrade head` prior to launching `uvicorn`.

## Production SPA Serving (`backend/app/main.py`)

When `STATIC_DIR` (default `/app/static`) contains `index.html`:
- Mounts `/assets` via FastAPI `StaticFiles`.
- Registers a catch-all `GET /{full_path:path}` handler (after `/api` router):
  - Explicit `404` for any unmatched `api` or `api/*` path.
  - Serves existing files inside `static_dir` only after `candidate.resolve().is_relative_to(static_dir)` (prevents directory traversal).
  - Falls back to `index.html` for client-side SPA routes.
