import math
from dataclasses import dataclass


class BudgetExceededError(Exception):
    def __init__(self, message: str, estimated_tokens: int, char_count: int):
        super().__init__(message)
        self.estimated_tokens = estimated_tokens
        self.char_count = char_count


@dataclass(frozen=True)
class BudgetCheckResult:
    char_count: int
    estimated_tokens: int
    max_chars: int
    max_tokens: int


def estimate_tokens(text: str) -> int:
    """Deterministic conservative token approximation (~4 chars per token)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def enforce_input_budget(text: str, max_chars: int, max_tokens: int) -> BudgetCheckResult:
    char_count = len(text)
    est_tokens = estimate_tokens(text)
    if char_count > max_chars or est_tokens > max_tokens:
        raise BudgetExceededError(
            f"Input exceeds budget: {char_count} chars / ~{est_tokens} tokens "
            f"(limits: {max_chars} chars / {max_tokens} tokens).",
            estimated_tokens=est_tokens,
            char_count=char_count,
        )
    return BudgetCheckResult(
        char_count=char_count,
        estimated_tokens=est_tokens,
        max_chars=max_chars,
        max_tokens=max_tokens,
    )
