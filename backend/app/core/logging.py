import json
import logging
import re
from typing import Any

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._-]+"),
    re.compile(r"(?i)(api[_-]?key\s*[:=]\s*)[A-Za-z0-9._-]+"),
]


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(r"\1[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    return redacted


def safe_preview(text: str, max_len: int = 160) -> str:
    cleaned = redact_secrets(text).replace("\n", " ").strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "...[truncated]"
    return cleaned


def log_structured(logger: logging.Logger, event: str, **fields: Any) -> None:
    payload = {"event": event}
    for k, v in fields.items():
        if isinstance(v, str):
            payload[k] = redact_secrets(v)
        else:
            payload[k] = v
    logger.info(json.dumps(payload, default=str))
