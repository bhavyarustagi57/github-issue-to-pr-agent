"""Fixed image-owned bounded source-lineage reads; no command or host path input."""

from __future__ import annotations

import hashlib
import json
import sys

from apply_proposal import fail, git_blob_sha, normalized_path, target_for


def read_workspace(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        fail("WORKSPACE_READ_INVALID")
    manifest = payload.get("manifest")
    selected = payload.get("selected")
    if (
        not isinstance(manifest, list)
        or not 1 <= len(manifest) <= 20030
        or not isinstance(selected, list)
        or len(selected) > 12
        or any(not isinstance(path, str) for path in manifest + selected)
        or len(set(manifest)) != len(manifest)
        or len(set(selected)) != len(selected)
        or not set(selected).issubset(manifest)
    ):
        fail("WORKSPACE_READ_INVALID")
    hashes: dict[str, str | None] = {}
    files: list[dict[str, object]] = []
    total = 0
    returned = 0
    for name in sorted(manifest):
        target = target_for(normalized_path(name))
        content = None
        sha = None
        if target.exists():
            if not target.is_file() or target.stat().st_size > 8388608:
                fail("WORKSPACE_READ_LIMIT")
            with target.open("rb") as stream:
                raw = stream.read(8388609)
            total += len(raw)
            if len(raw) > 8388608 or total > 134217728:
                fail("WORKSPACE_READ_LIMIT")
            sha = git_blob_sha(raw)
            if name in selected:
                returned += len(raw)
                if len(raw) > 16384 or returned > 65536 or b"\0" in raw:
                    fail("WORKSPACE_READ_LIMIT")
                try:
                    content = raw.decode("utf-8")
                except UnicodeDecodeError:
                    fail("WORKSPACE_READ_ENCODING")
        hashes[name] = sha
        if name in selected:
            files.append({"path": name, "blob_sha": sha, "content": content})
    digest = hashlib.sha256(
        json.dumps(hashes, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()
    return {"schema_version": 1, "digest": digest, "files": files}


def main() -> None:
    raw = sys.stdin.buffer.read(2097153)
    if len(raw) > 2097152:
        fail("WORKSPACE_READ_LIMIT")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        fail("WORKSPACE_READ_INVALID")
    print(json.dumps(read_workspace(payload), sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
