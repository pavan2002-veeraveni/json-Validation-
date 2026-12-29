# 05 — Testing Strategy & Test Matrix

## Test Layers

1. **Automated Unit, Contract, API & Guardrail Suite (`backend/tests/test_assessment.py`)** — 38 `pytest` cases using isolated per-test SQLite databases, FastAPI `TestClient`, `FakeProvider`, and mocked OpenAI SDK responses. No live credentials required.
2. **CLI Assessment & Guardrail Harness (`backend/scripts/run_assessment_checks.py`)** — end-to-end execution printing Tasks 1–5 outputs, structured trace events, quarantine records, and the 100-input fuzz fault distribution table.
3. **Database Migration Reversibility** — `alembic upgrade head → downgrade base → upgrade head` (SQLite locally, PostgreSQL 16 in CI) plus startup migration against PostgreSQL 16 in Docker Compose.
4. **Frontend Build & Type Verification** — `tsc` strict mode + `vite build`.
5. **Container Build & Live Smoke Test** — multi-stage Docker build verifying non-root `appuser`, PID 1 `uvicorn`, startup migration, `/api/health`, `/api/schema`, mock extraction, coercion repair, blank-input `422`, exhausted quarantine `422`, 100-sample fuzz benchmark, SPA `/`, and path-traversal guard.
6. **Secret Hygiene Scan** — regex scan confirming zero `sk-[A-Za-z0-9_-]{12,}` literals across `backend/app`, `backend/scripts`, `backend/tests`, and `frontend/src`.

## Automated Test Matrix (38 `pytest` Cases)

### Task 1 — Schema First (4 tests)
| Test Case | Type | Assertion |
|---|---|---|
| `test_task1_schema_first_valid_and_derived` | Positive | Valid JSON parses into `Ticket`; derived schema sets `additionalProperties=False`, `required`, and matches `Ticket.model_json_schema()["properties"]`. |
| `test_task1_schema_rejects_extra_field_and_out_of_range` | Negative | Rejects `severity=9`, `severity=0`, and unexpected `extra` field. |
| `test_task1_schema_rejects_blank_title_and_boundary_violations` | Boundary | Rejects `"   "`, `""`, `len(title)=121`, and `11` tags. |
| `test_task1_schema_endpoint` | API | `GET /api/schema` returns `200`, `model="Ticket"`, `strict=True`, `additionalProperties=False`. |

### Task 2 — Structured Output (6 tests)
| Test Case | Type | Assertion |
|---|---|---|
| `test_task2_openai_strict_response_format` | Positive | `build_openai_response_format()` emits `type="json_schema"`, `name="Ticket"`, `strict=True`, `additionalProperties=False`. |
| `test_task2_live_mode_fails_without_credentials` | Negative / API | Returns HTTP `503` (`credentials_missing`) when `OPENAI_API_KEY` is unset. |
| `test_task2_live_mode_rejects_placeholder_key` | Negative / API | Returns HTTP `503` when `OPENAI_API_KEY` is placeholder `your_openai_api_key_here`. |
| `test_task2_openai_provider_forwards_strict_contract_and_usage` | Contract | Mocks OpenAI SDK and asserts exact `model`, `temperature=0`, `response_format`, `messages`, `timeout`, and token usage capture. |
| `test_task2_openai_provider_maps_refusal_timeout_transient_and_permanent` | Error Mapping | Verifies `refusal`, `APITimeoutError`, `RateLimitError`, `APIConnectionError`, and `APIError` map to typed provider exceptions. |
| `test_task2_openai_provider_rejects_empty_key` | Negative | Empty API key raises `ProviderCredentialsError`. |

### Task 3 — Repair Loop (4 tests)
| Test Case | Type | Assertion |
|---|---|---|
| `test_task3_repair_loop_succeeds_after_validation_errors` | Positive | Recovers on attempt 3 after truncated JSON (attempt 1) and out-of-range severity (attempt 2). |
| `test_task3_repair_loop_feeds_validation_error_back_to_provider` | Contract | Captures `messages` sent on attempt 2 and confirms `"Validation failed:"` + `"severity"` error feedback is appended. |
| `test_task3_repair_exhausted_quarantines_and_never_returns_unvalidated` | Negative / API | Returns HTTP `422` without `result`, persists `validated_json=None`, logs `step_limit_reached` + `run_quarantined`, inserts `quarantine` row. |
| `test_task3_run_and_trace_return_404_for_unknown_run` | Negative / API | Unknown `run_id` returns `404` on `/api/runs/{id}` and `/api/runs/{id}/trace`. |

