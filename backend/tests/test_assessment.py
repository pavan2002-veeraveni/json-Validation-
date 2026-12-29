import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import openai
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.logging import redact_secrets
from app.db.models import Attempt, Base, QuarantineRecord, Run, TraceEvent
from app.db.session import get_db
from app.main import app
from app.providers.base import (
    ProviderCredentialsError,
    ProviderPermanentError,
    ProviderRefusalError,
    ProviderResponse,
    ProviderTimeoutError,
    ProviderTransientError,
)
from app.providers.fake_adapter import FakeProvider
from app.providers.openai_adapter import OpenAIProvider
from app.schemas.ticket import Ticket, build_openai_response_format, get_openai_strict_schema
from app.services.benchmark import BenchmarkService, generate_noisy_samples
from app.services.extraction import ExtractionService


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ==============================================================================
# Task 1: Schema first (single source of truth, derived JSON Schema)
# ==============================================================================
def test_task1_schema_first_valid_and_derived():
    t = Ticket.model_validate_json('{"title": "Checkout 502", "severity": 4, "tags": ["payments"]}')
    assert t.severity == 4
    schema = get_openai_strict_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"title", "severity", "tags"}
    assert schema["properties"] == Ticket.model_json_schema()["properties"]


def test_task1_schema_rejects_extra_field_and_out_of_range():
    with pytest.raises(ValidationError):
        Ticket.model_validate_json('{"title": "Bad", "severity": 9, "tags": []}')
    with pytest.raises(ValidationError):
        Ticket.model_validate_json('{"title": "Bad", "severity": 0, "tags": []}')
    with pytest.raises(ValidationError):
        Ticket.model_validate_json('{"title": "Bad", "severity": 3, "tags": [], "extra": 1}')


def test_task1_schema_rejects_blank_title_and_boundary_violations():
    with pytest.raises(ValidationError):
        Ticket.model_validate_json('{"title": "   ", "severity": 3, "tags": []}')
    with pytest.raises(ValidationError):
        Ticket.model_validate_json('{"title": "", "severity": 3, "tags": []}')
    with pytest.raises(ValidationError):
        Ticket.model_validate_json(json.dumps({"title": "X" * 121, "severity": 3, "tags": []}))
    with pytest.raises(ValidationError):
        Ticket.model_validate_json(json.dumps({"title": "Too many tags", "severity": 3, "tags": [f"t{i}" for i in range(11)]}))


def test_task1_schema_endpoint(client):
    resp = client.get("/api/schema")
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "Ticket"
    assert body["strict"] is True
    assert body["openai_strict_schema"]["additionalProperties"] is False
    assert body["openai_response_format"]["json_schema"]["strict"] is True


# ==============================================================================
# Task 2: Structured output (response_format json_schema + strict: true)
# ==============================================================================
def test_task2_openai_strict_response_format():
    rf = build_openai_response_format()
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["name"] == "Ticket"
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"]["additionalProperties"] is False


def test_task2_live_mode_fails_without_credentials(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    resp = client.post("/api/extractions", json={"text": "Login broken", "mode": "live", "task": "happy"})
    assert resp.status_code == 503
    assert resp.json()["detail"]["error"] == "credentials_missing"


def test_task2_live_mode_rejects_placeholder_key(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "your_openai_api_key_here")
    resp = client.post("/api/extractions", json={"text": "Login broken", "mode": "live", "task": "happy"})
    assert resp.status_code == 503
    assert resp.json()["detail"]["error"] == "credentials_missing"


def test_task2_openai_provider_forwards_strict_contract_and_usage(monkeypatch):
    provider = OpenAIProvider(api_key="test-placeholder-value-only", model="gpt-4o-mini")
    mock_completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"title":"OK","severity":2,"tags":["api"]}', refusal=None))],
        usage=SimpleNamespace(prompt_tokens=50, completion_tokens=15),
    )
    mock_create = MagicMock(return_value=mock_completion)
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create)))

    rf = build_openai_response_format()
    msgs = [{"role": "user", "content": "API slow"}]
    resp = provider.generate(messages=msgs, response_format=rf, timeout_seconds=7.5)

    mock_create.assert_called_once_with(
        model="gpt-4o-mini",
        temperature=0,
        response_format=rf,
        messages=msgs,
        timeout=7.5,
    )
    assert resp.provider == "openai"
    assert resp.prompt_tokens == 50
    assert resp.completion_tokens == 15
    assert resp.response_format_used["json_schema"]["strict"] is True


