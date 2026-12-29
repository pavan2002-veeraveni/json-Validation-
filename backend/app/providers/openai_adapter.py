from typing import Any
from app.providers.base import (
    ProviderCredentialsError,
    ProviderPermanentError,
    ProviderRefusalError,
    ProviderResponse,
    ProviderTimeoutError,
    ProviderTransientError,
)


class OpenAIProvider:
    """Live OpenAI adapter using strict JSON Schema structured outputs.

    Reads credentials strictly from environment variables. Never falls back to mock.
    """
    name = "openai"

    def __init__(self, api_key: str | None, model: str = "gpt-4o-mini"):
        if not api_key or api_key == "your_openai_api_key_here":
            raise ProviderCredentialsError(
                "Live mode requires OPENAI_API_KEY in environment variables. "
                "No fallback to mock mode is permitted."
            )
        self.model = model
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ProviderPermanentError("openai package is not installed.") from exc
        self._client = OpenAI(api_key=api_key)

    def generate(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
        timeout_seconds: float,
        attempt_number: int = 1,
        scenario: str = "happy",
    ) -> ProviderResponse:
        import openai

        try:
            completion = self._client.chat.completions.create(
                model=self.model,
                temperature=0,
                response_format=response_format,
                messages=messages,
                timeout=timeout_seconds,
            )
        except openai.APITimeoutError as exc:
            raise ProviderTimeoutError(f"OpenAI call timed out after {timeout_seconds}s") from exc
        except (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError) as exc:
            raise ProviderTransientError(f"Transient OpenAI error: {type(exc).__name__}") from exc
        except openai.APIError as exc:
            raise ProviderPermanentError(f"Permanent OpenAI error: {type(exc).__name__}") from exc

        choice = completion.choices[0]
        message = choice.message
        if getattr(message, "refusal", None):
            raise ProviderRefusalError(f"Model refused request: {message.refusal}")
        content = message.content or ""
        usage = getattr(completion, "usage", None)
        return ProviderResponse(
            raw_content=content,
            provider=self.name,
            model=self.model,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            response_format_used=response_format,
        )
