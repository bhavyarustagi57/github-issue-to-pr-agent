from __future__ import annotations

import os
import shutil
from pathlib import Path

SOURCE = Path("/workspace/source")
WORK = Path("/workspace/work")

for source in sorted(SOURCE.rglob("*")):
    relative = source.relative_to(SOURCE)
    target = WORK / relative
    if source.is_symlink():
        raise RuntimeError("source symlinks are forbidden")
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        target.chmod(0o755)
        continue
    if not source.is_file():
        raise RuntimeError("unsupported source entry")
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer, length=65_536)
    target.chmod(0o755 if source.stat().st_mode & 0o111 else 0o644)

os.sync()
