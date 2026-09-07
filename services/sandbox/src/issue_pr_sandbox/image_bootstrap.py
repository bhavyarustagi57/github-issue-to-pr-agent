from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tarfile
import unicodedata
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO, cast

SOURCE_ROOT = Path("/workspace/source")
CONTROL_ROOT = Path("/workspace/control")
IDENTITY_INPUT_LIMIT = 65_536
_DANGEROUS_ESCAPE = re.compile(r"%(?:00|2e|2f|5c)", re.IGNORECASE)
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_IDENTITY_KEYS = {
    "schema_version",
    "session_id",
    "run_id",
    "repository_id",
    "preparation_id",
    "base_branch",
    "base_sha",
    "source_archive_sha256",
    "workspace_digest",
}


class BootstrapInputError(Exception):
    pass


class _BoundedHashReader:
    def __init__(self, stream: BinaryIO, limit: int) -> None:
        self._stream = stream
        self._limit = limit
        self._count = 0
        self._digest = hashlib.sha256()

    @property
    def digest(self) -> str:
        return self._digest.hexdigest()

    def read(self, size: int = -1) -> bytes:
        remaining_with_probe = self._limit - self._count + 1
        if remaining_with_probe <= 0:
            raise BootstrapInputError("bootstrap input exceeds its limit")
        requested = remaining_with_probe if size < 0 else min(size, remaining_with_probe)
        chunk = self._stream.read(requested)
        self._count += len(chunk)
        if self._count > self._limit:
            raise BootstrapInputError("bootstrap input exceeds its limit")
        self._digest.update(chunk)
        return chunk


def bootstrap_source(
    stream: BinaryIO,
    *,
    root: Path = SOURCE_ROOT,
    archive_limit: int,
    file_limit: int,
    file_count_limit: int,
) -> str:
    _require_empty_directory(root)
    reader = _BoundedHashReader(stream, archive_limit)
    seen: set[str] = set()
    directories: set[Path] = {root}
    file_count = 0
    uncompressed_bytes = 0
    try:
        with tarfile.open(fileobj=cast(BinaryIO, reader), mode="r|") as archive:
            for member in archive:
                relative = _normalize_path(member.name.rstrip("/"))
                if relative in seen:
                    raise BootstrapInputError("duplicate source path")
                seen.add(relative)
                target = root.joinpath(*PurePosixPath(relative).parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    if not target.is_dir() or target.is_symlink():
                        raise BootstrapInputError("invalid source directory")
                    directories.add(target)
                    continue
                if not member.isreg() or member.size < 0 or member.size > file_limit:
                    raise BootstrapInputError("invalid source file")
                file_count += 1
                uncompressed_bytes += member.size
                if file_count > file_count_limit or uncompressed_bytes > archive_limit:
                    raise BootstrapInputError("source limits exceeded")
                target.parent.mkdir(parents=True, exist_ok=True)
                directories.update((target.parent, *target.parent.parents[:-1]))
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise BootstrapInputError("source file is unreadable")
                remaining = member.size
                with target.open("xb") as writer:
                    while remaining:
                        chunk = extracted.read(min(65_536, remaining))
                        if not chunk:
                            raise BootstrapInputError("source file is truncated")
                        writer.write(chunk)
                        remaining -= len(chunk)
                    writer.flush()
                    os.fsync(writer.fileno())
                target.chmod(0o555 if member.mode & 0o111 else 0o444)
        while reader.read(65_536):
            pass
    except (BootstrapInputError, OSError, tarfile.TarError, UnicodeError) as exc:
        raise BootstrapInputError("source bootstrap rejected") from exc
    if file_count == 0:
        raise BootstrapInputError("source archive contains no files")
    for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        if directory == root or root in directory.parents:
            directory.chmod(0o555)
    return reader.digest


def bootstrap_identity(
    stream: BinaryIO,
    *,
    root: Path = CONTROL_ROOT,
    input_limit: int = IDENTITY_INPUT_LIMIT,
) -> str:
    _require_empty_directory(root)
    payload = _read_bounded(stream, input_limit)
    if not payload:
        raise BootstrapInputError("identity input exceeds its limit")
    try:
        identity = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BootstrapInputError("identity input is malformed") from exc
    if not _valid_identity(identity):
        raise BootstrapInputError("identity input is invalid")
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if canonical != payload:
        raise BootstrapInputError("identity input is not canonical")
    target = root / "identity.json"
    with target.open("xb") as writer:
        writer.write(canonical)
        writer.flush()
        os.fsync(writer.fileno())
    target.chmod(0o444)
    root.chmod(0o555)
    return hashlib.sha256(payload).hexdigest()


def _require_empty_directory(root: Path) -> None:
    if not root.is_dir() or root.is_symlink() or any(root.iterdir()):
        raise BootstrapInputError("bootstrap destination is unavailable")


def _read_bounded(stream: BinaryIO, limit: int) -> bytes:
    payload = bytearray()
    while True:
        chunk = stream.read(min(65_536, limit - len(payload) + 1))
        if not chunk:
            return bytes(payload)
        payload.extend(chunk)
        if len(payload) > limit:
            raise BootstrapInputError("bootstrap input exceeds its limit")


def _normalize_path(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    raw_parts = normalized.split("/")
    if (
        not normalized
        or len(normalized) > 1_024
        or normalized != value
        or normalized.startswith(("/", "//", "./", "../"))
        or normalized.endswith("/")
        or "\\" in normalized
        or "\x00" in normalized
        or "//" in normalized
        or _DANGEROUS_ESCAPE.search(normalized) is not None
        or bool(PureWindowsPath(normalized).drive)
        or any(part in ("", ".", "..") for part in raw_parts)
    ):
        raise BootstrapInputError("invalid source path")
    parts = PurePosixPath(normalized).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise BootstrapInputError("invalid source path")
    return normalized


def _valid_identity(value: object) -> bool:
    if not isinstance(value, dict) or set(value) != _IDENTITY_KEYS:
        return False
    if value.get("schema_version") != 1:
        return False
    try:
        for name in ("session_id", "run_id", "repository_id", "preparation_id"):
            uuid.UUID(value[name])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    base_branch = value.get("base_branch")
    return (
        isinstance(base_branch, str)
        and 1 <= len(base_branch) <= 255
        and not any(ord(character) < 32 for character in base_branch)
        and isinstance(value.get("base_sha"), str)
        and _SHA40.fullmatch(value["base_sha"]) is not None
        and isinstance(value.get("source_archive_sha256"), str)
        and _SHA256.fullmatch(value["source_archive_sha256"]) is not None
        and isinstance(value.get("workspace_digest"), str)
        and _SHA256.fullmatch(value["workspace_digest"]) is not None
    )


def _positive_limit(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise BootstrapInputError("invalid bootstrap limit") from exc
    if parsed <= 0:
        raise BootstrapInputError("invalid bootstrap limit")
    return parsed


def main() -> int:
    try:
        if len(sys.argv) == 5 and sys.argv[1] == "source":
            digest = bootstrap_source(
                sys.stdin.buffer,
                archive_limit=_positive_limit(sys.argv[2]),
                file_limit=_positive_limit(sys.argv[3]),
                file_count_limit=_positive_limit(sys.argv[4]),
            )
            kind = "source"
        elif len(sys.argv) == 2 and sys.argv[1] == "identity":
            digest = bootstrap_identity(sys.stdin.buffer)
            kind = "identity"
        else:
            raise BootstrapInputError("unsupported bootstrap operation")
    except BootstrapInputError:
        return 2
    print(json.dumps({"digest": digest, "kind": kind}, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
