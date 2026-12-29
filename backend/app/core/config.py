from dataclasses import dataclass
import os


def _default_database_url() -> str:
    if os.getenv("VERCEL"):
        return "sqlite:////tmp/topic9.db"
    return "sqlite:///./topic9_local.db"


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL") or _default_database_url()
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    max_attempts: int = int(os.getenv("MAX_ATTEMPTS", "3"))
    max_hops: int = int(os.getenv("MAX_HOPS", "6"))
    per_call_timeout_seconds: float = float(os.getenv("PER_CALL_TIMEOUT_SECONDS", "15.0"))
    max_input_chars: int = int(os.getenv("MAX_INPUT_CHARS", "4000"))
    max_input_tokens: int = int(os.getenv("MAX_INPUT_TOKENS", "1000"))
    transient_max_retries: int = int(os.getenv("TRANSIENT_MAX_RETRIES", "2"))
    backoff_base_seconds: float = float(os.getenv("BACKOFF_BASE_SECONDS", "0.25"))
    backoff_max_seconds: float = float(os.getenv("BACKOFF_MAX_SECONDS", "2.0"))
    benchmark_sample_count: int = int(os.getenv("BENCHMARK_SAMPLE_COUNT", "100"))
    benchmark_seed: int = int(os.getenv("BENCHMARK_SEED", "42"))


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL") or _default_database_url(),
        openai_api_key=os.getenv("OPENAI_API_KEY"),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        max_attempts=int(os.getenv("MAX_ATTEMPTS", "3")),
        max_hops=int(os.getenv("MAX_HOPS", "6")),
        per_call_timeout_seconds=float(os.getenv("PER_CALL_TIMEOUT_SECONDS", "15.0")),
        max_input_chars=int(os.getenv("MAX_INPUT_CHARS", "4000")),
        max_input_tokens=int(os.getenv("MAX_INPUT_TOKENS", "1000")),
        transient_max_retries=int(os.getenv("TRANSIENT_MAX_RETRIES", "2")),
        backoff_base_seconds=float(os.getenv("BACKOFF_BASE_SECONDS", "0.25")),
        backoff_max_seconds=float(os.getenv("BACKOFF_MAX_SECONDS", "2.0")),
        benchmark_sample_count=int(os.getenv("BENCHMARK_SAMPLE_COUNT", "100")),
        benchmark_seed=int(os.getenv("BENCHMARK_SEED", "42")),
    )
