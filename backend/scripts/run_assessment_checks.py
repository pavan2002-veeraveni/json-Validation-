import json
import tempfile
from collections import Counter
from pathlib import Path
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.models import Base, QuarantineRecord, TraceEvent
from app.providers.fake_adapter import FakeProvider
from app.schemas.ticket import build_openai_response_format
from app.services.benchmark import BenchmarkService, generate_noisy_samples
from app.services.extraction import ExtractionService


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        engine = create_engine(f"sqlite:///{Path(tmp) / 'evidence.db'}")
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)
        db = Session()

        print("=== TASK 1 & 2: Derived OpenAI Strict JSON Schema ===")
        print(json.dumps(build_openai_response_format(), indent=2))

        svc = ExtractionService(
            settings=Settings(max_attempts=3, transient_max_retries=2, backoff_base_seconds=0.2),
            sleep_fn=lambda _: None,
            jitter_fn=lambda: 0.0,
        )
        provider = FakeProvider()

        print("\n=== TASK 3: Repair Loop Trace (3 attempts) ===")
        res_repair = svc.extract(db, provider, "Checkout 502 on mobile", mode="mock", task="repair_success")
        print(f"status={res_repair.status} attempts={res_repair.attempt_count} hops={res_repair.hop_count} latency_ms={res_repair.latency_ms:.2f} result={res_repair.ticket.model_dump()}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_repair.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")

        print("\n=== TASK 4: Strict Coercion Rejection ('5' vs 5) ===")
        res_coercion = svc.extract(db, provider, "Database failover alert", mode="mock", task="coercion_reject")
        print(f"status={res_coercion.status} attempts={res_coercion.attempt_count} hops={res_coercion.hop_count} result={res_coercion.ticket.model_dump()}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_coercion.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")

        print("\n=== GUARDRAIL: Step Limit, Exhausted Repair & Quarantine ===")
        res_exh = svc.extract(db, provider, "Unrepairable payload", mode="mock", task="exhausted")
        print(f"status={res_exh.status} error={res_exh.error_category} attempts={res_exh.attempt_count} hops={res_exh.hop_count} ticket={res_exh.ticket}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_exh.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")
        q = db.scalars(select(QuarantineRecord).where(QuarantineRecord.run_id == res_exh.run_id)).first()
        if q:
            print(f"  quarantine: status={q.status} reason={q.reason} redacted_payload={q.redacted_payload}")

        print("\n=== GUARDRAIL: Hard Hop Limit (max_hops=2) ===")
        hop_svc = ExtractionService(settings=Settings(max_attempts=5, max_hops=2), sleep_fn=lambda _: None)
        res_hop = hop_svc.extract(db, provider, "Loop guard test", mode="mock", task="exhausted")
        print(f"status={res_hop.status} error={res_hop.error_category} attempts={res_hop.attempt_count} hops={res_hop.hop_count}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_hop.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")

        print("\n=== GUARDRAIL: Token/Char Budget Rejection ===")
        res_budget = svc.extract(db, provider, "X" * 5000, mode="mock", task="happy")
        print(f"status={res_budget.status} error={res_budget.error_category} msg={res_budget.error_message}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_budget.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")

        print("\n=== GUARDRAIL: Timeout ===")
        res_to = svc.extract(db, provider, "Slow call", mode="mock", task="timeout")
        print(f"status={res_to.status} error={res_to.error_category}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_to.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")

        print("\n=== GUARDRAIL: Transient Error Exponential Backoff Retry ===")
        res_tr = svc.extract(db, provider, "Transient 429", mode="mock", task="transient_retry")
        print(f"status={res_tr.status} hops={res_tr.hop_count}")
        for ev in db.scalars(select(TraceEvent).where(TraceEvent.run_id == res_tr.run_id).order_by(TraceEvent.id)):
            print(f"  trace: {ev.event_name} -> {ev.metadata_json}")

        print("\n=== TASK 5: 100-Input Reproducible Fuzz Benchmark (seed=42) ===")
        samples = generate_noisy_samples(seed=42, count=100)
        fault_counts = Counter(scenario.split(":", 1)[1] for _, scenario in samples)
        bench = BenchmarkService(settings=Settings(max_attempts=3))
        rec = bench.run_fuzz_benchmark(db, seed=42, sample_count=100)
        print(
            f"seed={rec.seed} samples={rec.sample_count} "
            f"baseline={rec.baseline_successes}/{rec.sample_count} ({rec.baseline_rate*100:.1f}%) "
            f"repaired={rec.repaired_successes}/{rec.sample_count} ({rec.repaired_rate*100:.1f}%) "
            f"gain=+{(rec.repaired_rate - rec.baseline_rate)*100:.1f}pp "
            f"duration_ms={rec.duration_ms}"
        )
        print("  fault distribution (n=100):")
        for fault, cnt in sorted(fault_counts.items(), key=lambda x: (-x[1], x[0])):
            print(f"    {fault:<18} count={cnt}")
        db.close()
        engine.dispose()


if __name__ == "__main__":
    main()
