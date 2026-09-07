from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxIdentity
from issue_pr_sandbox.errors import SandboxError

_DANGEROUS_ESCAPE = re.compile(r"%(?:00|2e|2f|5c)", re.IGNORECASE)


def normalize_workspace_path(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    raw_parts = normalized.split("/")
    if (
        not normalized
        or len(normalized) > 1_024
        or normalized != value
        or normalized.startswith(("/", "//"))
        or normalized.startswith(("./", "../"))
        or normalized.endswith("/")
        or "\\" in normalized
        or "\x00" in normalized
        or "//" in normalized
        or _DANGEROUS_ESCAPE.search(normalized) is not None
        or bool(PureWindowsPath(normalized).drive)
        or any(part in ("", ".", "..") for part in raw_parts)
    ):
        raise _invalid_path()
    parts = PurePosixPath(normalized).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise _invalid_path()
    return normalized


@dataclass(frozen=True, slots=True)
class SandboxWorkspace:
    identity: SandboxIdentity
    source_root: str = "/workspace/source"
    writable_root: str = "/workspace/work"
    control_root: str = "/workspace/control"

    def writable_path(self, repository_path: str) -> str:
        return f"{self.writable_root}/{normalize_workspace_path(repository_path)}"


def _invalid_path() -> SandboxError:
    return SandboxError(
        SandboxFailureCode.INVALID_WORKSPACE,
        retryable=False,
        safe_message="The workspace path is invalid.",
    )
