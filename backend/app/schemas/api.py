from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator
from app.schemas.ticket import Ticket


class ExtractionRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Raw user text to extract a Ticket from")
    mode: Literal["mock", "live"] = Field(default="mock")
    task: str = Field(default="happy", description="Mock scenario or extraction task label")

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank or whitespace-only")
        return value


class AttemptSummary(BaseModel):
    attempt_number: int
    provider: str
    model: str
    outcome: str
    validation_error_summary: str | None = None
    retry_reason: str | None = None
    duration_ms: float


class ExtractionResponse(BaseModel):
    run_id: str
    request_id: str
    mode: str
    status: Literal["succeeded"]
    result: Ticket
    attempt_count: int
    hop_count: int
    latency_ms: float
    attempts: list[AttemptSummary]


class BenchmarkRequest(BaseModel):
    seed: int = Field(default=42)
    sample_count: int = Field(default=100, ge=100, le=100)


class BenchmarkResponse(BaseModel):
    benchmark_id: str
    seed: int
    sample_count: int
    baseline_successes: int
    repaired_successes: int
    baseline_rate: float
    repaired_rate: float
    duration_ms: float
    methodology: str
    created_at: datetime


class TraceEventOut(BaseModel):
    timestamp: datetime
    event_name: str
    metadata: dict[str, Any]


class QuarantineOut(BaseModel):
    id: int
    run_id: str
    reason: str
    status: str
    redacted_preview: str
    created_at: datetime
