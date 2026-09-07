from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import BinaryIO, Literal


@dataclass(frozen=True, slots=True)
class ProcessResult:
    return_code: int | None
    stdout: bytes
    stderr: bytes
    duration_ms: int
    output_truncated: bool
    timed_out: bool


class BoundedProcessRunner:
    """Runs only trusted control-plane argv and bounds capture before decoding."""

    def run(
        self,
        argv: Sequence[str],
        *,
        timeout_seconds: float,
        output_limit_bytes: int,
        input_bytes: bytes | None = None,
        on_abort: Callable[[], None] | None = None,
        on_output: Callable[[Literal["stdout", "stderr"], bytes], None] | None = None,
    ) -> ProcessResult:
        started = time.monotonic()
        try:
            process = subprocess.Popen(  # noqa: S603 - fixed argv is built by the OCI backend
                list(argv),
                stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
        except OSError:
            return ProcessResult(None, b"", b"", 0, False, False)

        stdout = bytearray()
        stderr = bytearray()
        total = 0
        chunk_count = 0
        lock = threading.Lock()
        overflow = threading.Event()

        def drain(
            stream: BinaryIO,
            target: bytearray,
            stream_name: Literal["stdout", "stderr"],
        ) -> None:
            nonlocal total, chunk_count
            while True:
                # read1 returns available pipe bytes instead of waiting for a full buffer or EOF.
                read_available = getattr(stream, "read1", stream.read)
                chunk = read_available(1_024)
                if not chunk:
                    break
                with lock:
                    available = (
                        max(output_limit_bytes - total, 0)
                        if not overflow.is_set() and chunk_count < 4_096
                        else 0
                    )
                    accepted = chunk[:available]
                    target.extend(accepted)
                    total += len(accepted)
                    if accepted:
                        chunk_count += 1
                    if accepted and on_output is not None:
                        # Serialize callbacks from both reader threads so consumers can assign a
                        # single deterministic sequence to genuine, incrementally read output.
                        on_output(stream_name, bytes(accepted))
                    if len(chunk) > available:
                        overflow.set()

        assert process.stdout is not None
        assert process.stderr is not None
        readers = [
            threading.Thread(target=drain, args=(process.stdout, stdout, "stdout"), daemon=True),
            threading.Thread(target=drain, args=(process.stderr, stderr, "stderr"), daemon=True),
        ]
        for reader in readers:
            reader.start()

        writer: threading.Thread | None = None
        if input_bytes is not None:

            def feed() -> None:
                assert process.stdin is not None
                try:
                    process.stdin.write(input_bytes)
                except (BrokenPipeError, OSError):
                    pass
                finally:
                    try:
                        process.stdin.close()
                    except OSError:
                        pass

            writer = threading.Thread(target=feed, daemon=True)
            writer.start()

        timed_out = False
        abort_called = False
        deadline = started + timeout_seconds
        while process.poll() is None:
            timed_out = time.monotonic() >= deadline
            if timed_out or overflow.is_set():
                if on_abort is not None:
                    try:
                        on_abort()
                        abort_called = True
                    except Exception:  # cleanup failure is normalized by the caller
                        pass
                process.kill()
                break
            time.sleep(0.01)

        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
        for reader in readers:
            reader.join(timeout=2)
        if writer is not None:
            writer.join(timeout=2)
        if overflow.is_set() and not abort_called and on_abort is not None:
            try:
                on_abort()
            except Exception:  # cleanup failure is normalized by the caller
                pass

        duration_ms = max(0, round((time.monotonic() - started) * 1_000))
        return ProcessResult(
            return_code=process.returncode,
            stdout=bytes(stdout),
            stderr=bytes(stderr),
            duration_ms=duration_ms,
            output_truncated=overflow.is_set(),
            timed_out=timed_out,
        )
