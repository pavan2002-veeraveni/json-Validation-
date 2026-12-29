from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import random
import time
import uuid
from typing import Callable

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.budget import BudgetExceededError, enforce_input_budget
from app.core.config import Settings
from app.core.logging import log_structured, redact_secrets, safe_preview
from app.db.models import Attempt, QuarantineRecord, Run, TraceEvent
from app.providers.base import (
    ModelProvider,
    ProviderCredentialsError,
    ProviderPermanentError,
    ProviderRefusalError,
    ProviderTimeoutError,
    ProviderTransientError,
)
from app.schemas.ticket import Ticket, build_openai_response_format

logger = logging.getLogger("topic9.extraction")


@dataclass(frozen=True)
class ExtractionOutcome:
    run_id: str
    request_id: str
    status: str
    ticket: Ticket | None
    attempt_count: int
    hop_count: int
    latency_ms: float
    error_category: str | None = None
    error_message: str | None = None


def summarize_validation_error(exc: ValidationError) -> tuple[str, bool]:
    """Return a compact validation summary and whether a type coercion was rejected."""
    parts: list[str] = []
    coercion_rejected = False
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", [])) or "root"
        err_type = err.get("type", "validation_error")
        msg = err.get("msg", "invalid value")
        if err_type in {"int_type", "int_from_float", "string_type", "bool_type", "float_type", "list_type"}:
            coercion_rejected = True
        parts.append(f"{loc}: {err_type} ({msg})")
    return "; ".join(parts[:4]), coercion_rejected


