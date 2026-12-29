import uuid
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Attempt, QuarantineRecord, Run, TraceEvent
from app.db.session import get_db
from app.providers.base import ProviderCredentialsError
from app.providers.fake_adapter import FakeProvider
from app.providers.openai_adapter import OpenAIProvider
from app.schemas.api import (
    AttemptSummary,
    BenchmarkRequest,
    BenchmarkResponse,
    ExtractionRequest,
    ExtractionResponse,
    QuarantineOut,
    TraceEventOut,
)
from app.schemas.ticket import Ticket, build_openai_response_format, get_openai_strict_schema
from app.services.benchmark import BenchmarkService
from app.services.extraction import ExtractionService

router = APIRouter(prefix="/api")


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    settings = get_settings()
    return {
        "status": "ok",
        "database": "connected",
        "live_credentials_configured": bool(
            settings.openai_api_key and settings.openai_api_key != "your_openai_api_key_here"
        ),
        "limits": {
            "max_attempts": settings.max_attempts,
            "max_hops": settings.max_hops,
            "per_call_timeout_seconds": settings.per_call_timeout_seconds,
            "max_input_tokens": settings.max_input_tokens,
        },
    }


@router.get("/schema")
def get_schema():
    return {
        "model": Ticket.__name__,
        "strict": True,
        "pydantic_json_schema": Ticket.model_json_schema(),
        "openai_strict_schema": get_openai_strict_schema(),
        "openai_response_format": build_openai_response_format(),
    }


@router.post("/extractions", response_model=ExtractionResponse)
def create_extraction(
    payload: ExtractionRequest,
    db: Session = Depends(get_db),
    x_request_id: str | None = Header(default=None),
):
    settings = get_settings()
    req_id = x_request_id or str(uuid.uuid4())
    service = ExtractionService(settings=settings)

    provider = None
    if payload.mode == "mock":
        provider = FakeProvider()
    else:
        try:
            provider = OpenAIProvider(api_key=settings.openai_api_key, model=settings.openai_model)
        except ProviderCredentialsError as exc:
            outcome = service.extract(
                db=db,
                provider=None,
                text=payload.text,
                mode="live",
                task=payload.task,
                request_id=req_id,
            )
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "credentials_missing",
                    "message": str(exc),
                    "run_id": outcome.run_id,
                    "request_id": req_id,
                },
            )

    outcome = service.extract(
        db=db,
        provider=provider,
        text=payload.text,
        mode=payload.mode,
        task=payload.task,
        request_id=req_id,
    )

    if outcome.status == "budget_rejected":
        raise HTTPException(
            status_code=413,
            detail={
                "error": outcome.error_category,
                "message": outcome.error_message,
                "run_id": outcome.run_id,
                "request_id": outcome.request_id,
            },
        )

    if outcome.status != "succeeded" or outcome.ticket is None:
        status_code = 504 if outcome.error_category == "timeout" else 422
        raise HTTPException(
            status_code=status_code,
            detail={
                "error": outcome.error_category,
                "message": outcome.error_message,
                "run_id": outcome.run_id,
                "request_id": outcome.request_id,
                "attempt_count": outcome.attempt_count,
                "hop_count": outcome.hop_count,
            },
        )

    attempts = db.scalars(
        select(Attempt).where(Attempt.run_id == outcome.run_id).order_by(Attempt.attempt_number)
    ).all()
    return ExtractionResponse(
        run_id=outcome.run_id,
        request_id=outcome.request_id,
        mode=payload.mode,
        status="succeeded",
        result=outcome.ticket,
        attempt_count=outcome.attempt_count,
        hop_count=outcome.hop_count,
        latency_ms=round(outcome.latency_ms, 2),
        attempts=[
            AttemptSummary(
                attempt_number=a.attempt_number,
                provider=a.provider,
                model=a.model,
                outcome=a.outcome,
                validation_error_summary=a.validation_error_summary,
                retry_reason=a.retry_reason,
                duration_ms=round(a.duration_ms, 2),
            )
            for a in attempts
        ],
    )


@router.post("/benchmarks/fuzz", response_model=BenchmarkResponse)
def run_fuzz_benchmark(payload: BenchmarkRequest, db: Session = Depends(get_db)):
    settings = get_settings()
    svc = BenchmarkService(settings=settings)
    rec = svc.run_fuzz_benchmark(db=db, seed=payload.seed, sample_count=payload.sample_count)
    return BenchmarkResponse(
        benchmark_id=rec.id,
        seed=rec.seed,
        sample_count=rec.sample_count,
        baseline_successes=rec.baseline_successes,
        repaired_successes=rec.repaired_successes,
        baseline_rate=rec.baseline_rate,
        repaired_rate=rec.repaired_rate,
        duration_ms=rec.duration_ms,
        methodology=rec.methodology,
        created_at=rec.created_at,
    )


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    attempts = db.scalars(
        select(Attempt).where(Attempt.run_id == run_id).order_by(Attempt.attempt_number)
    ).all()
    return {
        "id": run.id,
        "request_id": run.request_id,
        "mode": run.mode,
        "task": run.task,
        "status": run.status,
        "attempt_count": run.attempt_count,
        "hop_count": run.hop_count,
        "validated_json": run.validated_json,
        "error_category": run.error_category,
        "error_message": run.error_message,
        "latency_ms": run.latency_ms,
        "created_at": run.created_at,
        "attempts": [
            {
                "attempt_number": a.attempt_number,
                "provider": a.provider,
                "model": a.model,
                "outcome": a.outcome,
                "validation_error_summary": a.validation_error_summary,
                "retry_reason": a.retry_reason,
                "duration_ms": a.duration_ms,
            }
            for a in attempts
        ],
    }


@router.get("/runs/{run_id}/trace", response_model=list[TraceEventOut])
def get_run_trace(run_id: str, db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    events = db.scalars(
        select(TraceEvent).where(TraceEvent.run_id == run_id).order_by(TraceEvent.id)
    ).all()
    return [
        TraceEventOut(timestamp=e.timestamp, event_name=e.event_name, metadata=e.metadata_json)
        for e in events
    ]


@router.get("/quarantine", response_model=list[QuarantineOut])
def list_quarantine(db: Session = Depends(get_db), limit: int = 50):
    rows = db.scalars(
        select(QuarantineRecord).order_by(QuarantineRecord.created_at.desc()).limit(min(limit, 100))
    ).all()
    return [
        QuarantineOut(
            id=r.id,
            run_id=r.run_id,
            reason=r.reason,
            status=r.status,
            redacted_preview=r.redacted_payload,
            created_at=r.created_at,
        )
        for r in rows
    ]
