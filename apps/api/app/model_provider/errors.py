from enum import StrEnum


class ProviderErrorCode(StrEnum):
    CONFIGURATION = "PROVIDER_CONFIGURATION_ERROR"
    AUTHENTICATION = "PROVIDER_AUTHENTICATION_ERROR"
    INVALID_REQUEST = "PROVIDER_INVALID_REQUEST"
    RATE_LIMITED = "PROVIDER_RATE_LIMITED"
    TIMEOUT = "PROVIDER_TIMEOUT"
    CONNECTION = "PROVIDER_CONNECTION_ERROR"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    RESPONSE_INVALID = "PROVIDER_RESPONSE_INVALID"
    STRUCTURED_OUTPUT_INVALID = "PROVIDER_STRUCTURED_OUTPUT_INVALID"
    TOOL_ARGUMENTS_INVALID = "PROVIDER_TOOL_ARGUMENTS_INVALID"
    REFUSAL = "PROVIDER_REFUSAL"
    INCOMPLETE = "PROVIDER_INCOMPLETE_RESPONSE"
    CONTEXT_LIMIT = "PROVIDER_CONTEXT_LIMIT"
    UNKNOWN = "PROVIDER_UNKNOWN_ERROR"


_RETRYABLE_CODES = {
    ProviderErrorCode.RATE_LIMITED,
    ProviderErrorCode.TIMEOUT,
    ProviderErrorCode.CONNECTION,
    ProviderErrorCode.PROVIDER_FAILURE,
    ProviderErrorCode.RESPONSE_INVALID,
}


class ProviderError(Exception):
    """Safe normalized provider error that never retains prompts or raw provider bodies."""

    def __init__(
        self,
        code: ProviderErrorCode,
        *,
        request_id: str | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        self.code = code
        self.retryable = code in _RETRYABLE_CODES
        self.request_id = request_id
        self.retry_after_seconds = retry_after_seconds
        super().__init__(code.value)
