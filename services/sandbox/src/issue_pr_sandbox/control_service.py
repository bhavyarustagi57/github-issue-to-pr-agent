from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
import uuid
from collections.abc import AsyncIterator

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from issue_pr_sandbox.contracts import (
    SandboxFailureCode,
    SandboxIdentity,
    SandboxSession,
    SandboxStatus,
)
from issue_pr_sandbox.docker_engine import DockerCliEngine
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.execution import (
    CommandClassification,
    CommandKind,
    DiscoveredCommand,
    OutputChunk,
)
from issue_pr_sandbox.runner import SandboxRunner
from issue_pr_sandbox.settings import SandboxSettings


def create_control_app(
    settings: SandboxSettings,
    control_token: str,
) -> FastAPI:
    if len(control_token) < 32:
        raise ValueError("sandbox control token must contain at least 32 characters")
    runner = SandboxRunner(DockerCliEngine(settings), settings.policy)
    app = FastAPI(
        title="Issue to PR Sandbox Control", docs_url=None, redoc_url=None, openapi_url=None
    )

    def authorize(request: Request) -> None:
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied, f"Bearer {control_token}"):
            raise HTTPException(status_code=401, detail="SANDBOX_CONTROL_UNAUTHORIZED")

    async def bounded_body(request: Request, maximum: int) -> bytes:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > maximum:
                raise HTTPException(status_code=413, detail="SANDBOX_REQUEST_TOO_LARGE")
            body.extend(chunk)
        return bytes(body)

    def identity(request: Request, session_id: uuid.UUID | None = None) -> SandboxIdentity:
        try:
            value = SandboxIdentity(
                session_id=session_id or uuid.UUID(request.headers["x-sandbox-session-id"]),
                run_id=uuid.UUID(request.headers["x-sandbox-run-id"]),
                repository_id=uuid.UUID(request.headers["x-sandbox-repository-id"]),
                preparation_id=uuid.UUID(request.headers["x-sandbox-preparation-id"]),
                base_branch=request.headers["x-sandbox-base-branch"],
                base_sha=request.headers["x-sandbox-base-sha"],
                source_archive_sha256=request.headers["x-sandbox-source-sha256"],
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="SANDBOX_IDENTITY_INVALID") from exc
        return value

    def live_session(bound_identity: SandboxIdentity) -> SandboxSession:
        inspection = runner.inspect(bound_identity)
        if inspection.status is not SandboxStatus.RUNNING or inspection.workspace_digest is None:
            raise HTTPException(status_code=409, detail="SANDBOX_SESSION_NOT_RUNNING")
        return SandboxSession(
            identity=bound_identity,
            backend_id=inspection.backend_id,
            workspace_digest=inspection.workspace_digest,
        )

    @app.exception_handler(SandboxError)
    async def sandbox_error_handler(_request: Request, error: SandboxError) -> JSONResponse:
        return JSONResponse(
            status_code=503 if error.retryable else 409,
            content={"error": error.code.value},
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Process liveness only; readiness is proven by the API's bounded client check."""
        return {"status": "ok"}

    @app.post("/internal/v1/sessions")
    async def create_session(request: Request) -> dict[str, object]:
        authorize(request)
        bound_identity = identity(request)
        try:
            content_length = int(request.headers.get("content-length", "0"))
        except ValueError:
            raise HTTPException(status_code=400, detail="SANDBOX_SOURCE_LENGTH_INVALID") from None
        if content_length <= 0 or content_length > settings.policy.source_archive_bytes:
            raise HTTPException(status_code=413, detail="SANDBOX_SOURCE_TOO_LARGE")
        source = await bounded_body(request, settings.policy.source_archive_bytes)
        if len(source) > settings.policy.source_archive_bytes:
            raise HTTPException(status_code=413, detail="SANDBOX_SOURCE_TOO_LARGE")
        session = await asyncio.to_thread(runner.create, bound_identity, source)
        return {"session_id": str(session.identity.session_id), "created": True}

    @app.post("/internal/v1/sessions/{session_id}/proposal")
    async def apply_proposal(session_id: uuid.UUID, request: Request) -> dict[str, str]:
        authorize(request)
        bound_identity = identity(request, session_id)
        session = await asyncio.to_thread(live_session, bound_identity)
        proposal = await bounded_body(request, 8 * 1024 * 1024)
        if len(proposal) > 8 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="SANDBOX_PROPOSAL_TOO_LARGE")
        digest = await asyncio.to_thread(runner.apply_proposal, session, proposal)
        return {"proposal_digest": digest}

    @app.get("/internal/v1/sessions/{session_id}/discovery")
    async def discover(session_id: uuid.UUID, request: Request) -> dict[str, object]:
        authorize(request)
        bound_identity = identity(request, session_id)
        session = await asyncio.to_thread(live_session, bound_identity)
        result = await asyncio.to_thread(runner.discover_commands, session)
        return {
            "schema_version": 1,
            "package_manager": result.package_manager.value,
            "evidence": list(result.package_manager_evidence),
            "commands": [
                {
                    "kind": command.kind.value,
                    "argv": list(command.argv),
                    "cwd": command.cwd,
                    "classification": command.classification.value,
                }
                for command in result.commands
            ],
        }

    @app.post("/internal/v1/sessions/{session_id}/workspace-read")
    async def read_workspace(session_id: uuid.UUID, request: Request) -> dict[str, object]:
        authorize(request)
        session = await asyncio.to_thread(live_session, identity(request, session_id))
        body = await bounded_body(request, 2097152)
        return await asyncio.to_thread(runner.read_workspace, session, body)

    @app.post("/internal/v1/sessions/{session_id}/commands")
    async def execute_command(session_id: uuid.UUID, request: Request) -> StreamingResponse:
        authorize(request)
        bound_identity = identity(request, session_id)
        session = await asyncio.to_thread(live_session, bound_identity)
        try:
            body = json.loads(await bounded_body(request, 4_096))
            command_body = body["command"]
            command = DiscoveredCommand(
                kind=CommandKind(command_body["kind"]),
                argv=tuple(command_body["argv"]),
                cwd=command_body["cwd"],
                classification=CommandClassification(command_body["classification"]),
            )
            allow_elevated = body["allow_elevated_install"] is True
        except (KeyError, TypeError, ValueError):
            raise HTTPException(status_code=400, detail="SANDBOX_COMMAND_INVALID") from None
        discovery = await asyncio.to_thread(runner.discover_commands, session)

        async def stream() -> AsyncIterator[bytes]:
            loop = asyncio.get_running_loop()
            # Capture emits at most 4,096 chunks plus one final outcome.
            queue: asyncio.Queue[dict[str, object]] = asyncio.Queue(maxsize=4_097)

            def enqueue(item: dict[str, object]) -> None:
                queue.put_nowait(item)

            def output(chunk: OutputChunk) -> None:
                item: dict[str, object] = {
                    "type": "output",
                    "sequence": chunk.sequence,
                    "stream": chunk.stream,
                    "content_base64": base64.b64encode(chunk.content).decode("ascii"),
                }
                loop.call_soon_threadsafe(enqueue, item)

            async def run() -> None:
                try:
                    result = await asyncio.to_thread(
                        runner.execute_command,
                        session,
                        discovery,
                        command,
                        allow_elevated_install=allow_elevated,
                        on_output=output,
                    )
                    await queue.put(
                        {
                            "type": "final",
                            "exit_code": result.exit_code,
                            "duration_ms": result.duration_ms,
                            "output_truncated": result.output_truncated,
                            "timed_out": result.timed_out,
                            "stdout_bytes": result.stdout_bytes,
                            "stderr_bytes": result.stderr_bytes,
                            "failure_code": (
                                None if result.failure_code is None else result.failure_code.value
                            ),
                        }
                    )
                except SandboxError as error:
                    if error.code in {
                        SandboxFailureCode.COMMAND_BLOCKED,
                        SandboxFailureCode.COMMAND_POLICY_DENIED,
                    }:
                        # A policy denial is a real zero-output non-execution outcome, not a
                        # transient transport failure to retry in another workspace.
                        await queue.put(
                            {
                                "type": "final",
                                "exit_code": None,
                                "duration_ms": 0,
                                "output_truncated": False,
                                "timed_out": False,
                                "stdout_bytes": 0,
                                "stderr_bytes": 0,
                                "failure_code": error.code.value,
                            }
                        )
                    else:
                        await queue.put({"type": "error", "error": error.code.value})
                except Exception:
                    await queue.put({"type": "error", "error": "SANDBOX_EXECUTION_FAILED"})

            task = asyncio.create_task(run())
            completed = False
            try:
                while True:
                    item = await queue.get()
                    yield (json.dumps(item, separators=(",", ":")) + "\n").encode()
                    if item["type"] in {"final", "error"}:
                        completed = True
                        break
                await task
            finally:
                if not completed:
                    try:
                        await asyncio.shield(asyncio.to_thread(runner.cleanup, bound_identity))
                    finally:
                        task.cancel()

        return StreamingResponse(stream(), media_type="application/x-ndjson")

    @app.delete("/internal/v1/sessions/{session_id}")
    async def cleanup(session_id: uuid.UUID, request: Request) -> dict[str, object]:
        authorize(request)
        result = await asyncio.to_thread(runner.cleanup, identity(request, session_id))
        return {"cleanup_performed": result.cleanup_performed}

    return app


def main() -> None:
    token = os.environ.get("SANDBOX_CONTROL_TOKEN", "")
    app = create_control_app(SandboxSettings.from_env(), token)
    uvicorn.run(app, host="127.0.0.1", port=8081, access_log=False)


if __name__ == "__main__":
    main()
