# Topic 9 — Captured Execution Evidence

> **Note on Live Mode:** Live OpenAI API calls were **not run** in this offline environment (no `OPENAI_API_KEY` present). `OpenAIProvider` contract behavior (strict `response_format`, `temperature=0`, `timeout`, usage tracking, refusal, timeout, rate limit, connection error, and permanent error mapping) is verified with mocked SDK unit tests. All functional, repair, coercion, guardrail, and 100-input fuzz benchmark outputs below are real executions against the deterministic `FakeProvider` and isolated SQLite database.

## 1. Automated Test Suite (`pytest -v tests/test_assessment.py`)

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\chinn\Downloads\topic9-json-assessment\topic9-json-assessment\backend\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\chinn\Downloads\topic9-json-assessment\topic9-json-assessment\backend
plugins: anyio-4.16.0
collecting ... collected 38 items

tests/test_assessment.py::test_task1_schema_first_valid_and_derived PASSED [  2%]
tests/test_assessment.py::test_task1_schema_rejects_extra_field_and_out_of_range PASSED [  5%]
tests/test_assessment.py::test_task1_schema_rejects_blank_title_and_boundary_violations PASSED [  7%]
tests/test_assessment.py::test_task1_schema_endpoint PASSED              [ 10%]
tests/test_assessment.py::test_task2_openai_strict_response_format PASSED [ 13%]
tests/test_assessment.py::test_task2_live_mode_fails_without_credentials PASSED [ 15%]
tests/test_assessment.py::test_task2_live_mode_rejects_placeholder_key PASSED [ 18%]
tests/test_assessment.py::test_task2_openai_provider_forwards_strict_contract_and_usage PASSED [ 21%]
tests/test_assessment.py::test_task2_openai_provider_maps_refusal_timeout_transient_and_permanent PASSED [ 23%]
tests/test_assessment.py::test_task2_openai_provider_rejects_empty_key PASSED [ 26%]
tests/test_assessment.py::test_task3_repair_loop_succeeds_after_validation_errors PASSED [ 28%]
tests/test_assessment.py::test_task3_repair_loop_feeds_validation_error_back_to_provider PASSED [ 31%]
tests/test_assessment.py::test_task3_repair_exhausted_quarantines_and_never_returns_unvalidated PASSED [ 34%]
tests/test_assessment.py::test_task3_run_and_trace_return_404_for_unknown_run PASSED [ 36%]
tests/test_assessment.py::test_task4_rejects_string_severity_coercion PASSED [ 39%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": "Bool sev", "severity": true, "tags": []}-int_type] PASSED [ 42%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": "Float int sev", "severity": 4.0, "tags": []}-int_type] PASSED [ 44%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": "Float frac sev", "severity": 4.5, "tags": []}-int_type] PASSED [ 47%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": "Null sev", "severity": null, "tags": []}-int_type] PASSED [ 50%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": 123, "severity": 3, "tags": []}-string_type] PASSED [ 52%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": "Int tag", "severity": 3, "tags": [123]}-string_type] PASSED [ 55%]
tests/test_assessment.py::test_task4_rejects_all_silent_type_coercions[{"title": "Str tags", "severity": 3, "tags": "sec"}-list_type] PASSED [ 57%]
tests/test_assessment.py::test_task4_coercion_rejected_logged_and_repaired PASSED [ 60%]
tests/test_assessment.py::test_task4_coercion_fake_provider_does_not_repair_without_feedback PASSED [ 63%]
tests/test_assessment.py::test_task4_list_type_coercion_logged_as_coercion_rejected PASSED [ 65%]
tests/test_assessment.py::test_task5_fuzz_benchmark_100_samples PASSED   [ 68%]
tests/test_assessment.py::test_task5_fuzz_benchmark_reproducible_same_seed PASSED [ 71%]
tests/test_assessment.py::test_task5_fuzz_benchmark_api_success_and_invalid_count PASSED [ 73%]
tests/test_assessment.py::test_guardrail_step_limit_enforced_by_max_hops PASSED [ 76%]
tests/test_assessment.py::test_guardrail_timeout_is_typed_and_logged PASSED [ 78%]
tests/test_assessment.py::test_guardrail_transient_retry_with_exponential_backoff PASSED [ 81%]
tests/test_assessment.py::test_guardrail_transient_retry_exhausted_quarantines PASSED [ 84%]
tests/test_assessment.py::test_guardrail_permanent_error_fails_fast_without_retry PASSED [ 86%]
tests/test_assessment.py::test_guardrail_budget_rejection PASSED         [ 89%]
tests/test_assessment.py::test_guardrail_blank_input_rejected PASSED     [ 92%]
tests/test_assessment.py::test_guardrail_secret_redaction_in_db_and_logs PASSED [ 94%]
tests/test_assessment.py::test_api_health_endpoint PASSED                [ 97%]
tests/test_assessment.py::test_config_vercel_database_url_fallback PASSED [100%]

