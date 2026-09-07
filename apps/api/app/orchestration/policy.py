from dataclasses import dataclass
from enum import StrEnum

from app.model_provider.errors import ProviderError
from app.orchestration.contracts import StageExecutionFailure


class RetryDecision(StrEnum):
    RETRY = "RETRY"
    FAIL = "FAIL"


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 5:
            raise ValueError("orchestration max attempts must be between 1 and 5")

    def decide(self, *, attempt: int, retryable: bool) -> RetryDecision:
        if attempt < 1:
            raise ValueError("attempt must be positive")
        if retryable and attempt < self.max_attempts:
            return RetryDecision.RETRY
        return RetryDecision.FAIL


def provider_failure(error: ProviderError) -> StageExecutionFailure:
    """Map Prompt 5.1's safe classification without retaining provider exception detail."""
    return StageExecutionFailure(error.code.value, retryable=error.retryable)
