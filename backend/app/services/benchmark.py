import random
import time
import uuid
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import BenchmarkRun
from app.providers.fake_adapter import FakeProvider
from app.services.extraction import ExtractionService


FAULT_WEIGHTS = [
    ("clean", 45),
    ("string_severity", 20),
    ("truncated_json", 15),
    ("extra_field", 10),
    ("out_of_range", 5),
    ("unrecoverable", 5),
]


def generate_noisy_samples(seed: int, count: int = 100) -> list[tuple[str, str]]:
    """Generate exactly `count` reproducible noisy inputs with fault labels."""
    rng = random.Random(seed)
    faults = [f for f, _ in FAULT_WEIGHTS]
    weights = [w for _, w in FAULT_WEIGHTS]
    templates = [
        "Checkout fails with 502 on mobile Safari",
        "Billing invoice PDF missing VAT line item",
        "Login SSO redirect loop after password reset",
        "Dashboard chart freezes when filtering > 90 days",
        "Webhook retries duplicated order confirmation",
    ]
    samples: list[tuple[str, str]] = []
    for idx in range(count):
        fault = rng.choices(faults, weights=weights, k=1)[0]
        base = rng.choice(templates)
        noise = f" [case={idx+1} ref={rng.randint(1000, 9999)}]"
        samples.append((base + noise, f"fuzz:{fault}"))
    return samples


class BenchmarkService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.extractor = ExtractionService(settings=settings, sleep_fn=lambda _: None)

    def run_fuzz_benchmark(self, db: Session, seed: int = 42, sample_count: int = 100) -> BenchmarkRun:
        t0 = time.perf_counter()
        samples = generate_noisy_samples(seed=seed, count=sample_count)
        provider = FakeProvider()

        baseline_successes = 0
        repaired_successes = 0

        for text, scenario in samples:
            # Baseline: single-pass strict validation (max_attempts=1)
            base_res = self.extractor.extract(
                db=db,
                provider=provider,
                text=text,
                mode="mock",
                task=scenario,
                max_attempts_override=1,
            )
            if base_res.status == "succeeded":
                baseline_successes += 1

            # Repaired: bounded repair loop (max_attempts=settings.max_attempts, default 3)
            rep_res = self.extractor.extract(
                db=db,
                provider=provider,
                text=text,
                mode="mock",
                task=scenario,
                max_attempts_override=self.settings.max_attempts,
            )
            if rep_res.status == "succeeded":
                repaired_successes += 1

        duration_ms = (time.perf_counter() - t0) * 1000.0
        methodology = (
            f"Fixed-seed (seed={seed}) deterministic 100-sample noisy corpus evaluated on the exact "
            f"same inputs: baseline = single-pass strict Pydantic validation (max_attempts=1); "
            f"repaired = bounded feedback repair loop (max_attempts={self.settings.max_attempts})."
        )
        record = BenchmarkRun(
            id=str(uuid.uuid4()),
            seed=seed,
            sample_count=sample_count,
            baseline_successes=baseline_successes,
            repaired_successes=repaired_successes,
            baseline_rate=round(baseline_successes / sample_count, 4),
            repaired_rate=round(repaired_successes / sample_count, 4),
            duration_ms=round(duration_ms, 2),
            methodology=methodology,
            config_json={
                "seed": seed,
                "sample_count": sample_count,
                "max_attempts": self.settings.max_attempts,
            },
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