def test_task2_openai_provider_maps_refusal_timeout_transient_and_permanent():
    provider = OpenAIProvider(api_key="test-placeholder-value-only", model="gpt-4o-mini")
    rf = build_openai_response_format()
    msgs = [{"role": "user", "content": "test"}]

    refusal_completion = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=None, refusal="Cannot comply"))],
        usage=None,
    )
    provider._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=MagicMock(return_value=refusal_completion))))
    with pytest.raises(ProviderRefusalError):
        provider.generate(msgs, rf, timeout_seconds=5.0)

    mock_req = MagicMock()
    provider._client.chat.completions.create = MagicMock(side_effect=openai.APITimeoutError(request=mock_req))
    with pytest.raises(ProviderTimeoutError):
        provider.generate(msgs, rf, timeout_seconds=5.0)

    mock_resp = MagicMock(status_code=429, headers={})
    provider._client.chat.completions.create = MagicMock(side_effect=openai.RateLimitError("rate limited", response=mock_resp, body=None))
    with pytest.raises(ProviderTransientError):
        provider.generate(msgs, rf, timeout_seconds=5.0)

    provider._client.chat.completions.create = MagicMock(side_effect=openai.APIConnectionError(request=mock_req))
    with pytest.raises(ProviderTransientError):
        provider.generate(msgs, rf, timeout_seconds=5.0)

    provider._client.chat.completions.create = MagicMock(side_effect=openai.APIError("bad request", request=mock_req, body=None))
    with pytest.raises(ProviderPermanentError):
        provider.generate(msgs, rf, timeout_seconds=5.0)


def test_task2_openai_provider_rejects_empty_key():
    with pytest.raises(ProviderCredentialsError):
        OpenAIProvider(api_key="")


# ==============================================================================
# Task 3: Repair loop (feed error back, retry up to 3 times, fail closed)
# ==============================================================================
def test_task3_repair_loop_succeeds_after_validation_errors(db_session):
    svc = ExtractionService(settings=Settings(max_attempts=3), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, FakeProvider(), "Payment timeout on checkout", mode="mock", task="repair_success")
    assert outcome.status == "succeeded"
    assert outcome.attempt_count == 3
    assert outcome.ticket is not None
    assert outcome.ticket.severity == 4


def test_task3_repair_loop_feeds_validation_error_back_to_provider(db_session):
    seen_messages: list[list[dict[str, str]]] = []

    class CapturingProvider:
        name = "capturing"
        model = "test-model"

        def generate(self, messages, response_format, timeout_seconds, attempt_number=1, scenario="happy"):
            seen_messages.append(list(messages))
            if attempt_number == 1:
                raw = '{"title": "Broken", "severity": 9, "tags": []}'
            else:
                raw = '{"title": "Fixed", "severity": 3, "tags": ["ok"]}'
            return ProviderResponse(raw_content=raw, provider=self.name, model=self.model)

    svc = ExtractionService(settings=Settings(max_attempts=3), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, CapturingProvider(), "Broken severity test", mode="mock")
    assert outcome.status == "succeeded"
    assert outcome.attempt_count == 2
    assert len(seen_messages) == 2
    assert any("Validation failed:" in m["content"] and "severity" in m["content"] for m in seen_messages[1])


