from __future__ import annotations

import io
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SANDBOX_SOURCE = ROOT / "services" / "sandbox" / "src"
sys.path.insert(0, str(SANDBOX_SOURCE))


def source_archive(files: dict[str, bytes] | None = None) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        for path, content in (files or {"package.json": b"{}\n"}).items():
            info = tarfile.TarInfo(path)
            info.size = len(content)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(content))
    return output.getvalue()
