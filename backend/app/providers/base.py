from dataclasses import dataclass
from typing import Any, Protocol


class ProviderError(Exception):
    """Base provider error."""


class ProviderTimeoutError(ProviderError):
    """Raised when a provider call exceeds its per-call timeout."""


class ProviderTransientError(ProviderError):
    """Raised on retryable network/rate-limit/5xx provider errors."""


class ProviderPermanentError(ProviderError):
    """Raised on non-retryable provider errors (4xx auth/schema/bad request)."""


class ProviderRefusalError(ProviderPermanentError):
    """Raised when the model refuses to answer."""


class ProviderCredentialsError(ProviderPermanentError):
    """Raised when live mode is requested without required credentials."""


@dataclass(frozen=True)
class ProviderResponse:
    raw_content: str
    provider: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    response_format_used: dict[str, Any] | None = None


class ModelProvider(Protocol):
    name: str
    model: str

    def generate(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
        timeout_seconds: float,
        attempt_number: int = 1,
        scenario: str = "happy",
    ) -> ProviderResponse:
        ...