def test_task3_repair_exhausted_quarantines_and_never_returns_unvalidated(client):
    resp = client.post("/api/extractions", json={"text": "Always invalid", "mode": "mock", "task": "exhausted"})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["attempt_count"] == 3
    assert "result" not in resp.json()

    run_resp = client.get(f"/api/runs/{detail['run_id']}")
    assert run_resp.status_code == 200
    assert run_resp.json()["status"] == "quarantined"
    assert run_resp.json()["validated_json"] is None

    trace_resp = client.get(f"/api/runs/{detail['run_id']}/trace")
    assert trace_resp.status_code == 200
    event_names = [e["event_name"] for e in trace_resp.json()]
    assert "step_limit_reached" in event_names
    assert "run_quarantined" in event_names

    q_resp = client.get("/api/quarantine")
    assert q_resp.status_code == 200
    assert any(item["run_id"] == detail["run_id"] for item in q_resp.json())


def test_task3_run_and_trace_return_404_for_unknown_run(client):
    assert client.get("/api/runs/non-existent-id").status_code == 404
    assert client.get("/api/runs/non-existent-id/trace").status_code == 404


# ==============================================================================
# Task 4: Strict type coercion rejection ("5" vs 5, bool, float, list_type)
# ==============================================================================
def test_task4_rejects_string_severity_coercion():
    with pytest.raises(ValidationError) as exc_info:
        Ticket.model_validate_json('{"title": "Coercion test", "severity": "5", "tags": ["sec"]}')
    assert any(e["type"] == "int_type" for e in exc_info.value.errors())


@pytest.mark.parametrize(
    "payload,expected_error_type",
    [
        ('{"title": "Bool sev", "severity": true, "tags": []}', "int_type"),
        ('{"title": "Float int sev", "severity": 4.0, "tags": []}', "int_type"),
        ('{"title": "Float frac sev", "severity": 4.5, "tags": []}', "int_type"),
        ('{"title": "Null sev", "severity": null, "tags": []}', "int_type"),
        ('{"title": 123, "severity": 3, "tags": []}', "string_type"),
        ('{"title": "Int tag", "severity": 3, "tags": [123]}', "string_type"),
        ('{"title": "Str tags", "severity": 3, "tags": "sec"}', "list_type"),
    ],
)
def test_task4_rejects_all_silent_type_coercions(payload, expected_error_type):
    with pytest.raises(ValidationError) as exc_info:
        Ticket.model_validate_json(payload)
    assert any(e["type"] == expected_error_type for e in exc_info.value.errors())


def test_task4_coercion_rejected_logged_and_repaired(db_session):
    svc = ExtractionService(settings=Settings(max_attempts=3), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, FakeProvider(), "DB outage", mode="mock", task="coercion_reject")
    assert outcome.status == "succeeded"
    assert outcome.attempt_count == 2
    assert outcome.ticket is not None
    assert outcome.ticket.severity == 5
    events = db_session.scalars(select(TraceEvent).where(TraceEvent.run_id == outcome.run_id)).all()
    assert any(e.event_name == "coercion_rejected" for e in events)


def test_task4_coercion_fake_provider_does_not_repair_without_feedback():
    provider = FakeProvider()
    rf = build_openai_response_format()
    # Even on attempt 2, without feedback in messages, FakeProvider must still emit string "5"
    resp = provider.generate(
        messages=[{"role": "user", "content": "DB outage"}],
        response_format=rf,
        timeout_seconds=5.0,
        attempt_number=2,
        scenario="coercion_reject",
    )
    assert json.loads(resp.raw_content)["severity"] == "5"


def test_task4_list_type_coercion_logged_as_coercion_rejected(db_session):
    class BadListProvider:
        name = "bad-list"
        model = "test-model"

        def generate(self, messages, response_format, timeout_seconds, attempt_number=1, scenario="happy"):
            if attempt_number == 1:
                return ProviderResponse(raw_content='{"title":"List","severity":3,"tags":"not-a-list"}', provider=self.name, model=self.model)
            return ProviderResponse(raw_content='{"title":"List","severity":3,"tags":["fixed"]}', provider=self.name, model=self.model)

    svc = ExtractionService(settings=Settings(max_attempts=3), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, BadListProvider(), "List coercion test", mode="mock")
    assert outcome.status == "succeeded"
    events = db_session.scalars(select(TraceEvent).where(TraceEvent.run_id == outcome.run_id)).all()
    assert any(e.event_name == "coercion_rejected" for e in events)


