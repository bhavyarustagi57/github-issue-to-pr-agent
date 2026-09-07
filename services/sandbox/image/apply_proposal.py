from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path, PurePosixPath

ROOT = Path("/workspace/work")
MAX_INPUT = 8 * 1024 * 1024
MAX_OPERATIONS = 30
MAX_FILE = 262_144


def fail(code: str) -> None:
    print(json.dumps({"error": code}, separators=(",", ":")))
    raise SystemExit(2)


def normalized_path(value: object) -> PurePosixPath:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or "\\" in value
        or ":" in value
        or any(ord(character) < 32 for character in value)
    ):
        fail("PROPOSAL_PATH_INVALID")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/")):
        fail("PROPOSAL_PATH_INVALID")
    return path


def target_for(path: PurePosixPath) -> Path:
    current = ROOT
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            fail("PROPOSAL_SYMLINK_ESCAPE")
    try:
        current.resolve(strict=False).relative_to(ROOT.resolve(strict=True))
    except (OSError, ValueError):
        fail("PROPOSAL_PATH_ESCAPE")
    return current


def git_blob_sha(content: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(content)).encode("ascii") + b"\0" + content).hexdigest()


def main() -> None:
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        fail("PROPOSAL_TOO_LARGE")
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail("PROPOSAL_INVALID")
    identity = payload.get("identity") if isinstance(payload, dict) else None
    if not isinstance(identity, dict) or identity.get("run_id") != os.environ.get("SANDBOX_RUN_ID"):
        fail("PROPOSAL_IDENTITY_MISMATCH")
    if identity.get("session_id") != os.environ.get("SANDBOX_SESSION_ID"):
        fail("PROPOSAL_IDENTITY_MISMATCH")
    if identity.get("base_sha") != os.environ.get("SANDBOX_BASE_SHA"):
        fail("PROPOSAL_BASE_MISMATCH")
    operations = payload.get("operations")
    if not isinstance(operations, list) or not (1 <= len(operations) <= MAX_OPERATIONS):
        fail("PROPOSAL_INVALID")
    prepared: list[tuple[str, Path, bytes | None]] = []
    seen: set[str] = set()
    for operation in operations:
        if not isinstance(operation, dict):
            fail("PROPOSAL_INVALID")
        path = normalized_path(operation.get("path"))
        key = path.as_posix()
        if key in seen:
            fail("PROPOSAL_DUPLICATE_PATH")
        seen.add(key)
        kind = operation.get("kind")
        if kind not in {"ADD", "MODIFY", "DELETE"}:
            fail("PROPOSAL_INVALID")
        target = target_for(path)
        exists = target.exists()
        if exists and (target.is_symlink() or not target.is_file()):
            fail("PROPOSAL_TARGET_INVALID")
        replacement = operation.get("replacement")
        content = None
        if kind in {"ADD", "MODIFY"}:
            if not isinstance(replacement, str):
                fail("PROPOSAL_INVALID")
            content = replacement.encode("utf-8")
            if len(content) > MAX_FILE:
                fail("PROPOSAL_FILE_TOO_LARGE")
        elif replacement is not None:
            fail("PROPOSAL_INVALID")
        if kind == "ADD" and exists:
            fail("PROPOSAL_ADD_EXISTS")
        if kind in {"MODIFY", "DELETE"}:
            if not exists:
                fail("PROPOSAL_TARGET_MISSING")
            expected = operation.get("base_blob_sha")
            if not isinstance(expected, str) or git_blob_sha(target.read_bytes()) != expected:
                fail("PROPOSAL_BASE_BLOB_MISMATCH")
        prepared.append((kind, target, content))

    # Every operation has been validated before the first mutation. The controller destroys the
    # entire ephemeral sandbox on any subsequent I/O failure, so no partial workspace is reusable.
    for kind, target, content in prepared:
        if kind == "DELETE":
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content or b"")
    digest = hashlib.sha256(raw).hexdigest()
    print(json.dumps({"applied": len(prepared), "proposal_digest": digest}, separators=(",", ":")))


if __name__ == "__main__":
    main()
