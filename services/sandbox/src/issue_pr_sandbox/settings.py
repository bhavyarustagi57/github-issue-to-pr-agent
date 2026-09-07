from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxPolicy
from issue_pr_sandbox.errors import SandboxError

_IMAGE_DIGEST = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._/:@-]*@sha256:[0-9a-f]{64}$")
_LOCAL_IMAGE_ID = re.compile(r"^sha256:[0-9a-f]{64}$")
_RUNTIME_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")
_HARDENED_RUNTIMES = frozenset({"runsc", "kata-runtime", "kata-qemu", "kata-clh"})


@dataclass(frozen=True, slots=True)
class SandboxSettings:
    backend: str
    engine_binary: str
    image: str
    runtime: str
    environment: str
    allow_unhardened_local_runtime: bool
    policy: SandboxPolicy

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> SandboxSettings:
        values = os.environ if environ is None else environ
        try:
            settings = cls(
                backend=values.get("SANDBOX_BACKEND", "docker").strip(),
                engine_binary=values.get("SANDBOX_ENGINE_BINARY", "docker").strip(),
                image=values.get("SANDBOX_IMAGE", "").strip(),
                runtime=values.get("SANDBOX_OCI_RUNTIME", "runsc").strip(),
                environment=values.get("SANDBOX_ENV", "local").strip().lower(),
                allow_unhardened_local_runtime=_boolean(
                    values.get("SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME", "0")
                ),
                policy=SandboxPolicy(
                    operation_timeout_seconds=_float(
                        values, "SANDBOX_OPERATION_TIMEOUT_SECONDS", 30.0
                    ),
                    cleanup_timeout_seconds=_float(values, "SANDBOX_CLEANUP_TIMEOUT_SECONDS", 10.0),
                    lifetime_seconds=_integer(values, "SANDBOX_LIFETIME_SECONDS", 900),
                    cpu_count=_float(values, "SANDBOX_CPU_COUNT", 1.0),
                    memory_bytes=_integer(values, "SANDBOX_MEMORY_BYTES", 536_870_912),
                    process_limit=_integer(values, "SANDBOX_PROCESS_LIMIT", 64),
                    output_limit_bytes=_integer(values, "SANDBOX_OUTPUT_LIMIT_BYTES", 1_048_576),
                    workspace_bytes=_integer(values, "SANDBOX_WORKSPACE_BYTES", 268_435_456),
                    source_archive_bytes=_integer(
                        values, "SANDBOX_SOURCE_ARCHIVE_BYTES", 134_217_728
                    ),
                    source_file_bytes=_integer(values, "SANDBOX_SOURCE_FILE_BYTES", 8_388_608),
                    source_file_count=_integer(values, "SANDBOX_SOURCE_FILE_COUNT", 20_000),
                ),
            )
        except ValueError as exc:
            raise _configuration_error() from exc
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.backend != "docker" or not self.engine_binary:
            raise _configuration_error()
        if _IMAGE_DIGEST.fullmatch(self.image) is None and (
            self.environment == "production" or _LOCAL_IMAGE_ID.fullmatch(self.image) is None
        ):
            raise _configuration_error()
        if _RUNTIME_NAME.fullmatch(self.runtime) is None:
            raise _configuration_error()
        if self.environment not in {"local", "test", "production"}:
            raise _configuration_error()
        hardened = self.runtime in _HARDENED_RUNTIMES
        local_exception = (
            self.environment in {"local", "test"} and self.allow_unhardened_local_runtime
        )
        if not hardened and not local_exception:
            raise _configuration_error()
        if self.environment == "production" and self.allow_unhardened_local_runtime:
            raise _configuration_error()


def _boolean(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes"}:
        return True
    if normalized in {"0", "false", "no"}:
        return False
    raise _configuration_error()


def _integer(values: Mapping[str, str], name: str, default: int) -> int:
    try:
        return int(values.get(name, str(default)))
    except ValueError as exc:
        raise _configuration_error() from exc


def _float(values: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(values.get(name, str(default)))
    except ValueError as exc:
        raise _configuration_error() from exc


def _configuration_error() -> SandboxError:
    return SandboxError(
        SandboxFailureCode.CONFIGURATION_INVALID,
        retryable=False,
        safe_message="Sandbox configuration is invalid.",
    )