### Task 4 — Strict Type-Coercion Rejection (11 tests)
| Test Case | Type | Assertion |
|---|---|---|
| `test_task4_rejects_string_severity_coercion` | Negative | Rejects `"5"` for `severity` with `int_type`. |
| `test_task4_rejects_all_silent_type_coercions` (7 parametrized cases) | Negative | Rejects `true` (`int_type`), `4.0` (`int_type`), `4.5` (`int_type`), `null` (`int_type`), `123` title (`string_type`), `[123]` tag (`string_type`), `"sec"` tags (`list_type`). |
| `test_task4_coercion_rejected_logged_and_repaired` | Positive | Logs `coercion_rejected` trace event on attempt 1 and repairs to integer `5` on attempt 2. |
| `test_task4_coercion_fake_provider_does_not_repair_without_feedback` | Negative | Confirms `FakeProvider` refuses to emit repaired integer `5` when feedback message is absent. |
| `test_task4_list_type_coercion_logged_as_coercion_rejected` | Positive | Verifies `list_type` rejection (`"tags": "not-a-list"`) is classified and logged as `coercion_rejected`. |

### Task 5 — 100-Input Fuzz Benchmark (3 tests)
| Test Case | Type | Assertion |
|---|---|---|
| `test_task5_fuzz_benchmark_100_samples` | Positive | Runs 100 samples (`seed=42`); verifies `repaired_successes > baseline_successes`, `repaired_rate > baseline_rate`, `duration_ms > 0`. |
| `test_task5_fuzz_benchmark_reproducible_same_seed` | Determinism | Same seed yields identical corpus and counts; different seeds yield distinct corpora. |
| `test_task5_fuzz_benchmark_api_success_and_invalid_count` | API | `sample_count=100` returns `200`; `sample_count=50` returns `422`. |

### Guardrails, Health & Config (10 tests)
| Test Case | Guardrail | Assertion |
|---|---|---|
| `test_guardrail_step_limit_enforced_by_max_hops` | Step limit | `max_hops=2` caps `max_attempts=5`, emits `step_limit_reached`, quarantines. |
| `test_guardrail_timeout_is_typed_and_logged` | Timeout | Emits `provider_timeout` and quarantines with `error_category="timeout"`. |
| `test_guardrail_transient_retry_with_exponential_backoff` | Retry / Backoff | Recovers after 2 transient errors with exact delays `[0.2, 0.4]` (zero jitter). |
| `test_guardrail_transient_retry_exhausted_quarantines` | Retry cap | Stops after 2 retries (`hops=3`), emits `transient_retry_exhausted`, quarantines. |
| `test_guardrail_permanent_error_fails_fast_without_retry` | Fail-fast | Refusal stops after 1 call with no retries and quarantines. |
| `test_guardrail_budget_rejection` | Token budget | 5,000-char input returns HTTP `413` (`budget_exceeded`). |
| `test_guardrail_blank_input_rejected` | Input validation | Whitespace-only `"    "` returns HTTP `422`. |
| `test_guardrail_secret_redaction_in_db_and_logs` | Secret hygiene | Redacts `sk-...`, `Bearer ...`, `api_key=...` across `Run`, `Attempt`, `QuarantineRecord`, and `TraceEvent`. |
| `test_api_health_endpoint` | Observability | `GET /api/health` returns `200`, `status="ok"`, `database="connected"`, and runtime limits. |
| `test_config_vercel_database_url_fallback` | Deployment config | Verifies local default, `VERCEL=1` `/tmp/topic9.db` fallback, and explicit `DATABASE_URL` precedence. |

## Out-of-Scope / Environmental Notes
- **Live OpenAI API execution** is not executed in offline CI/local environments without `OPENAI_API_KEY`. The SDK contract is verified via mocked unit tests.
- **Stretch Task (Topic 1 agent loop)** is not applicable because no Topic 1 agent loop exists in this repository.
