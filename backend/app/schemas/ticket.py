from typing import Any
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator


class Ticket(BaseModel):
    """Single source of truth for structured ticket extraction.

    Strict mode prevents silent type coercions such as accepting "5" for severity.
    """
    model_config = ConfigDict(strict=True, extra="forbid")

    title: StrictStr = Field(..., min_length=1, max_length=120, description="Short issue title")
    severity: StrictInt = Field(..., ge=1, le=5, description="Strict integer severity from 1 (low) to 5 (critical)")
    tags: list[StrictStr] = Field(..., max_length=10, description="Up to 10 concise category tags")

    @field_validator("title")
    @classmethod
    def reject_blank_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("title must not be blank or whitespace-only")
        return value


def get_openai_strict_schema() -> dict[str, Any]:
    """Derive OpenAI strict JSON Schema directly from the Pydantic Ticket model."""
    schema = Ticket.model_json_schema()
    schema["additionalProperties"] = False
    schema["required"] = list(schema.get("properties", {}).keys())
    return schema


def build_openai_response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "Ticket",
            "strict": True,
            "schema": get_openai_strict_schema(),
        },
    }
