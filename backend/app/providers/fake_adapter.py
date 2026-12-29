import json
from typing import Any
from app.providers.base import (
    ProviderResponse,
    ProviderTimeoutError,
    ProviderTransientError,
)


class FakeProvider:
    """Deterministic fake provider for offline testing, demos, and 100-input fuzzing."""
    name = "fake-deterministic"
    model = "fake-strict-json-v1"

    def __init__(self) -> None:
        self._transient_calls: dict[str, int] = {}

    def generate(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
        timeout_seconds: float,
        attempt_number: int = 1,
        scenario: str = "happy",
    ) -> ProviderResponse:
        user_text = next((m["content"] for m in messages if m["role"] == "user"), "")
        title_snippet = (user_text.strip()[:48] or "General issue").replace('"', "'")

        # Validate that caller actually requested strict JSON schema
        assert response_format.get("type") == "json_schema"
        assert response_format.get("json_schema", {}).get("strict") is True

        if scenario == "timeout":
            raise ProviderTimeoutError(f"Simulated timeout after {timeout_seconds}s")

        if scenario == "transient_retry":
            key = f"{user_text[:20]}:{attempt_number}"
            count = self._transient_calls.get(key, 0) + 1
            self._transient_calls[key] = count
            if count <= 2:
                raise ProviderTransientError(f"Simulated 429/503 transient failure #{count}")
            payload = {"title": title_snippet, "severity": 3, "tags": ["recovered", "transient"]}
            return ProviderResponse(
                raw_content=json.dumps(payload),
                provider=self.name,
                model=self.model,
                prompt_tokens=42,
                completion_tokens=18,
                response_format_used=response_format,
            )

        if scenario == "coercion_reject":
            # Always emits string "5" on attempt 1; repairs to int 5 on attempt 2 only if feedback mentions severity
            has_severity_feedback = any(
                m["role"] == "user" and "Validation failed:" in m["content"] and "severity" in m["content"]
                for m in messages
            )
            if attempt_number > 1 and has_severity_feedback:
                raw = json.dumps({"title": title_snippet, "severity": 5, "tags": ["coercion", "repaired"]})
            else:
                raw = json.dumps({"title": title_snippet, "severity": "5", "tags": ["coercion"]})
            return ProviderResponse(raw_content=raw, provider=self.name, model=self.model, prompt_tokens=40, completion_tokens=20, response_format_used=response_format)

        if scenario == "repair_success":
            if attempt_number == 1:
                raw = '{"title": "Broken JSON missing brace", "severity": 4'
            elif attempt_number == 2:
                raw = json.dumps({"title": title_snippet, "severity": 99, "tags": ["out-of-range"]})
            else:
                raw = json.dumps({"title": title_snippet, "severity": 4, "tags": ["repaired", "attempt-3"]})
            return ProviderResponse(raw_content=raw, provider=self.name, model=self.model, prompt_tokens=45, completion_tokens=22, response_format_used=response_format)

        if scenario == "exhausted":
            raw = json.dumps({"title": title_snippet, "severity": "5", "tags": ["unrepairable"]})
            return ProviderResponse(raw_content=raw, provider=self.name, model=self.model, prompt_tokens=38, completion_tokens=16, response_format_used=response_format)

        # Fuzzing scenarios (used by 100-input benchmark)
        if scenario.startswith("fuzz:"):
            fault_type = scenario.split(":", 1)[1]
            if attempt_number == 1:
                if fault_type == "clean":
                    raw = json.dumps({"title": title_snippet, "severity": 3, "tags": ["fuzz", "clean"]})
                elif fault_type == "string_severity":
                    raw = json.dumps({"title": title_snippet, "severity": "4", "tags": ["fuzz", "coercion"]})
                elif fault_type == "truncated_json":
                    raw = '{"title": "Truncated payload", "severity": 2, "tags": ["fuzz"'
                elif fault_type == "extra_field":
                    raw = json.dumps({"title": title_snippet, "severity": 2, "tags": ["fuzz"], "unexpected": True})
                elif fault_type == "out_of_range":
                    raw = json.dumps({"title": title_snippet, "severity": 7, "tags": ["fuzz"]})
                elif fault_type == "unrecoverable":
                    raw = "not-json-at-all"
                else:
                    raw = json.dumps({"title": title_snippet, "severity": 2, "tags": ["fuzz"]})
            else:
                if fault_type == "unrecoverable":
                    raw = "still-not-json"
                else:
                    raw = json.dumps({"title": title_snippet, "severity": 3, "tags": ["fuzz", "repaired"]})
            return ProviderResponse(raw_content=raw, provider=self.name, model=self.model, prompt_tokens=35, completion_tokens=15, response_format_used=response_format)

        # Default happy path
        payload = {"title": title_snippet, "severity": 3, "tags": ["triage", "validated"]}
        return ProviderResponse(
            raw_content=json.dumps(payload),
            provider=self.name,
            model=self.model,
            prompt_tokens=36,
            completion_tokens=16,
            response_format_used=response_format,
        )
