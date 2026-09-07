from __future__ import annotations

import hashlib
import io
import tarfile
from dataclasses import dataclass

from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxPolicy
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.paths import normalize_workspace_path


@dataclass(frozen=True, slots=True)
class SanitizedSourceBundle:
    archive: bytes
    digest: str
    file_count: int
    uncompressed_bytes: int


def sanitize_source_archive(raw_archive: bytes, policy: SandboxPolicy) -> SanitizedSourceBundle:
    if not raw_archive or len(raw_archive) > policy.source_archive_bytes:
        raise _invalid_archive()

    entries: list[tuple[tarfile.TarInfo, bytes | None]] = []
    seen: set[str] = set()
    file_count = 0
    uncompressed_bytes = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_archive), mode="r:") as source:
            for member in source:
                normalized = normalize_workspace_path(member.name.rstrip("/"))
                if normalized in seen:
                    raise _invalid_archive()
                seen.add(normalized)
                if member.isdir():
                    entries.append(
                        (_clean_info(normalized, directory=True, executable=False), None)
                    )
                    continue
                if not member.isreg() or member.size < 0 or member.size > policy.source_file_bytes:
                    raise _invalid_archive()
                file_count += 1
                uncompressed_bytes += member.size
                if (
                    file_count > policy.source_file_count
                    or uncompressed_bytes > policy.source_archive_bytes
                ):
                    raise _invalid_archive()
                extracted = source.extractfile(member)
                if extracted is None:
                    raise _invalid_archive()
                content = extracted.read(policy.source_file_bytes + 1)
                if len(content) != member.size:
                    raise _invalid_archive()
                entries.append(
                    (
                        _clean_info(
                            normalized,
                            directory=False,
                            executable=bool(member.mode & 0o111),
                            size=len(content),
                        ),
                        content,
                    )
                )
    except (tarfile.TarError, OSError, UnicodeError, SandboxError) as exc:
        raise _invalid_archive() from exc

    if file_count == 0:
        raise _invalid_archive()

    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.PAX_FORMAT) as target:
        for info, entry_content in entries:
            target.addfile(
                info,
                None if entry_content is None else io.BytesIO(entry_content),
            )
    archive = output.getvalue()
    return SanitizedSourceBundle(
        archive=archive,
        digest=hashlib.sha256(archive).hexdigest(),
        file_count=file_count,
        uncompressed_bytes=uncompressed_bytes,
    )


def _clean_info(
    path: str,
    *,
    directory: bool,
    executable: bool,
    size: int = 0,
) -> tarfile.TarInfo:
    info = tarfile.TarInfo(path + ("/" if directory else ""))
    info.type = tarfile.DIRTYPE if directory else tarfile.REGTYPE
    info.mode = 0o555 if directory or executable else 0o444
    info.size = size
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    info.mtime = 0
    return info


def _invalid_archive() -> SandboxError:
    return SandboxError(
        SandboxFailureCode.INVALID_WORKSPACE,
        retryable=False,
        safe_message="The repository source bundle is invalid or exceeds policy.",
    )