class ExtractionService:
    def __init__(
        self,
        settings: Settings,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.perf_counter,
        jitter_fn: Callable[[], float] = lambda: random.uniform(0.0, 0.1),
    ) -> None:
        self.settings = settings
        self.sleep_fn = sleep_fn
        self.clock_fn = clock_fn
        self.jitter_fn = jitter_fn

    def _add_trace(self, db: Session, run_id: str, event_name: str, metadata: dict) -> None:
        safe_meta = {
            k: redact_secrets(v) if isinstance(v, str) else v
            for k, v in metadata.items()
        }
        db.add(TraceEvent(run_id=run_id, event_name=event_name, metadata_json=safe_meta))
        log_structured(logger, event_name, run_id=run_id, **safe_meta)

    def extract(
        self,
        db: Session,
        provider: ModelProvider | None,
        text: str,
        mode: str,
        task: str = "happy",
        request_id: str | None = None,
        max_attempts_override: int | None = None,
    ) -> ExtractionOutcome:
        run_id = str(uuid.uuid4())
        req_id = request_id or str(uuid.uuid4())
        t0 = self.clock_fn()
        max_attempts = max_attempts_override or self.settings.max_attempts
        max_hops = self.settings.max_hops

        run = Run(
            id=run_id,
            request_id=req_id,
            mode=mode,
            task=task,
            status="running",
            input_length=len(text),
            redacted_input=safe_preview(text),
        )
        db.add(run)
        db.flush()

        # 1. Input & token budget gate
        try:
            budget = enforce_input_budget(
                text,
                max_chars=self.settings.max_input_chars,
                max_tokens=self.settings.max_input_tokens,
            )
            self._add_trace(
                db,
                run_id,
                "budget_accepted",
                {
                    "char_count": budget.char_count,
                    "estimated_tokens": budget.estimated_tokens,
                    "max_tokens": budget.max_tokens,
                },
            )
        except BudgetExceededError as exc:
            latency_ms = (self.clock_fn() - t0) * 1000.0
            run.status = "budget_rejected"
            run.error_category = "budget_exceeded"
            run.error_message = str(exc)
            run.latency_ms = latency_ms
            run.completed_at = datetime.now(timezone.utc)
            self._add_trace(
                db,
                run_id,
                "budget_rejected",
                {
                    "char_count": exc.char_count,
                    "estimated_tokens": exc.estimated_tokens,
                    "max_tokens": self.settings.max_input_tokens,
                },
            )
            db.commit()
            return ExtractionOutcome(
                run_id=run_id,
                request_id=req_id,
                status="budget_rejected",
                ticket=None,
                attempt_count=0,
                hop_count=0,
                latency_ms=latency_ms,
                error_category="budget_exceeded",
                error_message=str(exc),
            )

        if provider is None:
            latency_ms = (self.clock_fn() - t0) * 1000.0
            run.status = "failed"
            run.error_category = "credentials_missing"
            run.error_message = "Provider unavailable or missing credentials for live mode."
            run.latency_ms = latency_ms
            run.completed_at = datetime.now(timezone.utc)
            self._add_trace(db, run_id, "provider_credentials_missing", {"mode": mode})
            db.commit()
            return ExtractionOutcome(
                run_id=run_id,
                request_id=req_id,
                status="failed",
                ticket=None,
                attempt_count=0,
                hop_count=0,
                latency_ms=latency_ms,
                error_category="credentials_missing",
                error_message=run.error_message,
            )

        response_format = build_openai_response_format()
        messages = [
            {
                "role": "system",
                "content": (
                    "Extract a Ticket JSON object matching the strict schema. "
                    "severity must be an integer 1..5, never a string."
                ),
            },
            {"role": "user", "content": text},
        ]

        hops = 0
        last_raw = ""
        last_error_category = "repair_exhausted"
        last_error_message = "Maximum repair attempts exhausted."
        total_prompt_tokens = 0
        total_completion_tokens = 0

        for attempt_num in range(1, max_attempts + 1):
            if hops >= max_hops:
                self._add_trace(db, run_id, "step_limit_reached", {"max_hops": max_hops, "hops": hops})
                last_error_category = "step_limit_reached"
                last_error_message = f"Hard step/hop limit reached ({max_hops})."
                break

            # Transient retry loop with bounded exponential backoff
            provider_resp = None
            attempt_start = self.clock_fn()
            transient_retries = 0
            while True:
                if hops >= max_hops:
                    self._add_trace(db, run_id, "step_limit_reached", {"max_hops": max_hops, "hops": hops})
                    last_error_category = "step_limit_reached"
                    last_error_message = f"Hard step/hop limit reached ({max_hops})."
                    break
                hops += 1
                try:
                    provider_resp = provider.generate(
                        messages=messages,
                        response_format=response_format,
                        timeout_seconds=self.settings.per_call_timeout_seconds,
                        attempt_number=attempt_num,
                        scenario=task,
                    )
                    break
                except ProviderTimeoutError as exc:
                    dur_ms = (self.clock_fn() - attempt_start) * 1000.0
                    db.add(
                        Attempt(
                            run_id=run_id,
                            attempt_number=attempt_num,
                            provider=provider.name,
                            model=provider.model,
                            outcome="timeout",
                            retry_reason="timeout",
                            validation_error_summary=redact_secrets(str(exc)),
                            duration_ms=dur_ms,
                        )
                    )
                    self._add_trace(
                        db,
                        run_id,
                        "provider_timeout",
                        {"attempt": attempt_num, "timeout_seconds": self.settings.per_call_timeout_seconds},
                    )
                    last_error_category = "timeout"
                    last_error_message = str(exc)
                    provider_resp = None
                    break
                except ProviderTransientError as exc:
                    if transient_retries >= self.settings.transient_max_retries:
                        dur_ms = (self.clock_fn() - attempt_start) * 1000.0
                        db.add(
                            Attempt(
                                run_id=run_id,
                                attempt_number=attempt_num,
                                provider=provider.name,
                                model=provider.model,
                                outcome="transient_exhausted",
                                retry_reason="transient_error",
                                validation_error_summary=redact_secrets(str(exc)),
                                duration_ms=dur_ms,
                            )
                        )
                        self._add_trace(
                            db,
                            run_id,
                            "transient_retry_exhausted",
                            {"attempt": attempt_num, "retries": transient_retries},
                        )
                        last_error_category = "transient_error"
                        last_error_message = str(exc)
                        provider_resp = None
                        break
                    transient_retries += 1
                    delay = min(
                        self.settings.backoff_base_seconds * (2 ** (transient_retries - 1)) + self.jitter_fn(),
                        self.settings.backoff_max_seconds,
                    )
                    self._add_trace(
                        db,
                        run_id,
                        "transient_retry_backoff",
                        {
                            "attempt": attempt_num,
                            "retry": transient_retries,
                            "delay_seconds": round(delay, 4),
                            "reason": str(exc),
                        },
                    )
                    self.sleep_fn(delay)
                except (ProviderRefusalError, ProviderCredentialsError, ProviderPermanentError) as exc:
                    dur_ms = (self.clock_fn() - attempt_start) * 1000.0
                    db.add(
                        Attempt(
                            run_id=run_id,
                            attempt_number=attempt_num,
                            provider=provider.name,
                            model=provider.model,
                            outcome="permanent_error",
                            validation_error_summary=redact_secrets(str(exc)),
                            duration_ms=dur_ms,
                        )
                    )
                    self._add_trace(
                        db,
                        run_id,
                        "provider_permanent_error",
                        {"attempt": attempt_num, "error": str(exc)},
                    )
                    last_error_category = "provider_permanent_error"
                    last_error_message = str(exc)
                    provider_resp = None
                    break

            if provider_resp is None:
                # Non-validation provider failure terminates the run cleanly
                run.attempt_count = attempt_num
                run.hop_count = hops
                break

            last_raw = provider_resp.raw_content
            total_prompt_tokens += provider_resp.prompt_tokens or 0
            total_completion_tokens += provider_resp.completion_tokens or 0
            dur_ms = (self.clock_fn() - attempt_start) * 1000.0

            # Strict Pydantic validation
            try:
                ticket = Ticket.model_validate_json(provider_resp.raw_content)
                db.add(
                    Attempt(
                        run_id=run_id,
                        attempt_number=attempt_num,
                        provider=provider_resp.provider,
                        model=provider_resp.model,
                        outcome="validated",
                        duration_ms=dur_ms,
                        prompt_tokens=provider_resp.prompt_tokens,
                        completion_tokens=provider_resp.completion_tokens,
                    )
                )
                self._add_trace(
                    db,
                    run_id,
                    "validation_succeeded",
                    {
                        "attempt": attempt_num,
                        "provider": provider_resp.provider,
                        "model": provider_resp.model,
                    },
                )
                latency_ms = (self.clock_fn() - t0) * 1000.0
                run.status = "succeeded"
                run.attempt_count = attempt_num
                run.hop_count = hops
                run.validated_json = ticket.model_dump()
                run.latency_ms = latency_ms
                run.prompt_tokens = total_prompt_tokens
                run.completion_tokens = total_completion_tokens
                run.completed_at = datetime.now(timezone.utc)
                db.commit()
                return ExtractionOutcome(
                    run_id=run_id,
                    request_id=req_id,
                    status="succeeded",
                    ticket=ticket,
                    attempt_count=attempt_num,
                    hop_count=hops,
                    latency_ms=latency_ms,
                )
            except ValidationError as exc:
                summary, coercion_rejected = summarize_validation_error(exc)
                outcome_label = "coercion_rejected" if coercion_rejected else "validation_failed"
                db.add(
                    Attempt(
                        run_id=run_id,
                        attempt_number=attempt_num,
                        provider=provider_resp.provider,
                        model=provider_resp.model,
                        outcome=outcome_label,
                        validation_error_summary=redact_secrets(summary),
                        retry_reason="schema_repair" if attempt_num < max_attempts else "attempts_exhausted",
                        duration_ms=dur_ms,
                        prompt_tokens=provider_resp.prompt_tokens,
                        completion_tokens=provider_resp.completion_tokens,
                    )
                )
                self._add_trace(
                    db,
                    run_id,
                    "coercion_rejected" if coercion_rejected else "validation_failed",
                    {
                        "attempt": attempt_num,
                        "summary": summary,
                        "coercion_rejected": coercion_rejected,
                    },
                )
                last_error_category = outcome_label
                last_error_message = summary
                run.attempt_count = attempt_num
                run.hop_count = hops
                if attempt_num < max_attempts:
                    messages.append(
                        {
                            "role": "user",
                            "content": f"Validation failed: {summary}. Return valid strict JSON only.",
                        }
                    )
                else:
                    self._add_trace(
                        db,
                        run_id,
                        "step_limit_reached",
                        {"max_attempts": max_attempts, "hops": hops},
                    )

        # Fail closed & quarantine
        latency_ms = (self.clock_fn() - t0) * 1000.0
        run.status = "quarantined"
        run.error_category = last_error_category
        run.error_message = redact_secrets(last_error_message)
        run.latency_ms = latency_ms
        run.prompt_tokens = total_prompt_tokens
        run.completion_tokens = total_completion_tokens
        run.completed_at = datetime.now(timezone.utc)

        db.add(
            QuarantineRecord(
                run_id=run_id,
                reason=last_error_category,
                redacted_payload=safe_preview(last_raw or last_error_message, max_len=240),
                status="quarantined",
            )
        )
        self._add_trace(
            db,
            run_id,
            "run_quarantined",
            {"reason": last_error_category, "attempts": run.attempt_count, "hops": run.hop_count},
        )
        db.commit()
        return ExtractionOutcome(
            run_id=run_id,
            request_id=req_id,
            status="quarantined",
            ticket=None,
            attempt_count=run.attempt_count,
            hop_count=run.hop_count,
            latency_ms=latency_ms,
            error_category=last_error_category,
            error_message=last_error_message,
        )