# ==============================================================================
# Task 5: 100-input reproducible fuzz benchmark
# ==============================================================================
def test_task5_fuzz_benchmark_100_samples(db_session):
    bench = BenchmarkService(settings=Settings(max_attempts=3))
    rec = bench.run_fuzz_benchmark(db_session, seed=42, sample_count=100)
    assert rec.sample_count == 100
    assert 0 <= rec.baseline_successes <= 100
    assert rec.repaired_successes > rec.baseline_successes
    assert rec.repaired_rate > rec.baseline_rate
    assert rec.duration_ms > 0


def test_task5_fuzz_benchmark_reproducible_same_seed(db_session):
    assert generate_noisy_samples(seed=42, count=100) == generate_noisy_samples(seed=42, count=100)
    assert generate_noisy_samples(seed=42, count=100) != generate_noisy_samples(seed=7, count=100)
    bench = BenchmarkService(settings=Settings(max_attempts=3))
    r1 = bench.run_fuzz_benchmark(db_session, seed=42, sample_count=100)
    r2 = bench.run_fuzz_benchmark(db_session, seed=42, sample_count=100)
    assert r1.baseline_successes == r2.baseline_successes
    assert r1.repaired_successes == r2.repaired_successes


def test_task5_fuzz_benchmark_api_success_and_invalid_count(client):
    ok_resp = client.post("/api/benchmarks/fuzz", json={"seed": 42, "sample_count": 100})
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert body["sample_count"] == 100
    assert body["repaired_successes"] > body["baseline_successes"]

    bad_resp = client.post("/api/benchmarks/fuzz", json={"seed": 42, "sample_count": 50})
    assert bad_resp.status_code == 422


# ==============================================================================
# Guardrails: step limit, timeout, backoff retry, budget, quarantine, secrets
# ==============================================================================
def test_guardrail_step_limit_enforced_by_max_hops(db_session):
    svc = ExtractionService(settings=Settings(max_attempts=5, max_hops=2), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, FakeProvider(), "Loop cap test", mode="mock", task="exhausted")
    assert outcome.status == "quarantined"
    assert outcome.error_category == "step_limit_reached"
    assert outcome.hop_count == 2
    events = db_session.scalars(select(TraceEvent).where(TraceEvent.run_id == outcome.run_id)).all()
    assert any(e.event_name == "step_limit_reached" for e in events)


def test_guardrail_timeout_is_typed_and_logged(db_session):
    svc = ExtractionService(settings=Settings(per_call_timeout_seconds=1.5), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, FakeProvider(), "Slow upstream", mode="mock", task="timeout")
    assert outcome.status == "quarantined"
    assert outcome.error_category == "timeout"
    events = db_session.scalars(select(TraceEvent).where(TraceEvent.run_id == outcome.run_id)).all()
    assert any(e.event_name == "provider_timeout" for e in events)


def test_guardrail_transient_retry_with_exponential_backoff(db_session):
    sleeps: list[float] = []
    svc = ExtractionService(
        settings=Settings(transient_max_retries=2, backoff_base_seconds=0.2, backoff_max_seconds=2.0),
        sleep_fn=lambda d: sleeps.append(d),
        jitter_fn=lambda: 0.0,
    )
    outcome = svc.extract(db_session, FakeProvider(), "Flaky network", mode="mock", task="transient_retry")
    assert outcome.status == "succeeded"
    assert sleeps == [0.2, 0.4]


