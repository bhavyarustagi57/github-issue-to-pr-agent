"""Controlled source/artifact fixtures; no live repository execution or provider calls."""

from __future__ import annotations

import io
import tarfile
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.planner.contracts import PlanningArtifact, canonical_digest
from app.review.build import blob_sha, reconstruct, workspace_digest
from app.review.contracts import DecisionRequest, ReviewArtifact
from app.verification.contracts import RepairArtifact


def source_archive(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as tar:
        for name, raw in files.items():
            item = tarfile.TarInfo(name)
            item.size = len(raw)
            item.mode = 0o644
            tar.addfile(item, io.BytesIO(raw))
    return output.getvalue()


def planning(before: str = "old\n", after: str = "new\n", **overrides: Any) -> PlanningArtifact:
    data: dict[str, Any] = {
        "run_id": str(uuid.uuid4()),
        "repository_id": str(uuid.uuid4()),
        "checkpoint_id": str(uuid.uuid4()),
        "generation": 1,
        "attempt": 1,
        "base_sha": "a" * 40,
        "repository_index_digest": "b" * 64,
        "context_digest": "c" * 64,
        "plan": {
            "objective": "Fix value",
            "steps": [
                {
                    "order": 1,
                    "title": "Fix",
                    "description": "Correct value",
                    "paths": [{"path": "src/value.js", "kind": "EXISTING", "reason": "Target"}],
                }
            ],
            "verification": [{"command": "npm test", "purpose": "Check"}],
        },
        "proposal": {
            "summary": "Correct value",
            "operations": [
                {
                    "operation": "MODIFY",
                    "path": "src/value.js",
                    "base_blob_sha": blob_sha(before.encode()),
                    "replacement_content": after,
                    "justification": "Fix",
                }
            ],
        },
        "artifact_digest": "0" * 64,
        **overrides,
    }
    value = PlanningArtifact.model_validate(data)
    return value.model_copy(
        update={
            "artifact_digest": canonical_digest(
                value.model_dump(mode="json", exclude={"artifact_digest"})
            )
        }
    )


@pytest.mark.parametrize(
    "before,after",
    [
        ("old\n", "new\n"),
        ("old", "new"),
        ("old\r\n", "new\r\n"),
        ("α\n", "β\n"),
        ("<script>x</script>\n", "<b>text</b>\n"),
    ],
)
def test_exact_reconstruction_and_line_endings(before: str, after: str) -> None:
    plan = planning(before, after)
    archive = source_archive({"src/value.js": before.encode()})
    digest = workspace_digest({"src/value.js": after.encode()}, {"src/value.js"})
    result = reconstruct(archive, plan, [], digest)
    assert result[0].before == before and result[0].after == after
    assert result == reconstruct(archive, plan, [], digest)
    if not after.endswith("\n"):
        assert "No newline at end of file" in result[0].diff


@pytest.mark.parametrize("kind", ["ADD", "DELETE"])
def test_add_delete_and_empty_files(kind: str) -> None:
    plan = planning()
    op = {
        "operation": kind,
        "path": "src/value.js",
        "base_blob_sha": None if kind == "ADD" else blob_sha(b""),
        "replacement_content": "" if kind == "ADD" else None,
        "justification": "Change",
    }
    plan = planning(proposal={"summary": "Change", "operations": [op]})
    before = {} if kind == "ADD" else {"src/value.js": b""}
    after = {"src/value.js": b""} if kind == "ADD" else {}
    result = reconstruct(
        source_archive(before), plan, [], workspace_digest(after, {"src/value.js"})
    )
    assert result[0].before == (None if kind == "ADD" else "")
    assert result[0].after == ("" if kind == "ADD" else None)


def test_accepted_repair_chain_matches_verified_digest() -> None:
    plan = planning()
    repair_data = {
        "schema_version": 1,
        "run_id": str(plan.run_id),
        "implementation_attempt_id": str(uuid.uuid4()),
        "repair_attempt_id": str(uuid.uuid4()),
        "repair_number": 1,
        "base_sha": plan.base_sha,
        "parent_digest": canonical_digest(plan.proposal),
        "workspace_before": workspace_digest({"src/value.js": b"new\n"}, {"src/value.js"}),
        "diagnosis": {
            "schema_version": 1,
            "summary": "Repair",
            "repairable": True,
            "confidence": 0.9,
            "evidence": [],
            "stop_reason": None,
            "proposal": planning("new\n", "fixed\n").proposal.model_dump(mode="json"),
        },
    }
    repair = RepairArtifact.model_validate(
        {**repair_data, "artifact_digest": canonical_digest(repair_data)}
    )
    final = workspace_digest({"src/value.js": b"fixed\n"}, {"src/value.js"})
    result = reconstruct(source_archive({"src/value.js": b"old\n"}), plan, [repair], final)
    assert result[0].before == "old\n" and result[0].after == "fixed\n"
    with pytest.raises(ValueError, match="repair lineage"):
        reconstruct(
            source_archive({"src/value.js": b"old\n"}),
            plan,
            [repair.model_copy(update={"parent_digest": "f" * 64})],
            final,
        )


@pytest.mark.parametrize(
    "after", ["\x1b[31msecret", "x\u202ey", "ghp_" + "A" * 24, "-----BEGIN PRIVATE KEY-----"]
)
def test_unsafe_review_is_blocked_without_redacting_exact_content(after: str) -> None:
    with pytest.raises(ValueError, match="unsafe or sensitive"):
        reconstruct(
            source_archive({"src/value.js": b"old\n"}),
            planning(after=after),
            [],
            workspace_digest({"src/value.js": after.encode()}, {"src/value.js"}),
        )


def test_wrong_base_wrong_workspace_empty_and_binary_fail_closed() -> None:
    with pytest.raises(ValueError, match="base blob"):
        reconstruct(source_archive({"src/value.js": b"other"}), planning(), [], "a" * 64)
    with pytest.raises(ValueError, match="verified"):
        reconstruct(source_archive({"src/value.js": b"old\n"}), planning(), [], "a" * 64)
    with pytest.raises(ValueError, match="empty"):
        reconstruct(
            source_archive({"src/value.js": b"old\n"}),
            planning(after="old\n"),
            [],
            workspace_digest({"src/value.js": b"old\n"}, {"src/value.js"}),
        )


def test_request_refuses_revision_arbitrary_content_and_malformed_digest() -> None:
    base = {
        "review_artifact_id": str(uuid.uuid4()),
        "artifact_digest": "a" * 64,
        "decision": "APPROVE",
    }
    for extra in (
        {"decision": "REQUEST_REVISION"},
        {"artifact_digest": "bad"},
        {"patch": "replace"},
    ):
        with pytest.raises(ValidationError):
            DecisionRequest.model_validate({**base, **extra})


def test_review_routes_enforce_origin_headers_and_no_unvalidated_finalize() -> None:
    with TestClient(
        create_app(settings=Settings.model_validate({"web_origin": "http://localhost:3000"}))
    ) as client:
        run = str(uuid.uuid4())
        body = {
            "review_artifact_id": str(uuid.uuid4()),
            "artifact_digest": "a" * 64,
            "decision": "APPROVE",
        }
        assert client.post(f"/api/v1/runs/{run}/decisions", json=body).status_code == 422
        response = client.post(
            f"/api/v1/runs/{run}/decisions",
            json=body,
            headers={
                "If-Match": "1",
                "Idempotency-Key": "test-key-123",
                "Origin": "http://hostile.invalid",
            },
        )
        assert (
            response.status_code == 403
            and response.json()["error"]["code"] == "CSRF_ORIGIN_INVALID"
        )
        # Prompt 7.2 adds this separate route; an unbound request still cannot publish.
        assert client.post(f"/api/v1/runs/{run}/pull-request").status_code == 422
        assert client.get(f"/api/v1/runs/{run}/review-artifact").status_code == 503


def test_artifact_digest_tampering_rejected() -> None:
    with pytest.raises(ValidationError):
        ReviewArtifact.model_validate({"artifact_digest": "a" * 64})
