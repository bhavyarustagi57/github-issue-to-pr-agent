"""Pure bounded reconstruction of accepted file changes, never execution of repository code."""

from __future__ import annotations

import difflib
import hashlib
import io
import json
import re
import tarfile
from typing import Literal

from app.planner.contracts import (
    CodeChangeProposal,
    PlanningArtifact,
    canonical_digest,
    normalize_repository_path,
)
from app.review.contracts import ReviewFile
from app.verification.contracts import RepairArtifact

_SECRET = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|"
    r"-----BEGIN [^-]*PRIVATE KEY-----|(?:postgresql(?:\+asyncpg)?|redis)://[^\s]+)"
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def blob_sha(raw: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def workspace_digest(files: dict[str, bytes], manifest: set[str]) -> str:
    hashes = {path: blob_sha(files[path]) if path in files else None for path in manifest}
    return hashlib.sha256(
        json.dumps(hashes, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def apply(files: dict[str, bytes], proposal: CodeChangeProposal, manifest: set[str]) -> None:
    for op in proposal.operations:
        if op.path not in manifest:
            raise ValueError("repair path outside verified manifest")
        old = files.get(op.path)
        if (None if old is None else blob_sha(old)) != op.base_blob_sha:
            raise ValueError("proposal base blob mismatch")
        if op.replacement_content is None:
            files.pop(op.path, None)
        else:
            files[op.path] = op.replacement_content.encode("utf-8")


def reconstruct(
    archive: bytes,
    planning: PlanningArtifact,
    repairs: list[RepairArtifact],
    expected_workspace: str,
) -> tuple[ReviewFile, ...]:
    if len(archive) > 134217728 or len(repairs) > 3:
        raise ValueError("source or repair bound exceeded")
    original: dict[str, bytes] = {}
    modes: dict[str, Literal["100644", "100755"]] = {}
    source_bytes = 0
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            normalize_repository_path(member.name)
            source_bytes += member.size
            if member.name in original or source_bytes > 134217728:
                raise ValueError("source archive exceeds bounds")
            if not member.isfile() or member.size > 8388608 or len(original) >= 20000:
                raise ValueError("unsupported source archive")
            stream = tar.extractfile(member)
            if stream is None:
                raise ValueError("missing source blob")
            original[member.name] = stream.read(8388609)
            modes[member.name] = "100755" if member.mode & 0o111 else "100644"
    manifest = set(original) | {op.path for op in planning.proposal.operations}
    manifest.update(path.path for step in planning.plan.steps for path in step.paths)
    files = dict(original)
    apply(files, planning.proposal, manifest)
    parent = canonical_digest(planning.proposal)
    for index, repair in enumerate(repairs, 1):
        if (
            repair.parent_digest != parent
            or repair.repair_number != index
            or repair.run_id != planning.run_id
            or repair.base_sha != planning.base_sha
            or repair.workspace_before != workspace_digest(files, manifest)
            or repair.diagnosis.proposal is None
        ):
            raise ValueError("repair lineage mismatch")
        if any(
            op.operation.value == "ADD" and modes.get(op.path) == "100755"
            for op in repair.diagnosis.proposal.operations
        ):
            raise ValueError("executable delete/re-add is unsupported")
        apply(files, repair.diagnosis.proposal, manifest)
        parent = repair.artifact_digest
    if workspace_digest(files, manifest) != expected_workspace:
        raise ValueError("final workspace differs from verified source")
    result: list[ReviewFile] = []
    total = 0
    for path in sorted(set(original) | set(files)):
        if any(char in path for char in "\r\n\t"):
            raise ValueError("review path contains ambiguous whitespace")
        if original.get(path) == files.get(path):
            continue
        before = None if path not in original else original[path].decode("utf-8")
        after = None if path not in files else files[path].decode("utf-8")
        if any(
            len(value) > 262144 or len(value.splitlines()) > 4096
            for value in (before or "", after or "")
        ):
            raise ValueError("review file exceeds bounds")
        for value in (path, before or "", after or ""):
            if _CONTROL.search(value) or _SECRET.search(value):
                raise ValueError("review contains unsafe or sensitive content")
        # Keep exact source bodies alongside unified presentation, including missing final LF.
        lines = difflib.unified_diff(
            (before or "").splitlines(keepends=True),
            (after or "").splitlines(keepends=True),
            fromfile="/dev/null" if before is None else "a/" + path,
            tofile="/dev/null" if after is None else "b/" + path,
        )
        diff = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in lines
        )
        total += len((before or "").encode()) + len((after or "").encode()) + len(diff.encode())
        if total > 2097152 or len(result) >= 30:
            raise ValueError("review exceeds bounds")
        result.append(
            ReviewFile(
                path=path, before=before, after=after, mode=modes.get(path, "100644"), diff=diff
            )
        )
    if not result:
        raise ValueError("empty final change")
    return tuple(result)