def test_guardrail_transient_retry_exhausted_quarantines(db_session):
    class AlwaysTransientProvider:
        name = "always-transient"
        model = "test-model"

        def generate(self, messages, response_format, timeout_seconds, attempt_number=1, scenario="happy"):
            raise ProviderTransientError("Simulated 503 outage")

    sleeps: list[float] = []
    svc = ExtractionService(
        settings=Settings(transient_max_retries=2, backoff_base_seconds=0.1, backoff_max_seconds=1.0),
        sleep_fn=lambda d: sleeps.append(d),
        jitter_fn=lambda: 0.0,
    )
    outcome = svc.extract(db_session, AlwaysTransientProvider(), "Downstream outage", mode="mock")
    assert outcome.status == "quarantined"
    assert outcome.error_category == "transient_error"
    assert outcome.hop_count == 3
    assert sleeps == [0.1, 0.2]
    events = db_session.scalars(select(TraceEvent).where(TraceEvent.run_id == outcome.run_id)).all()
    assert any(e.event_name == "transient_retry_exhausted" for e in events)


def test_guardrail_permanent_error_fails_fast_without_retry(db_session):
    calls = 0

    class RefusalProvider:
        name = "refusal"
        model = "test-model"

        def generate(self, messages, response_format, timeout_seconds, attempt_number=1, scenario="happy"):
            nonlocal calls
            calls += 1
            raise ProviderRefusalError("Policy refusal")

    svc = ExtractionService(settings=Settings(max_attempts=3, transient_max_retries=2), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, RefusalProvider(), "Unsafe prompt", mode="mock")
    assert outcome.status == "quarantined"
    assert outcome.error_category == "provider_permanent_error"
    assert calls == 1


def test_guardrail_budget_rejection(client):
    oversized = "A" * 5000
    resp = client.post("/api/extractions", json={"text": oversized, "mode": "mock", "task": "happy"})
    assert resp.status_code == 413
    assert resp.json()["detail"]["error"] == "budget_exceeded"


def test_guardrail_blank_input_rejected(client):
    resp = client.post("/api/extractions", json={"text": "    ", "mode": "mock", "task": "happy"})
    assert resp.status_code == 422


def test_guardrail_secret_redaction_in_db_and_logs(db_session):
    fake_token = "sk-" + "AbCdEf1234567890"
    assert fake_token not in redact_secrets(f"leaked {fake_token}")
    assert "[REDACTED]" in redact_secrets("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload")
    assert "[REDACTED]" in redact_secrets("OPENAI_API_KEY=secretvalue123")

    class LeakyProvider:
        name = "leaky"
        model = "test-model"

        def generate(self, messages, response_format, timeout_seconds, attempt_number=1, scenario="happy"):
            raise ProviderPermanentError(f"Upstream auth failed with {fake_token}")

    svc = ExtractionService(settings=Settings(max_attempts=2), sleep_fn=lambda _: None)
    outcome = svc.extract(db_session, LeakyProvider(), f"Check key {fake_token}", mode="mock")
    assert outcome.status == "quarantined"

    run = db_session.get(Run, outcome.run_id)
    assert fake_token not in run.redacted_input
    assert fake_token not in (run.error_message or "")

    attempts = db_session.scalars(select(Attempt).where(Attempt.run_id == outcome.run_id)).all()
    for a in attempts:
        assert fake_token not in (a.validation_error_summary or "")

    quarantine = db_session.scalars(select(QuarantineRecord).where(QuarantineRecord.run_id == outcome.run_id)).first()
    assert quarantine is not None
    assert fake_token not in quarantine.redacted_payload

    traces = db_session.scalars(select(TraceEvent).where(TraceEvent.run_id == outcome.run_id)).all()
    for ev in traces:
        assert fake_token not in json.dumps(ev.metadata_json)


def test_api_health_endpoint(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["limits"]["max_attempts"] >= 1
    assert body["limits"]["max_hops"] >= 1


def test_config_vercel_database_url_fallback(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    assert get_settings().database_url == "sqlite:///./topic9_local.db"

    monkeypatch.setenv("VERCEL", "1")
    assert get_settings().database_url == "sqlite:////tmp/topic9.db"

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost:5432/db")
    assert get_settings().database_url == "postgresql+psycopg://u:p@localhost:5432/db"
