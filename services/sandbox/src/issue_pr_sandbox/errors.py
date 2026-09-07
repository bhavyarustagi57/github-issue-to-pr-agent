from issue_pr_sandbox.contracts import SandboxFailureCode


class SandboxError(Exception):
    """Safe normalized runner error; engine diagnostics are never exposed through this type."""

    def __init__(
        self,
        code: SandboxFailureCode,
        *,
        retryable: bool,
        safe_message: str,
    ) -> None:
        self.code = code
        self.retryable = retryable
        self.safe_message = safe_message
        super().__init__(code.value)