============================= 38 passed in 20.50s =============================
```

## 2. Tasks 1–5 & Guardrails CLI Output (`python scripts/run_assessment_checks.py`)

```text
=== TASK 1 & 2: Derived OpenAI Strict JSON Schema ===
{
  "type": "json_schema",
  "json_schema": {
    "name": "Ticket",
    "strict": true,
    "schema": {
      "additionalProperties": false,
      "description": "Single source of truth for structured ticket extraction.\n\nStrict mode prevents silent type coercions such as accepting \"5\" for severity.",
      "properties": {
        "title": {
          "description": "Short issue title",
          "maxLength": 120,
          "minLength": 1,
          "title": "Title",
          "type": "string"
        },
        "severity": {
          "description": "Strict integer severity from 1 (low) to 5 (critical)",
          "maximum": 5,
          "minimum": 1,
          "title": "Severity",
          "type": "integer"
        },
        "tags": {
          "description": "Up to 10 concise category tags",
          "items": {
            "type": "string"
          },
          "maxItems": 10,
          "title": "Tags",
          "type": "array"
        }
      },
      "required": [
        "title",
        "severity",
        "tags"
      ],
      "title": "Ticket",
      "type": "object"
    }
  }
}

=== TASK 3: Repair Loop Trace (3 attempts) ===
status=succeeded attempts=3 hops=3 latency_ms=21.24 result={'title': 'Checkout 502 on mobile', 'severity': 4, 'tags': ['repaired', 'attempt-3']}
  trace: budget_accepted -> {'char_count': 22, 'estimated_tokens': 6, 'max_tokens': 1000}
  trace: validation_failed -> {'attempt': 1, 'summary': 'root: json_invalid (Invalid JSON: EOF while parsing an object at line 1 column 52)', 'coercion_rejected': False}
  trace: validation_failed -> {'attempt': 2, 'summary': 'severity: less_than_equal (Input should be less than or equal to 5)', 'coercion_rejected': False}
  trace: validation_succeeded -> {'attempt': 3, 'provider': 'fake-deterministic', 'model': 'fake-strict-json-v1'}

=== TASK 4: Strict Coercion Rejection ('5' vs 5) ===
status=succeeded attempts=2 hops=2 result={'title': 'Database failover alert', 'severity': 5, 'tags': ['coercion', 'repaired']}
  trace: budget_accepted -> {'char_count': 23, 'estimated_tokens': 6, 'max_tokens': 1000}
  trace: coercion_rejected -> {'attempt': 1, 'summary': 'severity: int_type (Input should be a valid integer)', 'coercion_rejected': True}
  trace: validation_succeeded -> {'attempt': 2, 'provider': 'fake-deterministic', 'model': 'fake-strict-json-v1'}

