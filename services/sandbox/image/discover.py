from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path("/workspace/work")


def fail(code: str) -> None:
    print(json.dumps({"error": code}, separators=(",", ":")))
    raise SystemExit(2)


def main() -> None:
    package_path = ROOT / "package.json"
    if package_path.is_symlink() or not package_path.is_file():
        fail("PACKAGE_JSON_INVALID")
    if package_path.stat().st_size > 1_048_576:
        fail("PACKAGE_JSON_TOO_LARGE")
    if any(
        (ROOT / name).exists()
        for name in ("pnpm-workspace.yaml", "yarn.lock", "bun.lock", "bun.lockb")
    ):
        fail("UNSUPPORTED_PACKAGE_LAYOUT")
    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        fail("PACKAGE_JSON_INVALID")
    if not isinstance(package, dict) or "workspaces" in package:
        fail("UNSUPPORTED_PACKAGE_LAYOUT")
    lockfiles = [
        name
        for name in ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml")
        if (ROOT / name).is_file()
    ]
    if any((ROOT / name).is_symlink() for name in lockfiles):
        fail("LOCKFILE_INVALID")
    npm_locks = [name for name in lockfiles if name != "pnpm-lock.yaml"]
    pnpm_locks = [name for name in lockfiles if name == "pnpm-lock.yaml"]
    if (npm_locks and pnpm_locks) or len(npm_locks) > 1:
        fail("PACKAGE_MANAGER_CONFLICT")
    declared = package.get("packageManager")
    declared_manager = None
    if declared is not None:
        if (
            not isinstance(declared, str)
            or re.fullmatch(r"(npm|pnpm)@[0-9][A-Za-z0-9.+-]*", declared) is None
        ):
            fail("PACKAGE_MANAGER_INVALID")
        declared_manager = declared.split("@", 1)[0]
        if declared_manager not in {"npm", "pnpm"}:
            fail("PACKAGE_MANAGER_UNSUPPORTED")
    locked_manager = "npm" if npm_locks else "pnpm" if pnpm_locks else None
    if declared_manager and locked_manager and declared_manager != locked_manager:
        fail("PACKAGE_MANAGER_CONFLICT")
    manager = declared_manager or locked_manager
    if (
        manager is None
        or (manager == "npm" and not npm_locks)
        or (manager == "pnpm" and not pnpm_locks)
    ):
        fail("LOCKFILE_REQUIRED")
    scripts = package.get("scripts", {})
    if not isinstance(scripts, dict):
        fail("SCRIPTS_INVALID")
    commands = [
        {
            "kind": "INSTALL",
            "argv": ["npm", "ci"] if manager == "npm" else ["pnpm", "install", "--frozen-lockfile"],
            "cwd": ".",
            "classification": "ELEVATED",
        }
    ]
    for name in ("build", "lint", "test"):
        if name not in scripts:
            continue
        if not isinstance(scripts[name], str) or not scripts[name].strip():
            fail("SCRIPT_INVALID")
        argv = ["npm", "test"] if manager == "npm" and name == "test" else [manager, "run", name]
        commands.append(
            {
                "kind": name.upper(),
                "argv": argv,
                "cwd": ".",
                "classification": "SAFE_DEFAULT",
            }
        )
    print(
        json.dumps(
            {
                "schema_version": 1,
                "package_manager": manager,
                "evidence": ([f"packageManager:{declared}"] if declared else [])
                + [f"lockfile:{lockfiles[0]}"],
                "commands": commands,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