=== GUARDRAIL: Step Limit, Exhausted Repair & Quarantine ===
status=quarantined error=coercion_rejected attempts=3 hops=3 ticket=None
  trace: budget_accepted -> {'char_count': 20, 'estimated_tokens': 5, 'max_tokens': 1000}
  trace: coercion_rejected -> {'attempt': 1, 'summary': 'severity: int_type (Input should be a valid integer)', 'coercion_rejected': True}
  trace: coercion_rejected -> {'attempt': 2, 'summary': 'severity: int_type (Input should be a valid integer)', 'coercion_rejected': True}
  trace: coercion_rejected -> {'attempt': 3, 'summary': 'severity: int_type (Input should be a valid integer)', 'coercion_rejected': True}
  trace: step_limit_reached -> {'max_attempts': 3, 'hops': 3}
  trace: run_quarantined -> {'reason': 'coercion_rejected', 'attempts': 3, 'hops': 3}
  quarantine: status=quarantined reason=coercion_rejected redacted_payload={"title": "Unrepairable payload", "severity": "5", "tags": ["unrepairable"]}

=== GUARDRAIL: Hard Hop Limit (max_hops=2) ===
status=quarantined error=step_limit_reached attempts=2 hops=2
  trace: budget_accepted -> {'char_count': 15, 'estimated_tokens': 4, 'max_tokens': 1000}
  trace: coercion_rejected -> {'attempt': 1, 'summary': 'severity: int_type (Input should be a valid integer)', 'coercion_rejected': True}
  trace: coercion_rejected -> {'attempt': 2, 'summary': 'severity: int_type (Input should be a valid integer)', 'coercion_rejected': True}
  trace: step_limit_reached -> {'max_hops': 2, 'hops': 2}
  trace: run_quarantined -> {'reason': 'step_limit_reached', 'attempts': 2, 'hops': 2}

=== GUARDRAIL: Token/Char Budget Rejection ===
status=budget_rejected error=budget_exceeded msg=Input exceeds budget: 5000 chars / ~1250 tokens (limits: 4000 chars / 1000 tokens).
  trace: budget_rejected -> {'char_count': 5000, 'estimated_tokens': 1250, 'max_tokens': 1000}

=== GUARDRAIL: Timeout ===
status=quarantined error=timeout
  trace: budget_accepted -> {'char_count': 9, 'estimated_tokens': 3, 'max_tokens': 1000}
  trace: provider_timeout -> {'attempt': 1, 'timeout_seconds': 15.0}
  trace: run_quarantined -> {'reason': 'timeout', 'attempts': 1, 'hops': 1}

=== GUARDRAIL: Transient Error Exponential Backoff Retry ===
status=succeeded hops=3
  trace: budget_accepted -> {'char_count': 13, 'estimated_tokens': 4, 'max_tokens': 1000}
  trace: transient_retry_backoff -> {'attempt': 1, 'retry': 1, 'delay_seconds': 0.2, 'reason': 'Simulated 429/503 transient failure #1'}
  trace: transient_retry_backoff -> {'attempt': 1, 'retry': 2, 'delay_seconds': 0.4, 'reason': 'Simulated 429/503 transient failure #2'}
  trace: validation_succeeded -> {'attempt': 1, 'provider': 'fake-deterministic', 'model': 'fake-strict-json-v1'}

=== TASK 5: 100-Input Reproducible Fuzz Benchmark (seed=42) ===
seed=42 samples=100 baseline=49/100 (49.0%) repaired=96/100 (96.0%) gain=+47.0pp duration_ms=2701.04
  fault distribution (n=100):
    clean              count=49
    string_severity    count=16
    truncated_json     count=15
    extra_field        count=13
    unrecoverable      count=4
    out_of_range       count=3
```

## 3. Secret Hygiene Check

```text
No credential literals (sk-...) found in source.
```

## 4. Stretch Task Note

The optional bonus Stretch Task ("Wire your json outputs implementation into the agent loop from Topic 1") is not applicable because no Topic 1 agent loop exists in this repository.
